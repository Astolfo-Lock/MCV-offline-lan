"""Explicitly provisioned local server/player accounts; no HTTP registration."""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
import threading
if __package__:
    from .local_networking import validate_bootstrap_url
else:
    from local_networking import validate_bootstrap_url

WORKSPACE = Path(__file__).resolve().parents[1]
DEFAULT_ACCOUNTS_FILE = WORKSPACE / "research/runtime/local-accounts.json"
SERVER_ACCOUNT = "local-server"
PLAYER_SCOPES = frozenset({"auth", "lobby", "config", "storage_ro", "storage_restricted", "social", "chat"})
SERVER_SCOPES = PLAYER_SCOPES | {"auth_admin_ro", "lobby_admin", "lobby_game_admin", "storage_admin"}
PASSWORD_ITERATIONS = 200_000
ACCOUNT_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")


def validate_account(account: str) -> str:
    if not isinstance(account, str) or ACCOUNT_PATTERN.fullmatch(account) is None:
        raise ValueError("Account names must be 1-32 lowercase letters, digits, hyphens or underscores")
    return account


def atomic_json_write(path: Path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary_path = Path(stream.name)
            json.dump(document, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


@dataclass(frozen=True)
class Account:
    name: str
    role: str

    @property
    def allowed_scopes(self):
        return SERVER_SCOPES if self.role == "server" else PLAYER_SCOPES


class LocalAccountRegistry:
    """Password hashes for players; the legacy host password remains external."""

    def __init__(self, server_secret: str, path: Path | str | None = None):
        self._server_secret = server_secret
        self.path = Path(path) if path is not None else None
        self._lock = threading.RLock()
        self._players = {}
        if self.path is not None and self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or saved.get("format") != 1 or not isinstance(saved.get("accounts"), dict):
                raise ValueError("Unrecognized local account registry")
            for name, record in saved["accounts"].items():
                validate_account(name)
                if (name == SERVER_ACCOUNT or not isinstance(record, dict)
                        or record.get("role") != "player" or record.get("algorithm") != "pbkdf2_sha256"
                        or record.get("iterations") != PASSWORD_ITERATIONS):
                    raise ValueError("Invalid account record")
                try:
                    salt = base64.b64decode(record["salt"], validate=True)
                    digest = base64.b64decode(record["digest"], validate=True)
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError("Invalid account password hash") from error
                if len(salt) != 32 or len(digest) != 32:
                    raise ValueError("Invalid account password hash")
            self._players = saved["accounts"]

    def get(self, name: str) -> Account | None:
        with self._lock:
            if name == SERVER_ACCOUNT:
                return Account(name, "server")
            return Account(name, "player") if name in self._players else None

    def list_accounts(self):
        with self._lock:
            return [Account(SERVER_ACCOUNT, "server")] + [Account(name, "player") for name in sorted(self._players)]

    def authenticate(self, name: str, credential_type: str, password: str) -> Account | None:
        if credential_type != "fed_id" or not isinstance(password, str) or len(password) > 4096:
            return None
        with self._lock:
            if name == SERVER_ACCOUNT:
                valid = hmac.compare_digest(password.encode("utf-8"), self._server_secret.encode("utf-8"))
            else:
                record = self._players.get(name)
                if record is None:
                    return None
                salt = base64.b64decode(record["salt"])
                expected = base64.b64decode(record["digest"])
                actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, record["iterations"])
                valid = hmac.compare_digest(actual, expected)
            return self.get(name) if valid else None

    def provision_player(self, name: str, password: str) -> Account:
        validate_account(name)
        if name == SERVER_ACCOUNT or not isinstance(password, str) or not 16 <= len(password) <= 4096:
            raise ValueError("Player passwords must contain 16-4096 characters; server name is reserved")
        with self._lock:
            if name in self._players:
                raise ValueError("Account is already provisioned")
            salt = secrets.token_bytes(32)
            digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS)
            record = {"role": "player", "algorithm": "pbkdf2_sha256", "iterations": PASSWORD_ITERATIONS,
                      "salt": base64.b64encode(salt).decode("ascii"), "digest": base64.b64encode(digest).decode("ascii")}
            updated = dict(self._players)
            updated[name] = record
            if self.path is not None:
                atomic_json_write(self.path, {"format": 1, "accounts": updated})
            self._players = updated
            return Account(name, "player")


def workspace_output(value: Path) -> Path:
    path = value.resolve()
    if not path.is_relative_to(WORKSPACE.resolve()):
        raise ValueError("Account outputs must remain inside the workspace")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_ACCOUNTS_FILE)
    commands = parser.add_subparsers(dest="command", required=True)
    provision = commands.add_parser("provision", help="Create one player; restart bootstrap to load it")
    provision.add_argument("account")
    provision.add_argument("--password-file", type=Path, help="Read an existing password; otherwise generate one")
    provision.add_argument("--client-config", type=Path, help="Write credentials here; default research/runtime/player-credentials/<account>.json")
    provision.add_argument("--device-id")
    provision.add_argument("--bootstrap-url", default="http://127.0.0.1:18080/")
    commands.add_parser("list", help="List names and roles without password material")
    options = parser.parse_args()
    try:
        registry_path = workspace_output(options.registry)
        # Provisioning never authenticates the legacy server and does not need its secret.
        registry = LocalAccountRegistry("unused-cli-server-secret", registry_path)
        if options.command == "list":
            for account in registry.list_accounts():
                print(f"{account.name}: {account.role}")
            return 0
        validate_account(options.account)
        config = workspace_output(options.client_config or WORKSPACE / "research/runtime/player-credentials" / (options.account + ".json"))
        if config.exists():
            raise ValueError("Client configuration already exists; refusing to overwrite it")
        bootstrap_url = validate_bootstrap_url(options.bootstrap_url)
        password = (options.password_file.read_text(encoding="utf-8").rstrip("\r\n")
                    if options.password_file else secrets.token_urlsafe(32))
        device_id = options.device_id or "local-player-" + options.account
        if not device_id or len(device_id) > 128:
            raise ValueError("Invalid device ID")
        if registry.get(options.account) is not None:
            raise ValueError("Account is already provisioned")
        # Save the generated client password before its hash; remove our new config if
        # committing the registry fails, so a failed command can be retried safely.
        atomic_json_write(config, {"credential": "fed_id:" + options.account, "password": password,
                                  "device_id": device_id, "bootstrap_url": bootstrap_url})
        try:
            registry.provision_player(options.account, password)
        except (ValueError, OSError):
            config.unlink()
            raise
    except (ValueError, OSError):
        print("Account provisioning failed: check the registry, account name and output paths.")
        return 1
    print(f"Provisioned player {options.account}; client configuration saved to {config}.")
    print("Restart the bootstrap to load the new account.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
