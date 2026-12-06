"""Own a Steam client connected to another host; never start a local server."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from queue import Queue, Empty
import shutil
import subprocess
import sys
import threading
import time
import uuid

from .lan_profiles import LanError, check_connection, load_connection, profile_connection_dir
from .launcher_profile_actions import SteamProfileStore, offline
from .local_accounts import atomic_json_write
from .local_networking import private_ipv4
from .profile_maintenance import MaintenanceLease
from .native_runtime import StableNativeSlot
from .save_editor_core import service_status

ROOT = Path(__file__).resolve().parents[1]
for stream in (sys.stdin, sys.stdout, sys.stderr):
    if hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf-8', errors='replace')


def emit(event, **values):
    try:
        print(json.dumps(dict(event=event, **values), ensure_ascii=False), flush=True)
    except (OSError, BrokenPipeError):
        pass


def require_steam():
    command = ("$s=Get-ItemProperty -LiteralPath 'HKCU:\\Software\\Valve\\Steam\\ActiveProcess' -ErrorAction SilentlyContinue; "
               "if ($s -and $s.pid -gt 0 -and $s.ActiveUser -gt 0) { 'true' } else { 'false' }")
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                            capture_output=True, text=True, timeout=15,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode or result.stdout.strip() != 'true':
        raise LanError('steam_login_required')


class SteamGameClient:
    def __init__(self, root, profile, connection, summary):
        root = Path(root)
        source = root / 'network-client'
        self.native_slot = StableNativeSlot(root, 'steam-join')
        self.native_slot.__enter__()
        try:
            self.directory = self.native_slot.directory
            client = self.directory / 'client'
            client.mkdir(parents=True, exist_ok=True)
            allowed = {'ModernCombatVersus.exe', 'ModernCombatVersus.exe.config', 'steam_appid.txt', 'GameVersion',
                       'dyanmicSpecs.t', 'OF_PP.bin', 'Shaders_high_end.pak', 'Shaders_low_end.pak'}
            for path in source.iterdir():
                if path.is_file() and (path.suffix.lower() == '.dll' or path.name in allowed):
                    shutil.copy2(path, client / path.name)
            for name in ('Data', 'Assets', 'Strings'):
                link, resources = str(client / name).replace("'", "''"), str(root / 'client' / name).replace("'", "''")
                if (client/name).exists():
                    if (client/name).resolve() != (root/'client'/name).resolve():
                        raise ValueError('Unexpected native resource link; preserved.')
                else:
                    subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                                    "New-Item -ItemType Junction -Path '" + link + "' -Target '" + resources + "' | Out-Null"], check=True,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            atomic_json_write(client / 'local-account.json', dict(connection['identity'], bootstrap_url=connection['bootstrap_url']))
            cache = profile_connection_dir(root, profile)
            environment = os.environ.copy()
            for field, directory in (('APPDATA', 'appdata'), ('LOCALAPPDATA', 'localappdata')):
                (cache / directory).mkdir(parents=True, exist_ok=True)
                environment[field] = str(cache / directory)
            environment.pop('MCV_STANDALONE_PLATFORM', None)
            origin = connection['bootstrap_url']
            command = [str(client / 'ModernCombatVersus.exe'), '-LocalRoomProbe', '-StandaloneJoin',
                       '-LocalInitiationMenu' if summary.get('needs_initiation') else '-LocalMenuProbe',
                       '-Level', 'Levels/Menus.level', '-ServerLocation', 'None', '-AnubisCommand', 'None',
                       '-Offline', '-IgnoreDlcUpdate', '-EnvironmentSwitcherUrl', origin, '-DefaultProtocol', 'HTTP']
            self.streams = ExitStack()
            try:
                output = self.streams.enter_context((self.directory / 'stdout.log').open('w', encoding='utf-8'))
                errors = self.streams.enter_context((self.directory / 'stderr.log').open('w', encoding='utf-8'))
                self.process = subprocess.Popen(command, cwd=client, env=environment, stdout=output, stderr=errors)
            except BaseException:
                self.streams.close()
                raise
            self.ready = False
            self.awaiting_setup = False
            self.error_reported = False
        except BaseException:
            self.native_slot.__exit__(None,None,None)
            raise

    def observe(self):
        path = self.directory / 'research/runtime/bridge.log'
        log = path.read_text(encoding='utf-8-sig', errors='replace') if path.exists() else ''
        setup = [line for line in log.splitlines() if 'STANDALONE FIRST-RUN waitingForInput=' in line]
        self.awaiting_setup = bool(setup and 'waitingForInput=True' in setup[-1])
        self.ready = self.ready or 'NETWORK TS menus ready;' in log
        if 'NETWORK ERROR ' in log and not self.error_reported:
            self.error_reported = True
            emit('error', message_key='session_error', message_values={})

    def finish(self):
        if self.process.poll() is None:
            raise RuntimeError('Close the game before disconnecting')
        try:
            self.streams.close()
            report = {'owned_pid': self.process.pid, 'exit_code': self.process.returncode, 'menu_ready_observed': self.ready}
            atomic_json_write(self.directory / 'launcher-session.json', report)
            return report
        finally:
            self.native_slot.__exit__(None,None,None)


def read_commands(queue):
    try:
        for line in sys.stdin:
            try:
                value = json.loads(line)
                if not isinstance(value, dict) or set(value) != {'action'}:
                    raise ValueError()
                queue.put(value['action'])
            except (ValueError, TypeError):
                queue.put('invalid')
    finally:
        queue.put('eof')


def run(root, host, start_game=False, status_reader=None, steam_checker=require_steam):
    root = Path(root).resolve()
    profile = SteamProfileStore(root).discover()
    queue = Queue()
    threading.Thread(target=read_commands, args=(queue,), daemon=True).start()
    game, detached = None, False
    session = uuid.uuid4().hex
    summary = None
    def state(ready=True):
        value = {'owner_pid': os.getpid(), 'session_id': session, 'server_running': ready, 'host_pid': None,
                 'client_running': game is not None and game.process.poll() is None,
                 'client_pid': game.process.pid if game else None,
                 'client_executable': str(game.directory / 'client/ModernCombatVersus.exe') if game else None,
                 'menu_ready': bool(game and game.ready), 'setup_required': bool(game and game.awaiting_setup),
                 'remote_mode': True, 'remote_host': host, 'remote_profile': summary}
        atomic_json_write(root / 'research/runtime/steam-join-state.json', value)
        emit('state', **value)
    with MaintenanceLease(root / 'research/runtime/profile-maintenance.lock'):
        # Remote clients need no free inbound ports. Only this project's live
        # games/backend can hold or overwrite its local profile.
        reader = status_reader or (lambda: service_status(root))
        own = reader()
        own = dict(own, untracked_ports=[])
        offline(root, lambda: own)
        steam_checker()
        connection = load_connection(root, profile, host)
        emit('checking_connection')
        summary = check_connection(connection)
        state()
        if start_game:
            queue.put('play')
        try:
            while True:
                if game:
                    before = (game.ready, game.awaiting_setup)
                    game.observe()
                    if before != (game.ready, game.awaiting_setup):
                        state()
                    if game.process.poll() is not None:
                        emit('game_closed', **game.finish())
                        game = None
                        summary = check_connection(connection)
                        state()
                if detached and game is None:
                    break
                try:
                    action = queue.get(timeout=.25)
                except Empty:
                    continue
                if action in {'play', 'menu'} and game is None:
                    steam_checker()
                    summary = check_connection(connection)
                    game = SteamGameClient(root, profile, connection, summary)
                    state()
                elif action in {'stop', 'exit'}:
                    if game is not None and game.process.poll() is None:
                        emit('stop_refused', message_key='close_game', message_values={})
                    else:
                        break
                elif action == 'eof':
                    detached = True
                elif action == 'status':
                    state()
        finally:
            if game:
                if game.process.poll() is None:
                    game.process.wait()
                game.finish()
            state(False)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--join-host', type=private_ipv4, required=True)
    parser.add_argument('--start-game', action='store_true')
    args = parser.parse_args()
    try:
        return run(ROOT, args.join_host, args.start_game)
    except LanError as error:
        emit('error', message_key=error.code, message_values=error.values)
    except Exception as error:
        emit('error', message_key='operation_error', message_values={'error': str(error)})
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
