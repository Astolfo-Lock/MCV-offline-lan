"""Explicit local/LAN settings shared by launchers and protocol probes."""
from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
from urllib.parse import urlsplit

WORKSPACE = Path(__file__).resolve().parents[1]
DEFAULT_NETWORK_FILE = WORKSPACE / "research/runtime/network-settings.json"
DEFAULT_CLIENT_CONFIGS = tuple(WORKSPACE / name / "local-account.json"
                               for name in ("network-client", "network-client-two"))
PRIVATE_NETWORKS = tuple(IPv4Network(value) for value in
                         ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
VPN_NETWORKS = tuple(IPv4Network(value) for value in ("25.0.0.0/8", "26.0.0.0/8"))
SUPPORTED_NETWORKS = PRIVATE_NETWORKS + VPN_NETWORKS


def private_ipv4(host: str) -> str:
    if not isinstance(host, str):
        raise ValueError("Expected a numeric LAN or Hamachi/Radmin IPv4 address")
    try:
        address = IPv4Address(host)
    except (ValueError, TypeError) as error:
        raise ValueError("Expected a numeric LAN or Hamachi/Radmin IPv4 address") from error
    if not any(address in network for network in SUPPORTED_NETWORKS):
        raise ValueError("Expected a numeric LAN or Hamachi/Radmin IPv4 address")
    return str(address)


def validate_bootstrap_url(url: str) -> str:
    if not isinstance(url, str) or any(character.isspace() for character in url) or "?" in url or "#" in url:
        raise ValueError("Expected a local/private HTTP origin")
    try:
        address = urlsplit(url)
        port = address.port
        if (address.scheme != "http" or address.username is not None or address.password is not None
                or address.path not in {"", "/"} or address.query or address.fragment
                or (port is not None and not 1 <= port <= 65535)):
            raise ValueError("Invalid bootstrap origin")
        host = address.hostname
        if host != "127.0.0.1":
            host = private_ipv4(host)
    except (ValueError, TypeError) as error:
        raise ValueError("Expected a local/private HTTP origin") from error
    return "http://" + host + (f":{port}" if port is not None else "") + "/"


@dataclass(frozen=True)
class NetworkSettings:
    mode: str = "local"
    advertise_host: str = "127.0.0.1"

    def __post_init__(self):
        if self.mode == "local":
            if self.advertise_host != "127.0.0.1":
                raise ValueError("Local mode must advertise 127.0.0.1")
        elif self.mode == "lan":
            private_ipv4(self.advertise_host)
        else:
            raise ValueError("Network mode must be local or lan")

    @property
    def listen_host(self) -> str:
        return "127.0.0.1" if self.mode == "local" else "0.0.0.0"

    @property
    def bootstrap_url(self) -> str:
        return f"http://{self.advertise_host}:18080/"

    def document(self) -> dict:
        return {"format": 1, "mode": self.mode, "advertise_host": self.advertise_host}


def read_network_settings(path: Path | str = DEFAULT_NETWORK_FILE) -> NetworkSettings:
    path = Path(path)
    if not path.exists():
        return NetworkSettings()
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(saved, dict) or set(saved) != {"format", "mode", "advertise_host"}
                or type(saved["format"]) is not int or saved["format"] != 1):
            raise ValueError("Invalid network settings")
        return NetworkSettings(saved["mode"], saved["advertise_host"])
    except (ValueError, TypeError) as error:
        raise ValueError("Invalid network settings") from error


def configure_network(settings: NetworkSettings, *, network_file: Path | str = DEFAULT_NETWORK_FILE,
                      client_configs: tuple[Path, ...] = DEFAULT_CLIENT_CONFIGS) -> int:
    # Deferred import allows local_accounts to use URL validation without a cycle.
    if __package__:
        from .local_accounts import atomic_json_write
    else:
        from local_accounts import atomic_json_write
    updates = []
    for path in client_configs:
        path = Path(path)
        try:
            original = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(original, dict) or any(not isinstance(original.get(key), str) or not original[key]
                                                   for key in ("credential", "password", "device_id")):
                raise ValueError("Invalid client account configuration")
        except (ValueError, TypeError) as error:
            raise ValueError("Invalid client account configuration") from error
        updates.append((path, original, original | {"bootstrap_url": settings.bootstrap_url}))
    committed = []
    try:
        for path, original, updated in updates:
            atomic_json_write(path, updated)
            committed.append((path, original))
        # Publish shared settings only after both client origins are committed.
        atomic_json_write(Path(network_file), settings.document())
    except (ValueError, OSError):
        for path, original in reversed(committed):
            atomic_json_write(path, original)
        raise
    return len(updates)
