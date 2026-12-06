"""Find the original Steam game and prepare this checkout on first launch."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
VENV = TOOLS / "venv"
ILSPY = TOOLS / "setup-ilspy"
ILSPY_VERSION = "11.1.0.9782"
GAME_PATH = Path("steamapps/common/Modern Combat Versus")


def steam_locations():
    import winreg

    registry_keys = (
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Valve\Steam", "InstallPath"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Valve\Steam", "InstallPath"),
    )
    roots = [Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"]
    for hive, key, name in registry_keys:
        try:
            with winreg.OpenKey(hive, key) as handle:
                path, _ = winreg.QueryValueEx(handle, name)
                roots.insert(0, Path(path))
        except OSError:
            continue
    for root in dict.fromkeys(roots):
        yield root
        try:
            libraries = (root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            continue
        for path in re.findall(r'"path"\s*"((?:[^"\\]|\\.)+)"', libraries):
            yield Path(path.replace("\\\\", "\\"))


def find_game():
    def valid(folder):
        return (folder / "ModernCombatVersus.exe").is_file() and (folder / "GameVersion").is_file()

    for library in steam_locations():
        folder = library / GAME_PATH
        if valid(folder):
            return folder

    from tkinter import Tk, filedialog

    window = Tk()
    window.withdraw()
    try:
        selected = filedialog.askdirectory(
            parent=window,
            title="Selecciona la carpeta de Modern Combat Versus que muestra Steam",
            mustexist=True,
        )
    finally:
        window.destroy()
    if not selected:
        raise ValueError("No se selecciono la carpeta del juego.")
    folder = Path(selected)
    if not valid(folder):
        raise ValueError("La carpeta debe contener ModernCombatVersus.exe y GameVersion.")
    return folder


def run(*args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def prepare():
    if sys.version_info < (3, 10):
        raise ValueError("Instala Python 3.10 o posterior de 64 bits y vuelve a abrir LAUNCHER.cmd.")
    if not shutil.which("dotnet"):
        raise ValueError("Instala el SDK de .NET 10 y vuelve a abrir LAUNCHER.cmd.")
    sdks = subprocess.check_output(["dotnet", "--list-sdks"], text=True)
    if not any(line.startswith("10.") for line in sdks.splitlines()):
        raise ValueError("Instala el SDK de .NET 10 y vuelve a abrir LAUNCHER.cmd.")

    game = find_game()
    print(f"Instalacion Steam encontrada en {game}", flush=True)
    python = VENV / "Scripts/python.exe"
    if not python.is_file():
        run(sys.executable, "-m", "venv", VENV)
    run(python, "-m", "pip", "install", "-r", ROOT / "requirements.txt")

    cecil = next(ILSPY.glob(f".store/ilspycmd/{ILSPY_VERSION}/**/Mono.Cecil.dll"), None)
    if cecil is None:
        run("dotnet", "tool", "install", "ilspycmd", "--version", ILSPY_VERSION, "--tool-path", ILSPY)
        cecil = next(ILSPY.glob(f".store/ilspycmd/{ILSPY_VERSION}/**/Mono.Cecil.dll"), None)
    if cecil is None:
        raise ValueError("No se encontro Mono.Cecil.dll en la herramienta descargada.")

    os.environ["PATH"] = str(python.parent) + os.pathsep + os.environ["PATH"]
    run(python, "-B", ROOT / "scripts/prepare_steam.py", "--steam-game", game, "--cecil", cecil)


if __name__ == "__main__":
    try:
        prepare()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Error de preparacion: {error}")
