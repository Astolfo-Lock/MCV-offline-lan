"""Persistent profiles for the explicitly provisioned local prototype account.

Shapes follow StorageApi/ProfileSection in the shipped managed assemblies.
This module neither authenticates callers nor creates unknown accounts.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import hashlib
import os
from pathlib import Path
import tempfile
import threading
from typing import Iterable

if __package__:
    from .local_accounts import validate_account
else:
    from local_accounts import validate_account

LOCAL_ACCOUNT = "local-server"
PROFILE_VERSION = 57
GAME_VERSION = "1.17.30"
STANDARD_FIELDS = (
    "credential", "created", "modified", "datacenter", "last_session",
    "total_spent", "total_transactions", "last_purchase", "devices", "level",
    "xp", "total_playtime", "country", "language", "birthdate", "gender",
    "location", "clan", "pending_clan", "carrier", "available_transports",
    "current_client_id", "current_device", "current_device_id", "banned_from",
)
SECTION_SELECTORS = (
    "_mcvs.gameProfile", "_mcvs.matchers", "_mcvs.snapshot",
    "_mcvs.currentMatch", "inventory", "_inventory",
)
READ_ONLY_FIELDS = frozenset({"credential", "created", "modified", "datacenter",
                              "last_session", "total_spent", "total_transactions",
                              "last_purchase", "banned_from"})


class UnknownProfileAccount(KeyError):
    pass


class UnknownProfileSelector(ValueError):
    pass


class ProfileConflict(ValueError):
    pass


class InvalidProfileUpdate(ValueError):
    pass


def provision_starter_merc(template):
    """Reproduce the shipped StartingInventory's LOCK unlock for an empty profile.

    Returns whether it changed the caller's template. Existing agents, squads,
    tutorial state and personal data are preserved.
    """
    try:
        player = template["$default"]["/Profile"]
        mercs = player["Mercs"]
    except (KeyError, TypeError) as error:
        raise InvalidProfileUpdate("Expected a game profile template with Mercs") from error
    if not isinstance(mercs, list):
        raise InvalidProfileUpdate("Expected a Mercs list")
    if mercs:
        return False
    player["Mercs"] = [{"Id": "1", "Level": 1, "Locked": False}]
    return True


class LocalProfileRepository:
    """Own one profile with atomic disk saves and isolated copies for every read."""

    def __init__(self, template_path: Path | str | None = None, *,
                 client_id: str = "local", created_at: datetime | None = None,
                 storage_path: Path | str | None = None, account: str = LOCAL_ACCOUNT):
        self.account = validate_account(account)
        self._lock = threading.RLock()
        self.storage_path = Path(storage_path) if storage_path is not None else None
        if template_path is None:
            workspace = Path(__file__).resolve().parents[1]
            candidates = (workspace / "client/Data/3483670556.f",
                          workspace / "research/resolved/DefaultProfile.tx")
            template_path = next((path for path in candidates if path.is_file()), candidates[-1])
        template = json.loads(Path(template_path).read_text(encoding="utf-8-sig"))
        try:
            player = template["$default"]["/Profile"]
            if player["@type"] != "PlayerProfileComponent":
                raise ValueError("Unexpected profile component")
        except (KeyError, TypeError) as error:
            raise ValueError("Expected the recovered DefaultProfile.tx template") from error
        player["Version"] = PROFILE_VERSION
        player["GameVersion"] = GAME_VERSION
        # A name for this provisioned account avoids the online alias/social setup.
        player["PlayerName"] = self.account
        provision_starter_merc(template)
        moment = created_at or datetime.now(timezone.utc)
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("Profile timestamps require a timezone")
        timestamp = moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        self._profile = {
            "credential": "fed_id:" + self.account,
            "created": timestamp,
            "modified": timestamp,
            "datacenter": "local",
            "last_session": timestamp,
            "total_spent": 0,
            "total_transactions": 0,
            "last_purchase": None,
            "devices": [],
            "level": 1,
            "xp": 0,
            "total_playtime": 0,
            "country": "CL",
            "language": "en",
            "birthdate": None,
            "gender": "",
            "location": None,
            "clan": None,
            "pending_clan": None,
            "carrier": "",
            "available_transports": [],
            "current_client_id": client_id,
            "current_device": {"id": "local"},
            "current_device_id": "local",
            "banned_from": {},
            "_mcvs": {
                "gameProfile": template,
                "matchers": {},
                "snapshot": {},
                # CurrentMatchAccessor reads absent properties with null/0 defaults.
                "currentMatch": {},
            },
            "inventory": {},
            "_inventory": {},
        }
        if self.storage_path and self.storage_path.exists():
            saved = json.loads(self.storage_path.read_text(encoding="utf-8"))
            if (not isinstance(saved, dict) or saved.get("format") != 1
                    or saved.get("account") != self.account):
                raise ValueError("Unrecognized local profile storage")
            profile = saved.get("profile")
            if (not isinstance(profile, dict) or set(profile) != set(self._profile)
                    or profile.get("credential") != "fed_id:" + self.account
                    or not isinstance(profile.get("_mcvs"), dict)
                    or set(profile["_mcvs"]) != set(self._profile["_mcvs"])
                    or any(not isinstance(profile["_mcvs"][name], dict)
                           for name in self._profile["_mcvs"])
                    or any(not isinstance(profile[name], dict) for name in ("inventory", "_inventory"))):
                raise ValueError("Invalid saved local profile; refusing to overwrite it")
            self._profile = profile
        elif self.storage_path:
            self._persist(self._profile)

    def _persist(self, profile):
        if self.storage_path is None:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        document = {"format": 1, "account": self.account, "profile": profile}
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.storage_path.parent,
                                             prefix=self.storage_path.name + ".", suffix=".tmp",
                                             delete=False) as stream:
                temporary_path = Path(stream.name)
                json.dump(document, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, self.storage_path)
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()

    @staticmethod
    def _etag(value):
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")
        return '"' + hashlib.sha256(encoded).hexdigest() + '"'

    def _select(self, selector: str):
        if selector not in STANDARD_FIELDS + SECTION_SELECTORS + ("_mcvs",):
            raise UnknownProfileSelector(selector)
        value = self._profile
        for part in selector.split("."):
            value = value[part]
        return value

    def get_profile(self, account: str, selector: str | None = None,
                    include_fields: str | Iterable[str] | None = None):
        """Return raw selector content or an include_fields-filtered root object.

        HTTP/token code must resolve 'me' to the authenticated account first.
        A bulk response nests dotted fields, as ProfileSection.LoadSections
        selects them with JObject.SelectToken; it never wraps them in 'data'.
        """
        with self._lock:
            return self._get_profile(account, selector, include_fields)

    def _get_profile(self, account, selector=None, include_fields=None):
        if account != self.account:
            raise UnknownProfileAccount(account)
        fields = (include_fields.split(",") if isinstance(include_fields, str)
                  else list(include_fields or ()))
        if selector:
            selected = self._select(selector)
            if fields:
                # No recovered handshake request combines a selector and fields.
                # Reject unsupported semantics rather than returning fabricated data.
                raise UnknownProfileSelector("include_fields with selector")
            return deepcopy(selected)
        if not fields:
            return deepcopy(self._profile)
        result = {}
        for field in fields:
            value = self._select(field)
            target = result
            parts = field.split(".")
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            target[parts[-1]] = deepcopy(value)
        return result

    def read_profile(self, account, selector=None, include_fields=None):
        """Read data and its corresponding strong ETag in a single transaction."""
        with self._lock:
            value = self._get_profile(account, selector, include_fields)
            return value, self._etag(value)

    @staticmethod
    def _merge(current, update):
        """Local merge contract: recurse objects; replace arrays, scalars and null."""
        result = deepcopy(current)
        for key, value in update.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                result[key] = LocalProfileRepository._merge(result[key], value)
            else:
                result[key] = deepcopy(value)
        return result

    def save_profile(self, account, value, selector=None, *, operation="set", if_match=None):
        """Apply recovered set/merge requests, then commit before reporting success.

        The recovered game saves sections with set and saves root statistics with
        merge. Root replacement and unobserved operations are deliberately rejected.
        """
        with self._lock:
            current = self._get_profile(account, selector)
            if not isinstance(value, dict) or operation not in {"set", "merge"}:
                raise InvalidProfileUpdate("Unsupported profile operation or object")
            if not selector and operation != "merge":
                raise InvalidProfileUpdate("Only root merges are supported")
            if selector in STANDARD_FIELDS:
                raise InvalidProfileUpdate("Use a root merge for standard fields")
            if selector in {None, "_mcvs"}:
                allowed = (set(STANDARD_FIELDS) - READ_ONLY_FIELDS) | {"_mcvs", "inventory", "_inventory"}
                if selector == "_mcvs":
                    allowed = {field.split(".")[1] for field in SECTION_SELECTORS if field.startswith("_mcvs.")}
                if not value.keys() <= allowed:
                    raise InvalidProfileUpdate("Unknown or read-only profile field")
                mcvs = value if selector == "_mcvs" else value.get("_mcvs", {})
                if (not isinstance(mcvs, dict)
                        or not mcvs.keys() <= {field.split(".")[1] for field in SECTION_SELECTORS if field.startswith("_mcvs.")}
                        or any(not isinstance(section, dict) for section in mcvs.values())):
                    raise InvalidProfileUpdate("Invalid local game sections")
                for field in ("inventory", "_inventory"):
                    if field in value and not isinstance(value[field], dict):
                        raise InvalidProfileUpdate("Invalid inventory section")
            if if_match is not None and if_match != "*" and self._etag(current) not in [tag.strip() for tag in if_match.split(",")]:
                raise ProfileConflict("Profile changed since it was read")
            replacement = self._merge(current, value) if operation == "merge" else deepcopy(value)
            if selector == "_mcvs" and set(replacement) != set(self._profile["_mcvs"]):
                raise InvalidProfileUpdate("Cannot remove required game sections")
            # Validate JSON before any state mutation, including NaN/Infinity.
            json.dumps(replacement, allow_nan=False)
            updated = deepcopy(self._profile)
            target = updated
            if selector:
                parts = selector.split(".")
                for part in parts[:-1]:
                    target = target[part]
                target[parts[-1]] = replacement
            else:
                updated = replacement
            updated["modified"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self._persist(updated)
            self._profile = updated
            saved = self._get_profile(account, selector)
            return saved, self._etag(saved)


class MultiProfileRepository:
    """Isolated per-account repositories for explicitly provisioned identities."""

    def __init__(self, accounts, *, legacy_profile_file=None, profile_directory=None,
                 client_id="local", template_path=None):
        self.accounts = accounts
        self.legacy_profile_file = Path(legacy_profile_file) if legacy_profile_file is not None else None
        self.profile_directory = (Path(profile_directory) if profile_directory is not None else
                                  self.legacy_profile_file.parent / "profiles" if self.legacy_profile_file else None)
        self.client_id = client_id
        self.template_path = template_path
        self._repositories = {}
        self._lock = threading.RLock()

    def _repository(self, account):
        with self._lock:
            if self.accounts.get(account) is None:
                raise UnknownProfileAccount(account)
            if account not in self._repositories:
                validate_account(account)
                path = (self.legacy_profile_file if account == LOCAL_ACCOUNT else
                        self.profile_directory / (account + ".json") if self.profile_directory is not None else None)
                self._repositories[account] = LocalProfileRepository(
                    self.template_path, account=account, client_id=self.client_id, storage_path=path)
            return self._repositories[account]

    def get_profile(self, account, selector=None, include_fields=None):
        return self._repository(account).get_profile(account, selector, include_fields)

    def read_profile(self, account, selector=None, include_fields=None):
        return self._repository(account).read_profile(account, selector, include_fields)

    def save_profile(self, account, value, selector=None, **kwargs):
        return self._repository(account).save_profile(account, value, selector, **kwargs)
