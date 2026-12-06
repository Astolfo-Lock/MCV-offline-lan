"""Explicit file-based player enrollment and authenticated LAN client checks."""
from copy import deepcopy
from contextlib import contextmanager
import json
from pathlib import Path
import secrets
import socket
import subprocess
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .local_accounts import LocalAccountRegistry, atomic_json_write, validate_account
from .local_networking import private_ipv4, validate_bootstrap_url
from .profile_maintenance import MaintenanceLease
from .launcher_profile_actions import offline, safe_local
from .save_editor_core import strict_json
from .profile_summary import summarize_player

CLIENT_ID = '2620:70425:1.17.30:steam:steam'
MAX_PACKET = 4 * 1024 * 1024


class LanError(ValueError):
    def __init__(self, code, **values):
        self.code, self.values = code, values
        super().__init__(code)


def read_packet(path):
    path = Path(path)
    if path.stat().st_size > MAX_PACKET:
        raise LanError('lan_invalid_file')
    document = strict_json(path.read_bytes())
    if not isinstance(document, dict) or type(document.get('format')) is not int or document['format'] != 1:
        raise LanError('lan_invalid_file')
    return document


def checked_identity(value):
    if not isinstance(value, dict) or set(value) != {'credential', 'password', 'device_id'}:
        raise LanError('lan_invalid_file')
    credential = value.get('credential')
    if not isinstance(credential, str) or not credential.startswith('fed_id:'):
        raise LanError('lan_invalid_file')
    account = validate_account(credential[7:])
    if account == 'local-server':
        raise LanError('lan_invalid_file')
    for key, low, high in (('password', 16, 256), ('device_id', 1, 128)):
        text = value.get(key)
        if not isinstance(text, str) or not low <= len(text) <= high or any(ord(c) < 32 for c in text):
            raise LanError('lan_invalid_file')
    return account


def checked_save(document, account):
    try:
        if document['format'] != 1 or document['account'] != account:
            raise ValueError()
        profile = document['profile']
        player = profile['_mcvs']['gameProfile']['$default']['/Profile']
        if (profile['credential'] != 'fed_id:' + account or player['Version'] != 57
                or player['@type'] != 'PlayerProfileComponent'
                or not isinstance(player['PlayerName'], str) or not player['PlayerName'].strip()
                or not isinstance(player['Mercs'], list)):
            raise ValueError()
        ids = []
        for item in player['Mercs']:
            if not isinstance(item['Id'], str) or type(item['Locked']) is not bool:
                raise ValueError()
            ids.append(item['Id'])
        if len(ids) != len(set(ids)):
            raise ValueError()
        json.dumps(document, allow_nan=False)
        return player
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise LanError('lan_invalid_file') from error


def origin_for(host):
    return 'http://' + private_ipv4(host.strip()) + ':18080/'


@contextmanager
def profile_lease(root, profile):
    if hasattr(profile, 'directory'):
        from .standalone_profiles import locked_profile
        with locked_profile(root, profile):
            yield
    else:
        with MaintenanceLease(Path(root) / 'research/runtime/profile-maintenance.lock'):
            yield


def profile_connection_dir(root, profile):
    directory = profile.directory if hasattr(profile, 'directory') else Path(root) / 'research/runtime/player-lan' / profile.account
    return safe_local(root, directory)


def profile_identity(root, profile, create=False):
    """Steam travelers have installation-specific IDs; local player-one is unchanged."""
    path = safe_local(root, profile_connection_dir(root, profile) / 'identity.json')
    if not path.exists() and create and not hasattr(profile, 'directory'):
        atomic_json_write(path, {'credential': 'fed_id:lan-' + uuid.uuid4().hex[:16],
                                'password': secrets.token_urlsafe(32), 'device_id': 'lan-steam-' + uuid.uuid4().hex})
    if not path.is_file():
        raise LanError('lan_no_connection')
    identity = strict_json(path.read_bytes())
    checked_identity(identity)
    return identity


def profile_offline(root, profile, status_reader=None):
    if status_reader is None and hasattr(profile, 'directory'):
        from .standalone_profiles import standalone_process_status
        status_reader = lambda: standalone_process_status(root)
    offline(root, status_reader)


def require_own_address(host):
    host = private_ipv4(host)
    command = ('[System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | '
               'ForEach-Object { $_.GetIPProperties().UnicastAddresses | '
               'ForEach-Object { $_.Address.IPAddressToString } } | ConvertTo-Json -Compress')
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=15,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        addresses = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise LanError('lan_not_own_ip') from None
    addresses = [addresses] if isinstance(addresses, str) else addresses
    if result.returncode or not isinstance(addresses, list) or host not in addresses:
        raise LanError('lan_not_own_ip')
    return host


def validate_connection(document):
    if (not isinstance(document, dict) or document.get('format') != 1
            or document.get('kind') != 'mcvs-lan-connection'
            or set(document) != {'format', 'kind', 'identity', 'bootstrap_url', 'player_name'}):
        raise LanError('lan_invalid_file')
    checked_identity(document['identity'])
    origin = validate_bootstrap_url(document['bootstrap_url'])
    from urllib.parse import urlsplit
    address = urlsplit(origin)
    if address.port != 18080 or address.hostname == '127.0.0.1':
        raise LanError('lan_invalid_file')
    if not isinstance(document['player_name'], str) or not document['player_name'].strip():
        raise LanError('lan_invalid_file')
    return dict(document, bootstrap_url=origin)


def export_player(root, profile, destination, status_reader=None):
    with profile_lease(root, profile):
        profile_offline(root, profile, status_reader)
        identity = profile_identity(root, profile, create=True)
        account = checked_identity(identity)
        if hasattr(profile, 'directory') and account != profile.account:
            raise LanError('lan_wrong_profile')
        document = strict_json(safe_local(root, profile.save_path).read_bytes())
        checked_save(document, profile.account)
        if not hasattr(profile, 'directory'):
            document = deepcopy(document)
            document['account'] = account
            document['profile']['credential'] = identity['credential']
            document['profile']['devices'] = []
            document['profile']['current_device'] = {'id': identity['device_id']}
            document['profile']['current_device_id'] = identity['device_id']
        checked_save(document, account)
        destination = Path(destination)
        if destination.exists():
            raise LanError('lan_output_exists')
        atomic_json_write(destination, {'format': 1, 'kind': 'mcvs-lan-player',
                                        'identity': identity, 'save': document})
    return destination


def register_player(root, request_path, host, destination, status_reader=None, host_profile=None):
    """Enroll one explicitly selected player while the host is stopped."""
    root, destination = Path(root).resolve(), Path(destination)
    request = read_packet(request_path)
    if request.get('kind') != 'mcvs-lan-player' or set(request) != {'format', 'kind', 'identity', 'save'}:
        raise LanError('lan_invalid_file')
    account = checked_identity(request['identity'])
    checked_save(request['save'], account)
    origin = origin_for(host)
    registry_path = safe_local(root, (host_profile.directory / 'accounts.json') if host_profile else root / 'research/runtime/local-accounts.json')
    save_path = safe_local(root, (host_profile.directory / 'data' / (account + '.json')) if host_profile else root / 'research/runtime/profiles' / (account + '.json'))
    lease = profile_lease(root, host_profile) if host_profile else MaintenanceLease(root / 'research/runtime/profile-maintenance.lock')
    with lease:
        profile_offline(root, host_profile, status_reader)
        if destination.exists():
            raise LanError('lan_output_exists')
        registry = LocalAccountRegistry('enrollment-not-a-server-credential-' + secrets.token_hex(16), registry_path)
        existing = registry.get(account)
        if existing and not registry.authenticate(account, 'fed_id', request['identity']['password']):
            raise LanError('lan_account_conflict')
        created_save = not save_path.exists()
        if created_save:
            atomic_json_write(save_path, request['save'])
        try:
            # Validate the full persisted format with the original repository.
            from .local_profiles import LocalProfileRepository
            LocalProfileRepository(root / 'client/Data/3483670556.f', account=account, storage_path=save_path)
            player = checked_save(strict_json(save_path.read_bytes()), account)
            connection = {'format': 1, 'kind': 'mcvs-lan-connection', 'identity': request['identity'],
                          'bootstrap_url': origin, 'player_name': player['PlayerName']}
            atomic_json_write(destination, connection)
            if not existing:
                registry.provision_player(account, request['identity']['password'])
        except BaseException:
            destination.unlink(missing_ok=True)
            if created_save:
                save_path.unlink(missing_ok=True)
            raise
    return {'account': account, 'name': player['PlayerName'], 'origin': origin, 'connection_file': str(destination),
            'existing_save_preserved': not created_save}


def import_connection(root, profile, source):
    document = validate_connection(read_packet(source))
    with profile_lease(root, profile):
        identity = profile_identity(root, profile)
        if identity != document['identity']:
            raise LanError('lan_wrong_profile')
        target = safe_local(root, profile_connection_dir(root, profile) / 'lan-connection.json')
        atomic_json_write(target, document)
    return document


def load_connection(root, profile, host=None):
    path = safe_local(root, profile_connection_dir(root, profile) / 'lan-connection.json')
    if not path.is_file():
        raise LanError('lan_no_connection')
    document = validate_connection(read_packet(path))
    identity = profile_identity(root, profile)
    if document['identity'] != identity:
        raise LanError('lan_wrong_profile')
    if host is not None:
        document['bootstrap_url'] = origin_for(host)
    return document


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_connection(document, timeout=3, ports=True):
    document = validate_connection(document)
    from urllib.parse import urlsplit
    host = urlsplit(document['bootstrap_url']).hostname
    if ports:
        for port in (18080, 51740, 51741):
            try:
                with socket.create_connection((host, port), timeout=timeout):
                    pass
            except OSError as error:
                raise LanError('lan_port_closed', port=port) from error
    http = build_opener(ProxyHandler({}), NoRedirects())
    identity = document['identity']
    form = {'username': checked_identity(identity), 'credential_type': 'fed_id', 'password': identity['password'],
            'device_id': identity['device_id'], 'client_id': CLIENT_ID, 'scope': 'auth lobby storage_ro storage_restricted'}
    request = Request(document['bootstrap_url'] + 'authorize', data=urlencode(form).encode('utf-8'),
                      headers={'Content-Type': 'application/x-www-form-urlencoded'})
    try:
        with http.open(request, timeout=timeout) as response:
            value = strict_json(response.read(65537))
        token = value['access_token']
        if not isinstance(token, str) or not token:
            raise ValueError()
        url = document['bootstrap_url'] + 'profiles/me/myprofile/_mcvs.gameProfile?' + urlencode({'access_token': token})
        with http.open(Request(url), timeout=timeout) as response:
            value = strict_json(response.read(MAX_PACKET + 1))
        player = value['$default']['/Profile']
        return {**summarize_player(player), 'host': host, 'account': checked_identity(identity),
                'observed_at': time.time(),
                'tcp_ports': [18080, 51740, 51741] if ports else []}
    except HTTPError as error:
        raise LanError('lan_auth_failed' if error.code in (401, 403) else 'lan_backend_failed') from None
    except (OSError, URLError, KeyError, ValueError, TypeError):
        raise LanError('lan_backend_failed') from None
