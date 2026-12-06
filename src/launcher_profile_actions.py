"""Offline profile management shared by the Steam and portable launchers."""
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
import unicodedata
import uuid

from .local_accounts import atomic_json_write
from .profile_maintenance import MaintenanceLease
from .save_editor_core import player_data, strict_json, service_status
from .profile_summary import player_level


class ProfileActionError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_display_name(name):
    if not isinstance(name, str):
        raise ProfileActionError('invalid_name')
    name = unicodedata.normalize('NFC', name.strip())
    if not 2 <= len(name) <= 32 or any(unicodedata.category(c).startswith('C') for c in name):
        raise ProfileActionError('invalid_name')
    return name


def offline(root, status_reader):
    status = (status_reader or (lambda: service_status(root)))()
    if any(status.get(key) for key in ('clients', 'host_running', 'bootstrap_running', 'untracked_ports')):
        raise ProfileActionError('profile_busy')


def safe_local(root, path):
    root, path = Path(root).resolve(), Path(path)
    if not path.resolve().is_relative_to(root) or path == root:
        raise ProfileActionError('unsafe_path')
    for item in (path, *path.parents):
        if item == root:
            break
        if item.exists() and getattr(item.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ProfileActionError('unsafe_path')
        if item.is_symlink():
            raise ProfileActionError('unsafe_path')
    return path


def atomic_bytes(path, raw):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('wb', dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class SteamProfile:
    account: str
    name: str
    save_path: Path
    level: int
    unlocked_agents: int


class SteamProfileStore:
    """Manage player-one only; never touch other players or Steam credentials."""
    def __init__(self, root, status_reader=None):
        self.root = Path(root).resolve()
        self.status_reader = status_reader
        self.path = self.root / 'research/runtime/profiles/player-one.json'
        self.lock = self.root / 'research/runtime/profile-maintenance.lock'

    def discover(self):
        document = strict_json(safe_local(self.root, self.path).read_bytes())
        player = player_data(document)
        name = player.get('PlayerName')
        if not isinstance(name, str) or not name:
            raise ProfileActionError('invalid_name')
        return SteamProfile('player-one', name, self.path, player_level(player),
                            sum(not merc['Locked'] for merc in player['Mercs']))

    def _check(self, expected):
        current = self.discover()
        if current != expected:
            raise ProfileActionError('profile_changed')

    def rename(self, expected, name):
        name = validate_display_name(name)
        with MaintenanceLease(self.lock):
            offline(self.root, self.status_reader)
            self._check(expected)
            before = self.path.read_bytes()
            document = strict_json(before)
            player = player_data(document)
            if player['PlayerName'] == name:
                return expected
            backup = safe_local(self.root, self.root / 'research/backups/profile-management' / ('rename-' + uuid.uuid4().hex + '.json'))
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(before)
            if backup.read_bytes() != before:
                raise ProfileActionError('backup_failed')
            player['PlayerName'] = name
            atomic_json_write(self.path, document)
            return self.discover()

    def delete(self, expected):
        with MaintenanceLease(self.lock):
            offline(self.root, self.status_reader)
            self._check(expected)
            destination = safe_local(self.root, self.root / 'research/backups/deleted-profiles' / ('player-one-' + uuid.uuid4().hex + '.json'))
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(safe_local(self.root, self.path), destination)
            return destination

    def create(self):
        with MaintenanceLease(self.lock):
            offline(self.root, self.status_reader)
            if self.path.exists():
                return self.discover()
            from .local_profiles import LocalProfileRepository
            safe_local(self.root, self.path)
            LocalProfileRepository(self.root / 'client/Data/3483670556.f', account='player-one',
                                   storage_path=self.path, client_id='2620:70425:1.17.30:steam:steam')
            return self.discover()
