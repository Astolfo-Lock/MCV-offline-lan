"""Provision the shipped starter LOCK through the local profile REST service.

Use while the game host is stopped so its in-memory profile cannot later replace
this update. Existing nonempty mercenary inventories are left intact.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, ProxyHandler, build_opener

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from src.bootstrap import DEFAULT_SECRET_FILE, read_secret
from src.local_profiles import provision_starter_merc

CLIENT_ID = "2620:70425:1.17.30:steam:steam"
SELECTOR_PATH = "/profiles/me/myprofile/_mcvs.gameProfile"


def provision(origin: str, secret: str) -> bool:
    """Fetch, conditionally update and verify the authenticated account's profile."""
    address = urlsplit(origin)
    if (address.scheme != "http" or address.hostname != "127.0.0.1"
            or address.username is not None or address.password is not None
            or address.path not in {"", "/"} or address.query or address.fragment):
        raise ValueError("Expected a loopback bootstrap origin")
    origin = origin.rstrip("/")
    http = build_opener(ProxyHandler({}))
    form = {"username": "local-server", "credential_type": "fed_id", "password": secret,
            "device_id": "local-starter-provision", "client_id": CLIENT_ID,
            "scope": "storage_ro storage_admin"}
    request = Request(origin + "/authorize", data=urlencode(form).encode("utf-8"),
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    with http.open(request, timeout=10) as response:
        token = json.load(response)["access_token"]
    get_url = origin + SELECTOR_PATH + "?" + urlencode({"access_token": token})
    with http.open(get_url, timeout=10) as response:
        template = json.load(response)
        etag = response.headers.get("ETag")
    if not provision_starter_merc(template):
        return False
    if not etag:
        raise ValueError("Profile service did not supply a conditional-write ETag")
    fields = {"access_token": token, "object": json.dumps(template, ensure_ascii=False),
              "visibility": "restricted"}
    request = Request(origin + SELECTOR_PATH, data=urlencode(fields).encode("utf-8"),
                      headers={"Content-Type": "application/x-www-form-urlencoded",
                               "If-Match": etag})
    with http.open(request, timeout=10) as response:
        saved = json.load(response)
        if response.status != 200 or saved != template:
            raise ValueError("Profile service did not return the committed template")
    with http.open(get_url, timeout=10) as response:
        if json.load(response) != template:
            raise ValueError("Profile read-back did not match the saved starter template")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--secret-file", type=Path, default=DEFAULT_SECRET_FILE)
    options = parser.parse_args()
    if not 1 <= options.port <= 65535:
        parser.error("The port must be between 1 and 65535")
    try:
        changed = provision(f"http://127.0.0.1:{options.port}", read_secret(options.secret_file))
    except HTTPError as error:
        # Never print exception URLs: the GET query contains an access token.
        print(f"Starter provisioning failed: profile service returned HTTP {error.code}.", file=sys.stderr)
        return 1
    except (URLError, OSError, ValueError, KeyError, TypeError):
        print("Starter provisioning failed: check the local bootstrap and profile format.", file=sys.stderr)
        return 1
    print("Starter LOCK saved and verified." if changed else "Mercenary inventory already exists; no update made.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
