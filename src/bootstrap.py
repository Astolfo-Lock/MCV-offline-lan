"""Local backend for the recovered MCVS system-session bootstrap.

Serves local identity, profiles, configuration and discovery for the native host.
Unsupported requests fail explicitly.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit, unquote, quote, urlencode
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

if __package__:
    from .local_store import LocalStore
    from .map_rotation import MapRotation
    from .profile_maintenance import MaintenanceLease, MaintenanceBusy
    from .local_networking import SUPPORTED_NETWORKS
    from .local_profiles import (LocalProfileRepository, UnknownProfileAccount, UnknownProfileSelector,
                                 InvalidProfileUpdate, ProfileConflict, MultiProfileRepository)
    from .local_accounts import LocalAccountRegistry, SERVER_SCOPES, DEFAULT_ACCOUNTS_FILE, SERVER_ACCOUNT
else:
    from local_store import LocalStore
    from map_rotation import MapRotation
    from profile_maintenance import MaintenanceLease, MaintenanceBusy
    from local_networking import SUPPORTED_NETWORKS
    from local_profiles import (LocalProfileRepository, UnknownProfileAccount, UnknownProfileSelector,
                                InvalidProfileUpdate, ProfileConflict, MultiProfileRepository)
    from local_accounts import LocalAccountRegistry, SERVER_SCOPES, DEFAULT_ACCOUNTS_FILE, SERVER_ACCOUNT

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 18080
ALLOWED_SCOPES = SERVER_SCOPES
TOKEN_LIFETIME_SECONDS = 3600
TICKET_LIFETIME_SECONDS = 120
ANUBIS_NONCE = "LocalAnubisNonce"
ANUBIS_CREDENTIAL = "system:Anubis"
MAX_BODY_BYTES = 16384
MAX_PROFILE_BODY_BYTES = 4 * 1024 * 1024
MAX_FINDER_BODY_BYTES = 1024 * 1024
MAX_DISCOVERY_ROOMS = 64
HOSTED_ROOM_VISIBILITY_GRACE = 30
LOCAL_ANUBIS_SOCKET_IDLE_SECONDS = 30
FINDER_ORIGIN = "http://127.0.0.1:51750"
RFC1918_NETWORKS = tuple(IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
DEFAULT_SECRET_FILE = Path(__file__).resolve().parents[1] / "research/runtime/host-secret.txt"
DEFAULT_PROFILE_FILE = Path(__file__).resolve().parents[1] / "research/runtime/local-profile.json"


@dataclass(frozen=True)
class TokenRecord:
    scopes: frozenset[str]
    expires_at: float
    client_id: str
    account: str = "local-server"
    credential: str = "fed_id:local-server"
    actor_account: str = SERVER_ACCOUNT
    actor_role: str = "server"

    def claims(self) -> dict[str, str]:
        return {"account": self.account, "credential": self.credential,
                "client_id": self.client_id, "scope": " ".join(sorted(self.scopes))}


class TokenStore:
    """Scoped opaque local tokens, never accepted from an external issuer."""

    def __init__(self):
        self._tokens: dict[str, TokenRecord] = {}
        self._tickets: dict[str, tuple[str, str, float]] = {}
        self._lock = threading.Lock()

    def issue(self, scopes: frozenset[str], client_id: str = "local", *, account: str = SERVER_ACCOUNT,
              actor_account: str = SERVER_ACCOUNT, actor_role: str = "server") -> str:
        if not scopes or not scopes <= ALLOWED_SCOPES:
            raise ValueError("Unsupported scopes")
        if not client_id:
            raise ValueError("Missing client ID")
        token = "local." + secrets.token_urlsafe(32)
        now = time.monotonic()
        with self._lock:
            self._tokens = {key: record for key, record in self._tokens.items() if record.expires_at > now}
            self._tickets = {key: record for key, record in self._tickets.items() if record[2] > now}
            self._tokens[token] = TokenRecord(scopes, now + TOKEN_LIFETIME_SECONDS, client_id,
                                              account, "fed_id:" + account, actor_account, actor_role)
        return token

    def permits(self, token: str, scope: str) -> bool:
        with self._lock:
            record = self._tokens.get(token)
        return bool(record and record.expires_at > time.monotonic() and scope in record.scopes)

    def is_server_actor(self, token: str) -> bool:
        with self._lock:
            record = self._tokens.get(token)
        return bool(record and record.expires_at > time.monotonic()
                    and record.actor_role == "server" and record.actor_account == SERVER_ACCOUNT)

    def verify(self, token: str, *, nonce: str | None = None,
               credential: str | None = None) -> dict[str, str] | None:
        """Plain tokens identify Finder users; tickets require the Anubis context."""
        now = time.monotonic()
        with self._lock:
            if nonce is not None or credential is not None:
                ticket = self._tickets.get(token)
                if (not ticket or ticket[2] <= now or nonce != ticket[1]
                        or credential != ANUBIS_CREDENTIAL):
                    return None
                record = self._tokens.get(ticket[0])
            else:
                record = self._tokens.get(token)
            if not record or record.expires_at <= now:
                return None
            return record.claims()

    def encrypt(self, token: str, nonce: str) -> str | None:
        """Issue an opaque, expiring ticket instead of emulating upstream crypto."""
        now = time.monotonic()
        with self._lock:
            record = self._tokens.get(token)
            if (nonce != ANUBIS_NONCE or not record or record.expires_at <= now
                    or not {"lobby", "lobby_admin"} & record.scopes):
                return None
            ticket = "ticket." + secrets.token_urlsafe(32)
            self._tickets = {key: saved for key, saved in self._tickets.items() if saved[2] > now}
            self._tickets[ticket] = (token, nonce, min(record.expires_at, now + TICKET_LIFETIME_SECONDS))
            return ticket


def read_secret(path: Path) -> str:
    secret = path.read_text(encoding="utf-8").strip()
    if len(secret) < 32 or any(character.isspace() for character in secret):
        raise ValueError("The host secret must contain at least 32 non-whitespace characters")
    return secret


def validate_hosts(listen_host: str, advertise_host: str) -> tuple[str, str]:
    """Accept loopback, LAN and configured Hamachi/Radmin IPv4 ranges."""
    try:
        listen = IPv4Address(listen_host)
        advertise = IPv4Address(advertise_host)
    except ValueError as error:
        raise ValueError("Hosts must be numeric IPv4 addresses") from error
    private_listen = any(listen in network for network in SUPPORTED_NETWORKS)
    private_advertise = any(advertise in network for network in SUPPORTED_NETWORKS)
    if str(listen) not in {LOOPBACK, "0.0.0.0"} and not private_listen:
        raise ValueError("Listen host must be 127.0.0.1, 0.0.0.0 or RFC1918 IPv4")
    if str(advertise) != LOOPBACK and not private_advertise:
        raise ValueError("Advertise host must be 127.0.0.1 or RFC1918 IPv4")
    if str(listen) == LOOPBACK and private_advertise:
        raise ValueError("A loopback listener cannot advertise a LAN address")
    return str(listen), str(advertise)


class NoFinderRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Finder is fixed on loopback; redirects must never widen its destination.
        return None


class HostedRoomUnavailable(ValueError):
    """The shared classic match exists but cannot admit this player yet."""


class BootstrapServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], secret: str, *, profile_file: Path | str | None = None,
                 accounts_file: Path | str | None = None, accounts: LocalAccountRegistry | None = None,
                 profile_directory: Path | str | None = None, advertise_host: str | None = None,
                 rotation: MapRotation | None = None):
        if advertise_host is None and address[0] != LOOPBACK:
            raise ValueError("Non-loopback binding requires an explicit advertise_host")
        listen, self.advertise_host = validate_hosts(address[0], advertise_host or LOOPBACK)
        if len(secret) < 32 or any(character.isspace() for character in secret):
            raise ValueError("Invalid host secret")
        self.secret = secret
        self.accounts = accounts or LocalAccountRegistry(secret, accounts_file)
        self.tokens = TokenStore()
        self.finder_http = build_opener(ProxyHandler({}), NoFinderRedirects())
        self.hosted_room_lock = threading.Lock()
        self.hosted_rooms = {}
        self.rotation = rotation or MapRotation()
        self.store = LocalStore()
        self.profiles = MultiProfileRepository(self.accounts, client_id="2620:70425:1.17.30:steam:steam",
                                               legacy_profile_file=profile_file, profile_directory=profile_directory)
        # Validate the legacy save at startup, preserving the former fail-fast behavior.
        self.profiles.get_profile(SERVER_ACCOUNT, "credential")
        super().__init__((listen, address[1]), BootstrapHandler)

    @property
    def origin(self) -> str:
        return f"http://{self.advertise_host}:{self.server_port}"

    def find_rooms(self, client_id: str, server_type: str | None, limit: int, room_id: str | None = None) -> list[dict]:
        parameters = {"limit": str(limit)}
        if server_type is not None:
            parameters["server_type"] = server_type
        if room_id is not None:
            parameters["id"] = room_id
        url = FINDER_ORIGIN + "/rooms/" + quote(client_id, safe="") + "?" + urlencode(parameters)
        # HTTP.sys matches the native localhost URL prefix against Host, while
        # connecting to a literal loopback IP avoids any DNS or caller authority.
        request = Request(url, headers={"Host": "localhost:51750"})
        try:
            with self.finder_http.open(request, timeout=5) as response:
                if response.status != 200:
                    raise ValueError("Finder request failed")
                body = response.read(MAX_FINDER_BODY_BYTES + 1)
            if len(body) > MAX_FINDER_BODY_BYTES:
                raise ValueError("Finder response exceeds the size limit")
            def invalid_constant(value):
                raise ValueError("Invalid JSON constant")
            rooms = json.loads(body.decode("utf-8"), parse_constant=invalid_constant)
            if not isinstance(rooms, list) or len(rooms) > min(limit, MAX_DISCOVERY_ROOMS):
                raise ValueError("Invalid room array")
            for room in rooms:
                if (not isinstance(room, dict) or not isinstance(room.get("id", room.get("room_id")), str)
                        or not room.get("id", room.get("room_id")) or room.get("client_id") != client_id
                        or not isinstance(room.get("server_type"), str) or not room["server_type"]
                        or (server_type is not None and room["server_type"] != server_type)
                        or not isinstance(room.get("members"), list)
                        or any(not isinstance(member, dict) for member in room["members"])):
                    raise ValueError("Invalid room record")
            return rooms
        except (OSError, ValueError, RecursionError) as error:
            raise ValueError("Local Finder is unavailable or returned invalid rooms") from error


    def quick_launch_ts(self, client_id: str, token: str) -> dict:
        return self._quick_launch_room(client_id, token, "ts")

    @staticmethod
    def has_playable_slot(room: dict, account: str) -> bool:
        # Mirror LocalNetworking.HasPlayableSlot; permission enforcement remains
        # in the original Lobby's authenticated Join, including bot replacement.
        if room.get("server_type") != "gs" or room.get("game_started") is not True or room.get("_matchOver", 0) == 1:
            return False
        members = room["members"]
        if any(member.get("fed_id") == account for member in members):
            return True
        humans = sum(member.get("fed_id") != "local-server" and not member.get("_isSpectator", False) for member in members)
        return humans < 8 and (not room.get("full", False) or "bot" in (room.get("reservations") or []))

    def acquire_hosted_room(self, client_id: str, token: str, account: str) -> dict:
        # Only an authenticated player request enters this critical section.
        # Serialize discovery + creation so concurrent players share a room.
        with self.hosted_room_lock:
            rooms = self.find_rooms(client_id, "gs", MAX_DISCOVERY_ROOMS)
            pinned = self.hosted_rooms.get(client_id)
            pinned_id = pinned[0]['room_id'] if pinned else None
            # Finder can briefly omit a newly created room. Return its validated
            # descriptor during that window instead of creating a second match.
            if pinned and not any(room.get('id', room.get('room_id')) == pinned_id for room in rooms):
                if time.monotonic() < pinned[1]:
                    if pinned[0].get('game_started') is not True:
                        raise HostedRoomUnavailable('classic_match_starting')
                    if not self.has_playable_slot(pinned[0], account):
                        raise HostedRoomUnavailable('classic_match_full')
                    self.rotation.commit_room(pinned_id)
                    return dict(pinned[0])
            active = [room for room in rooms if room.get('_matchOver', 0) != 1]
            if active:
                # Keep the chosen room stable. On backend restart, favor humans
                # over empty bot rooms, independently of Finder's array order.
                active.sort(key=lambda room: (
                    room.get('id', room.get('room_id')) != pinned_id,
                    not any(member.get('fed_id') == account for member in room['members']),
                    -sum(member.get('fed_id') != 'local-server' and not member.get('_isSpectator', False)
                         for member in room['members']),
                    room.get('id', room.get('room_id'))))
                result = dict(active[0])
                result.update(success=True, room_id=result.get('id', result.get('room_id')))
                self._validate_room_coordinates(result)
                self.hosted_rooms[client_id] = (result, time.monotonic() + HOSTED_ROOM_VISIBILITY_GRACE)
                if result.get('game_started') is not True:
                    raise HostedRoomUnavailable('classic_match_starting')
                if not self.has_playable_slot(result, account):
                    raise HostedRoomUnavailable('classic_match_full')
                self.rotation.commit_room(result['room_id'])
                return result
            self.hosted_rooms.pop(client_id, None)
            self.rotation.prepare_new_room()
            result = self._quick_launch_room(client_id, token, "gs")
            self.hosted_rooms[client_id] = (result, time.monotonic() + HOSTED_ROOM_VISIBILITY_GRACE)
            self.rotation.commit_room(result['room_id'])
            if result.get('game_started') is not True:
                raise HostedRoomUnavailable('classic_match_starting')
            if not self.has_playable_slot(result, account):
                raise HostedRoomUnavailable('classic_match_full')
            return result

    def _validate_room_coordinates(self, room: dict):
        if (not isinstance(room, dict) or room.get("success") is not True
                or not isinstance(room.get("room_id"), str) or not room["room_id"]
                or room.get("controller_host") != self.advertise_host
                or room.get("lobby_host") != self.advertise_host
                or room.get("controller_tcp_port") != 51741 or room.get("lobby_tcp_port") != 51740):
            raise ValueError("Invalid hosted room coordinates")

    def _quick_launch_room(self, client_id: str, token: str, server_type: str) -> dict:
        if server_type not in {"ts", "gs"}:
            raise ValueError("Unsupported server type")
        # Only this original local Finder receives the verified player's token.
        request = Request(FINDER_ORIGIN + "/rooms/" + quote(client_id, safe="") + "/quick_launch",
                          data=urlencode({"access_token": token, "server_type": server_type}).encode(),
                          headers={"Host": "localhost:51750", "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with self.finder_http.open(request, timeout=10) as response:
                if response.status != 200:
                    raise ValueError("Finder launch failed")
                body = response.read(MAX_FINDER_BODY_BYTES + 1)
            if len(body) > MAX_FINDER_BODY_BYTES:
                raise ValueError("Finder response exceeds size limit")
            room = json.loads(body.decode("utf-8"))
            # Native QuickLaunch contains only controller coordinates. Validate
            # those before resolving missing lobby coordinates from the fixed Finder.
            if (isinstance(room, dict) and room.get("success") is True
                    and isinstance(room.get("room_id"), str) and room["room_id"]
                    and room.get("controller_host") == self.advertise_host
                    and room.get("controller_tcp_port") == 51741 and "lobby_host" not in room):
                matches = [item for item in self.find_rooms(client_id, server_type, MAX_DISCOVERY_ROOMS)
                           if item.get("id", item.get("room_id")) == room["room_id"]]
                if len(matches) != 1:
                    raise ValueError("Launched room not found")
                complete = dict(matches[0])
                # Discovery coordinates must agree with the launch descriptor.
                if complete.get("controller_host") != room["controller_host"] or complete.get("controller_tcp_port") != room["controller_tcp_port"]:
                    raise ValueError("Launched controller mismatch")
                complete.update({"success": True, "room_id": room["room_id"]})
                room = complete
            self._validate_room_coordinates(room)
            if server_type == "gs":
                claims = self.tokens.verify(token)
                if (claims is None or room.get("client_id") != client_id or room.get("server_type") != "gs"
                        or not isinstance(room.get("members"), list)
                        or any(not isinstance(member, dict) for member in room["members"])
                        or type(room.get('game_started')) is not bool or room.get('_matchOver', 0) == 1):
                    raise ValueError("Invalid gameplay room")
            return room
        except (OSError, ValueError, RecursionError) as error:
            raise ValueError("Local Finder launch unavailable") from error


class BootstrapHandler(BaseHTTPRequestHandler):
    server: BootstrapServer

    def log_message(self, format, *args):
        # The stock request log can expose credentials or tokens in query strings.
        pass

    def _authorize_token(self, token, *, all_of=(), any_of=()):
        # The shipped Federation renews a cached token on 401, but aborts on
        # 403. Expiration is authentication failure; missing permission on a
        # still-valid token remains forbidden. Preserve lifetime and scope rules.
        claims = self.server.tokens.verify(token)
        if claims is None:
            self._reply(401, {'error': 'invalid_token'})
            return None
        scopes = frozenset(claims['scope'].split())
        if not set(all_of) <= scopes or (any_of and not scopes.intersection(any_of)):
            self._reply(403, {'error': 'insufficient_scope'})
            return None
        return claims

    def _reply(self, status: int, data, *, text: bool = False, etag: str | None = None):
        body = (data if text else json.dumps(data, separators=(",", ":"))).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8" if text else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if etag is not None:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = urlsplit(self.path)
        datacenters = re.fullmatch(r"/config/[^/]+/datacenters", route.path)
        if route.path.startswith("/unavailable/"):
            self._reply(503, {"error": "commerce_unavailable_in_local_restoration"})
            return
        urls = re.fullmatch(r"/config/[^/]+/datacenters/local/urls", route.path)
        lobby_config = re.fullmatch(r"/lobbyconfigs/([^/]+)/([^/]+)", route.path)
        profile_route = re.fullmatch(r"/profiles/([^/]+)/myprofile(?:/([^/]+))?", route.path)
        rooms_route = re.fullmatch(r"/rooms/([^/]+)", route.path)
        if datacenters:
            self._reply(200, [{"name": "local", "preferred": True, "status": "none", "country_code": "CL"}])
        elif urls:
            self._reply(200, {"status": "none", "pandora": self.server.origin + "/pandora/",
                              "ecomm_api_root": self.server.origin + "/unavailable/ecomm/",
                              "crm_iap": self.server.origin + "/unavailable/crm-iap/"})
        elif route.path in {"/pandora/locate/auth", "/locate/auth"}:
            self._reply(200, self.server.origin + "/auth/", text=True)
        elif route.path in {"/pandora/locate/matchmaker", "/locate/matchmaker"}:
            self._reply(200, self.server.origin + "/", text=True)
        elif route.path in {"/pandora/locate/config", "/locate/config"}:
            self._reply(200, self.server.origin + "/", text=True)
        elif route.path in {"/pandora/locate/storage", "/locate/storage"}:
            self._reply(200, self.server.origin + "/", text=True)
        elif route.path in {"/pandora/locate/groupchat", "/locate/groupchat"}:
            self._reply(200, self.server.origin + "/", text=True)
        elif route.path in {"/pandora/locate/social", "/locate/social"}:
            self._reply(200, self.server.origin + "/", text=True)
        elif route.path in {'/users/me', '/auth/users/me'}:
            fields = self._query_fields(route.query, {'access_token'})
            if fields is None:
                return
            token = fields['access_token']
            claims = self._authorize_token(token, all_of=('auth',))
            if claims is None:
                return
            account = self.server.accounts.get(claims['account'])
            if account is None:
                self._reply(404, {'error': 'unknown_account'})
                return
            self._reply(200, {'account': account.name, 'credentials': ['fed_id:' + account.name]})
        elif route.path == '/configs/users/me':
            fields = self._query_fields(route.query, {'access_token'})
            if fields is None:
                return
            if self._authorize_token(fields['access_token'], all_of=('config', 'storage_ro')) is None:
                return
            self._reply(200, self.server.store.configuration(self._store_player(fields['access_token'])))
        elif route.path == '/events' or re.fullmatch(r'/events/[A-Za-z0-9_-]{1,128}', route.path):
            listing = route.path == '/events'
            fields = self._query_fields(route.query, {'access_token', 'event_ids'} if listing else {'access_token'},
                                        {'language'})
            if fields is None:
                return
            if self._authorize_token(fields['access_token'], all_of=('social',)) is None:
                return
            ids = fields['event_ids'].split(',') if listing else [route.path.rsplit('/', 1)[1]]
            if len(ids) > 128 or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) for value in ids):
                self._reply(400, {'error': 'invalid_event_ids'})
                return
            events = self.server.store.events(ids, self._store_player(fields['access_token']))
            if not listing and not events:
                self._reply(404, {'error': 'unknown_event'})
                return
            self._reply(200, events if listing else events[0])
        elif rooms_route:
            fields = self._query_fields(route.query, {"access_token"}, {"server_type", "limit", "id"})
            if fields is None:
                return
            token = fields["access_token"]
            claims = self._authorize_token(token, any_of=('auth', 'lobby'))
            if claims is None:
                return
            client_id = unquote(rooms_route.group(1))
            if claims["client_id"] != client_id:
                self._reply(403, {"error": "invalid_client"})
                return
            try:
                if "id" in fields and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", fields["id"]):
                    raise ValueError("Invalid room id")
                limit_text = fields.get("limit", str(MAX_DISCOVERY_ROOMS))
                if not re.fullmatch(r"[0-9]{1,2}", limit_text):
                    raise ValueError("Invalid limit")
                limit = int(limit_text)
                if not 1 <= limit <= MAX_DISCOVERY_ROOMS:
                    raise ValueError("Invalid limit")
            except ValueError:
                self._reply(400, {"error": "invalid_limit"})
                return
            try:
                rooms = self.server.find_rooms(client_id, fields.get("server_type"), limit, fields.get("id"))
            except ValueError:
                self._reply(503, {"error": "finder_unavailable"})
                return
            self._reply(200, rooms)
        elif route.path in {"/configs/users/me/game", "/configs/users/me/game.CrashlyticsParams.Enable"}:
            fields = self._query_fields(route.query, {"access_token"})
            if fields is None:
                return
            if self._authorize_token(fields['access_token'], all_of=('config', 'storage_ro')) is None:
                return
            # Explicit local campaign: keep the installation's tables without remote overrides.
            self._reply(200, False if route.path.endswith('CrashlyticsParams.Enable') else {"_ServerConfig": {"default": {}, "clients": {}}})
        elif profile_route:
            fields = self._query_fields(route.query, {"access_token"}, {"include_fields"})
            if fields is None:
                return
            token = fields['access_token']
            claims = self._authorize_token(token, any_of=('storage_ro', 'storage_admin'))
            if claims is None:
                return
            account, selector = profile_route.groups()
            account = unquote(account)
            account = claims['account'] if account == 'me' else account.removeprefix('fed_id:')
            if account != claims['account'] and not (self.server.tokens.is_server_actor(token)
                                                     and self.server.tokens.permits(token, 'storage_admin')):
                self._reply(403, {'error': 'profile_identity_mismatch'})
                return
            try:
                profile, etag = self.server.profiles.read_profile(account, unquote(selector) if selector else None, fields.get('include_fields'))
            except (UnknownProfileAccount, UnknownProfileSelector, ValueError):
                self._reply(404, {'error': 'unknown_profile_selector'})
                return
            self._reply(200, profile, etag=etag)
        elif route.path in {"/verify", "/auth/verify"}:
            fields = self._query_fields(route.query, {"access_token"}, {"nonce", "credential"})
            if fields is None:
                return
            claims = self.server.tokens.verify(fields["access_token"], nonce=fields.get("nonce"),
                                                credential=fields.get("credential"))
            self._reply(200, claims) if claims else self._reply(401, {"error": "invalid_token"})
        elif route.path in {"/encrypt_token", "/auth/encrypt_token"}:
            fields = self._query_fields(route.query, {"access_token", "nonce"})
            if fields is None:
                return
            if self._authorize_token(fields['access_token'], any_of=('lobby', 'lobby_admin')) is None:
                return
            ticket = self.server.tokens.encrypt(fields["access_token"], fields["nonce"])
            self._reply(200, ticket, text=True) if ticket else self._reply(400, {"error": "invalid_nonce"})
        elif lobby_config:
            fields = self._query_fields(route.query, {"access_token"})
            if fields is None:
                return
            token = fields["access_token"]
            claims = self._authorize_token(token, all_of=('lobby_game_admin',))
            if claims is None:
                return
            client_id, server_type = lobby_config.groups()
            if claims is None or claims["client_id"] != client_id:
                self._reply(403, {"error": "invalid_client"})
                return
            if server_type not in {"gs", "ts"}:
                self._reply(404, {"error": "unknown_game_config"})
                return
            level = self.server.rotation.level if server_type == "gs" else "Levels/Menus.level"
            self._reply(200, {"game": {"server_type": server_type, "room_capacity": 10,
                                      "room_timeout": 600, "socket_timeout": LOCAL_ANUBIS_SOCKET_IDLE_SECONDS,
                                      "reconnect_grace_period": 10, "room_launch_timeout": 60,
                                      "midgame_join": True,
                                      "cmd_args": f"-ServerType\n{server_type}\n-Level\n{level}"},
                              "automatchers": {}})
        else:
            self._reply(404, {"error": "unsupported_route"})

    def _store_player(self, token):
        claims = self.server.tokens.verify(token)
        template = self.server.profiles.get_profile(claims['account'], '_mcvs.gameProfile')
        return template.get('$default', {}).get('/Profile', {})

    def _query_fields(self, query: str, required: set[str], optional: set[str] | None = None):
        try:
            fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
            if (not required <= fields.keys() or not fields.keys() <= required | (optional or set())
                    or any(len(values) != 1 or not values[0] for values in fields.values())):
                raise ValueError("Invalid query")
        except ValueError:
            self._reply(400, {"error": "invalid_request"})
            return None
        return {key: values[0] for key, values in fields.items()}

    def _quick_launch_ts(self, route, client_id, *, hosted=False):
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self._reply(415, {"error": "unsupported_media_type"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY_BYTES:
                self._reply(413 if length > MAX_BODY_BYTES else 400, {"error": "invalid_body_length"})
                return
            self.connection.settimeout(5)
            fields = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True,
                              strict_parsing=True, max_num_fields=8)
            if set(fields) != {"access_token", "server_type"} or any(len(v) != 1 or not v[0] for v in fields.values()):
                raise ValueError("Invalid fields")
        except (ValueError, UnicodeError, OSError):
            self._reply(400, {"error": "invalid_request"})
            return
        if route.query:
            self._reply(400, {"error": "invalid_request"})
            return
        token = fields["access_token"][0]
        claims = self._authorize_token(token, all_of=('lobby',))
        if claims is None:
            return
        if claims["client_id"] != client_id:
            self._reply(403, {"error": "invalid_client"})
            return
        if fields["server_type"][0] != ("gs" if hosted else "ts"):
            self._reply(400, {"error": "unsupported_server_type"})
            return
        try:
            room = (self.server.acquire_hosted_room(client_id, token, claims["account"]) if hosted
                    else self.server.quick_launch_ts(client_id, token))
        except HostedRoomUnavailable as error:
            self._reply(409, {"error": str(error)})
            return
        except (ValueError, OSError):
            self._reply(503, {"error": "finder_unavailable"})
            return
        self._reply(200, room)

    def _filter_local_name(self, query):
        if query:
            self._reply(400, {"error": "invalid_request"})
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self._reply(415, {"error": "unsupported_media_type"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                self._reply(413 if length > 4096 else 400, {"error": "invalid_body_length"})
                return
            self.connection.settimeout(5)
            fields = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True,
                              strict_parsing=True, max_num_fields=2)
            if set(fields) != {"access_token", "message"} or any(len(values) != 1 for values in fields.values()):
                raise ValueError("Invalid name filter request")
        except (ValueError, UnicodeError, OSError):
            self._reply(400, {"error": "invalid_request"})
            return
        if self._authorize_token(fields["access_token"][0], all_of=("chat",)) is None:
            return
        message = fields["message"][0]
        # The local service checks the format. The online moderation dictionary is unavailable.
        rejected = not message.strip() or len(message) > 64 or not message.isprintable()
        self._reply(200, {"matches": rejected, "result": "" if rejected else message})

    def do_POST(self):
        route = urlsplit(self.path)
        if re.fullmatch(r"/chat/words(?:/[A-Za-z0-9_-]{1,24})?/filter", route.path):
            self._filter_local_name(route.query)
            return
        if route.path.startswith("/unavailable/"):
            self._reply(503, {"error": "commerce_unavailable_in_local_restoration"})
            return
        hosted_route = re.fullmatch(r"/rooms/([^/]+)/hosted_match", route.path)
        if hosted_route:
            self._quick_launch_ts(route, unquote(hosted_route.group(1)), hosted=True)
            return
        quick_route = re.fullmatch(r"/rooms/([^/]+)/quick_launch", route.path)
        if quick_route:
            self._quick_launch_ts(route, unquote(quick_route.group(1)))
            return
        profile_route = re.fullmatch(r"/profiles/([^/]+)/myprofile(?:/([^/]+))?", route.path)
        if profile_route:
            self._save_profile(route, profile_route)
            return
        if route.path not in {"/auth/authorize", "/authorize"}:
            self._reply(404, {"error": "unsupported_route"})
            return
        if route.query:
            self._reply(400, {"error": "invalid_request"})
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self._reply(415, {"error": "unsupported_media_type"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY_BYTES:
                self._reply(413 if length > MAX_BODY_BYTES else 400, {"error": "invalid_body_length"})
                return
            self.connection.settimeout(5)
            body = self.rfile.read(length).decode("utf-8", errors="strict")
            fields = parse_qs(body, keep_blank_values=True, strict_parsing=True, max_num_fields=64)
        except (ValueError, UnicodeError, OSError):
            self._reply(400, {"error": "invalid_request"})
            return
        required = {"username", "credential_type", "password", "device_id", "client_id", "scope"}
        if not required <= fields.keys() or any(len(values) != 1 for values in fields.values()):
            self._reply(400, {"error": "invalid_request"})
            return
        represented = {"for_username", "for_credential_type"}
        if any(name not in required | represented and not name.startswith("device_") for name in fields):
            self._reply(400, {"error": "unsupported_parameter"})
            return
        actor = self.server.accounts.authenticate(fields["username"][0], fields["credential_type"][0], fields["password"][0])
        if actor is None:
            self._reply(401, {"error": "invalid_credentials"})
            return
        target = actor
        if represented & fields.keys():
            if not represented <= fields.keys():
                self._reply(400, {"error": "incomplete_represented_identity"})
                return
            if actor.role != "server":
                self._reply(403, {"error": "represented_identity_forbidden"})
                return
            target = self.server.accounts.get(fields["for_username"][0])
            if target is None or fields["for_credential_type"][0] != "fed_id":
                self._reply(403, {"error": "unknown_local_identity"})
                return
        if not fields["client_id"][0] or not fields["device_id"][0]:
            self._reply(400, {"error": "invalid_request"})
            return
        requested = fields["scope"][0].split()
        scopes = frozenset(requested)
        if not scopes or not scopes <= actor.allowed_scopes or len(requested) != len(scopes):
            self._reply(403, {"error": "invalid_scope"})
            return
        token = self.server.tokens.issue(scopes, client_id=fields["client_id"][0], account=target.name,
                                         actor_account=actor.name, actor_role=actor.role)
        self._reply(200, {"access_token": token, "scope": " ".join(requested),
                          "token_type": "Bearer", "expires_in": TOKEN_LIFETIME_SECONDS})

    def _save_profile(self, route, profile_route):
        # FedRequestMessage puts access_token and object in its form body for POST.
        if route.query:
            self._reply(400, {"error": "invalid_request"})
            return
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            self._reply(415, {"error": "unsupported_media_type"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_PROFILE_BODY_BYTES:
                self._reply(413 if length > MAX_PROFILE_BODY_BYTES else 400, {"error": "invalid_body_length"})
                return
            self.connection.settimeout(5)
            encoded = self.rfile.read(length)
            if len(encoded) != length:
                raise ValueError("Incomplete body")
            fields = parse_qs(encoded.decode("utf-8", errors="strict"), keep_blank_values=True,
                              strict_parsing=True, max_num_fields=4)
            required = {"access_token", "object"}
            if (not required <= fields.keys()
                    or not fields.keys() <= required | {"operation", "visibility"}
                    or any(len(values) != 1 or not values[0] for values in fields.values())):
                raise ValueError("Invalid profile request")
            fields = {key: values[0] for key, values in fields.items()}
        except (ValueError, UnicodeError, OSError):
            self._reply(400, {"error": "invalid_request"})
            return
        token = fields["access_token"]
        claims = self._authorize_token(token, any_of=('storage_restricted', 'storage_admin'))
        if claims is None:
            return
        account, selector = profile_route.groups()
        account = unquote(account)
        account = claims["account"] if account == "me" else account.removeprefix("fed_id:")
        selector = unquote(selector) if selector else None
        if account != claims["account"] and not (self.server.tokens.is_server_actor(token)
                                                 and self.server.tokens.permits(token, "storage_admin")):
            self._reply(403, {"error": "profile_identity_mismatch"})
            return
        if selector == "_mcvs.currentMatch" and not self.server.tokens.permits(token, "storage_admin"):
            self._reply(403, {"error": "insufficient_scope"})
            return
        visibility = fields.get("visibility")
        if visibility is not None and visibility != ("restricted" if selector else '{"*":"restricted"}'):
            self._reply(400, {"error": "unsupported_visibility"})
            return
        try:
            value = json.loads(fields["object"], parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
            # Current-match metadata is owned by the server even in a root merge.
            if (selector in {None, "_mcvs"} and isinstance(value, dict)
                    and not self.server.tokens.permits(token, "storage_admin")
                    and "currentMatch" in (value if selector == "_mcvs" else value.get("_mcvs", {}))):
                self._reply(403, {"error": "insufficient_scope"})
                return
            result, etag = self.server.profiles.save_profile(
                account, value, selector, operation=fields.get("operation", "set"),
                if_match=self.headers.get("If-Match"))
        except ProfileConflict:
            self._reply(412, {"error": "profile_conflict"})
            return
        except (UnknownProfileAccount, UnknownProfileSelector):
            self._reply(404, {"error": "unknown_profile_selector"})
            return
        except (ValueError, TypeError, RecursionError):
            self._reply(400, {"error": "invalid_profile_update"})
            return
        except OSError:
            self._reply(500, {"error": "profile_save_failed"})
            return
        self._reply(200, result, etag=etag)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--listen-host", default=LOOPBACK)
    parser.add_argument("--advertise-host", default=LOOPBACK)
    parser.add_argument("--secret-file", type=Path, default=DEFAULT_SECRET_FILE)
    parser.add_argument("--profile-file", type=Path, default=DEFAULT_PROFILE_FILE)
    parser.add_argument("--accounts-file", type=Path, default=DEFAULT_ACCOUNTS_FILE)
    args = parser.parse_args()
    try:
        listen_host, advertise_host = validate_hosts(args.listen_host, args.advertise_host)
    except ValueError as error:
        parser.error(str(error))
    lock_path = Path(__file__).resolve().parents[1] / "research/runtime/profile-maintenance.lock"
    try:
        with MaintenanceLease(lock_path):
            server = BootstrapServer((listen_host, args.port), read_secret(args.secret_file), profile_file=args.profile_file,
                                      accounts_file=args.accounts_file, advertise_host=advertise_host,
                                      rotation=MapRotation(Path(__file__).resolve().parents[1]))
            print(f"MCVS backend listening on {listen_host}:{server.server_port}; advertised origin {server.origin}")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
    except MaintenanceBusy as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
