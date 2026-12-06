"""Select local or LAN origins without starting processes or changing profiles."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.local_networking import NetworkSettings, configure_network


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("local", "lan"), required=True)
    parser.add_argument("--host", help="Actual private IPv4 of this host; required for LAN")
    options = parser.parse_args()
    if options.mode == "lan" and options.host is None:
        parser.error("LAN mode requires --host with the hosting computer's private IPv4")
    try:
        settings = NetworkSettings(options.mode, options.host or "127.0.0.1")
        count = configure_network(settings)
    except (ValueError, OSError):
        print("Network configuration failed: check the mode, private IPv4 and both client account files.")
        return 1
    print(f"Configured {settings.mode} mode at {settings.bootstrap_url}; updated {count} client origins.")
    print("Restart the backend and native host to apply these settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
