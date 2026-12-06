"""Build the Steam LAN workspace from a locally installed copy."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.inspect_gcbf import decode

EXPECTED = {
    "Game.dll": "7459eea9478df895257c1470888bb2b96666d71c892eb9a50783f2a1a946bf9d",
    "Gameloft.Engine.dll": "e38e7eeab9a22e89b5b5c67b1a7c8452205d5a224b22d69ae84405fc19cb4785",
}
FILES = (
    "EngineBridge.dll", "Game.dll", "Gameloft.Aspects.dll",
    "Gameloft.Collections.dll", "Gameloft.Engine.dll", "Gameloft.Engine.Math.dll",
    "Gameloft.Logs.dll", "Gameloft.OnlinePlatform.dll", "Gameloft.Sequences.dll",
    "Gameloft.Templates.dll", "Gameloft.Util.dll", "GameManager.dll",
    "GameVersion", "ModernCombatVersus.exe", "NativeEngine.dll", "nativegame.dll",
    "Newtonsoft.Json.dll", "Shaders_high_end.pak", "Shaders_low_end.pak",
    "steam_api.dll", "steam_appid.txt", "WCPToolkit.dll",
)
DIRECTORIES = ("Assets", "Data", "Strings")
TABLES = ("DefaultProfile.tx", "Design/MCVS_Gameplay.xlsx", "Design/MCVS_Meta.xlsx")


def run_script(*args):
    script, *parameters = args
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(ROOT / "scripts" / script), *parameters],
        cwd=ROOT, check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steam-game", type=Path, required=True)
    parser.add_argument("--cecil", type=Path, required=True, help="Path to Mono.Cecil.dll")
    args = parser.parse_args()
    source = args.steam_game.resolve()
    cecil = args.cecil.resolve()
    occupied = ("client", "host", "network-client", "network-client-two", "assets",
                ".tools/ilspy", "research/resolved", "research/runtime", "research/backups")
    if any((ROOT / name).exists() for name in occupied):
        parser.error("Use an unused checkout. Existing game files and accounts are preserved.")
    if not cecil.is_file() or cecil.name.lower() != "mono.cecil.dll":
        parser.error("Specify an existing Mono.Cecil.dll.")
    if not all((source / name).is_file() for name in FILES):
        parser.error("The Steam installation is missing one or more required files.")
    if not all((source / name).is_dir() for name in DIRECTORIES):
        parser.error("Steam Assets, Data and Strings are required.")
    if (source / "GameVersion").read_text(encoding="utf-8-sig").strip() != "2620_70425_1.17.30_steam_steam":
        parser.error("Expected Steam version 1.17.30.")
    for name, expected in EXPECTED.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != expected:
            parser.error(f"Unexpected SHA-256 for {name}.")
    from PIL import Image
    from PyQt6 import QtWidgets
    del Image, QtWidgets

    client = ROOT / "client"
    client.mkdir()
    for name in FILES:
        shutil.copy2(source / name, client / name)
    for name in DIRECTORIES:
        result = subprocess.run(
            ["robocopy.exe", str(source / name), str(client / name),
             "/E", "/XJ", "/MT:16", "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
            cwd=ROOT,
        )
        if result.returncode >= 8:
            raise RuntimeError(f"Copying {name} failed (robocopy {result.returncode}).")

    for logical in TABLES:
        blob = (client / "Data" / f"{zlib.crc32(logical.encode())}.f").read_bytes()
        data = decode(blob) if blob.startswith(b"GCBF") else blob
        json.loads(data.decode("utf-8-sig"))
        destination = ROOT / "research/resolved" / logical
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)

    dependencies = ROOT / ".tools/ilspy"
    dependencies.mkdir(parents=True)
    shutil.copy2(cecil, dependencies / "Mono.Cecil.dll")
    for script in ("build_map_catalog.py", "build_store_catalog.py", "build_launcher_art.py"):
        subprocess.run([sys.executable, str(ROOT / "scripts" / script)], cwd=ROOT, check=True)
    run_script("Build-LocalProbe.ps1")
    run_script("Prepare-HostProbe.ps1")
    run_script("Prepare-NetworkProbe.ps1")
    run_script("Prepare-NetworkProbe.ps1", "-Target", "network-client-two")
    print("Steam workspace prepared. Start Steam, sign in and open LAUNCHER.cmd.")


if __name__ == "__main__":
    main()
