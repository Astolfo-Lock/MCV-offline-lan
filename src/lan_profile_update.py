"""Explicit offline replacement of an enrolled player's save, with a backup."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import uuid

from .lan_profiles import (LanError, read_packet, checked_identity, checked_save,
                           profile_lease, profile_offline)
from .launcher_profile_actions import safe_local, atomic_bytes, ProfileActionError
from .local_accounts import LocalAccountRegistry
from .save_editor_core import strict_json


def player_summary(document, account):
    player = checked_save(document, account)
    mercs = player['Mercs']
    return {'name': player['PlayerName'], 'xp': int(player.get('Xp', 0)),
            'currencies': dict(player.get('Currencies', {})),
            'agents': sum(not merc['Locked'] for merc in mercs),
            'skins': sum(len(merc.get('Skins', [])) for merc in mercs)}


def _read_update(root, source, host_profile, status_reader):
    profile_offline(root, host_profile, status_reader)
    source = Path(source)
    request = read_packet(source)
    if request.get('kind') != 'mcvs-lan-player' or set(request) != {'format', 'kind', 'identity', 'save'}:
        raise LanError('lan_invalid_file')
    account = checked_identity(request['identity'])
    checked_save(request['save'], account)
    registry_path = safe_local(root, host_profile.directory / 'accounts.json' if host_profile else
                               root / 'research/runtime/local-accounts.json')
    path = safe_local(root, host_profile.directory / 'data' / (account + '.json') if host_profile else
                     root / 'research/runtime/profiles' / (account + '.json'))
    registry = LocalAccountRegistry('update-not-a-server-credential-' + secrets.token_hex(16), registry_path)
    if registry.get(account) is None or not path.is_file():
        raise LanError('lan_not_registered')
    if registry.authenticate(account, 'fed_id', request['identity']['password']) is None:
        raise LanError('lan_account_conflict')
    before = path.read_bytes()
    current = strict_json(before)
    proposed = json.dumps(request['save'], ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    summary = {'account': account, 'save_path': str(path),
               'before': player_summary(current, account), 'after': player_summary(request['save'], account),
               'current_sha256': hashlib.sha256(before).hexdigest(),
               'proposed_sha256': hashlib.sha256(proposed).hexdigest()}
    return path, before, proposed, summary


def preview_player_update(root, source, *, host_profile=None, status_reader=None):
    root = Path(root).resolve()
    with profile_lease(root, host_profile):
        return _read_update(root, source, host_profile, status_reader)[3]


def update_registered_player(root, source, expected, *, host_profile=None, status_reader=None):
    """Apply only the exact version reviewed in the preview; never merge progress."""
    root = Path(root).resolve()
    with profile_lease(root, host_profile):
        path, before, proposed, summary = _read_update(root, source, host_profile, status_reader)
        for key in ('account', 'save_path', 'current_sha256', 'proposed_sha256'):
            if summary[key] != expected.get(key):
                raise ProfileActionError('profile_changed')
        base = (host_profile.directory / 'backups/lan-profile-updates') if host_profile else root / 'research/backups/lan-profile-updates'
        backup = safe_local(root, base / (summary['account'] + '-' + uuid.uuid4().hex + '.json'))
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open('xb') as stream:
            stream.write(before)
            stream.flush()
            os.fsync(stream.fileno())
        if backup.read_bytes() != before:
            raise ProfileActionError('backup_failed')
        if path.read_bytes() != before:
            raise ProfileActionError('profile_changed')
        atomic_bytes(path, proposed)
        return dict(summary, backup=str(backup))
