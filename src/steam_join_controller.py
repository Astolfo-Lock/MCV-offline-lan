"""Asynchronous Steam client controls for the main launcher."""
import codecs
import json
from pathlib import Path
import sys
from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment
from .lan_profiles import load_connection


class SteamJoinController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(window.root))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('PYTHONIOENCODING', 'utf-8')
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.error)
        self.ready = False
        self.client_running = False
        self.close_when_stopped = False
        self.last_error = None
        self.decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        self.buffer = ''

    @property
    def active(self):
        return self.process.state() != QProcess.ProcessState.NotRunning

    def send(self, action):
        self.process.write((json.dumps({'action': action}) + '\n').encode('utf-8'))

    def start(self, action):
        window = self.window
        if self.active:
            if action in {'Play', 'Menu'}:
                self.send('play')
            return
        host = window.address.text().strip()
        load_connection(window.root, window.profile, host)
        window.client_panel.save()
        python = Path(sys.executable)
        if python.name.lower() == 'pythonw.exe':
            python = python.with_name('python.exe')
        args = ['-u', '-m', 'src.steam_join_service', '--join-host', host]
        if action in {'Play', 'Menu'}:
            args.append('--start-game')
        self.ready = self.client_running = False
        self.last_error = None
        self.buffer = ''
        self.decoder.reset()
        window.log.clear()
        window.set_feedback('lan_checking')
        self.process.start(str(python), args)
        window.refresh_profile()

    def read_output(self):
        window = self.window
        self.buffer += self.decoder.decode(bytes(self.process.readAllStandardOutput()))
        while '\n' in self.buffer:
            line, self.buffer = self.buffer.split('\n', 1)
            try:
                event = json.loads(line)
                if not isinstance(event, dict) or 'event' not in event:
                    raise ValueError()
            except ValueError:
                if line.strip():
                    window.log.appendPlainText(line)
                continue
            if event['event'] == 'state':
                self.ready, self.client_running = event['server_running'], event['client_running']
                summary = event.get('remote_profile')
                if summary:
                    window.client_panel.monitor.accept(summary)
                if self.client_running and event['menu_ready']:
                    window.set_state('menu_ready', name=summary['name'])
                elif self.client_running and event.get('setup_required'):
                    window.set_state('setup_required')
                elif self.client_running:
                    window.set_state('loading')
                elif self.ready:
                    window.set_state('lan_connected', host=event['remote_host'])
                else:
                    window.set_state('lan_disconnected')
                if self.ready and window.feedback_text and window.feedback_text[0] == 'lan_checking':
                    window.set_feedback('lan_connected', host=event['remote_host'])
                window.refresh_profile()
            elif event.get('message_key'):
                self.last_error = (event['message_key'], event.get('message_values', {}))
                window.set_feedback(self.last_error[0], **self.last_error[1])
            elif event['event'] == 'checking_connection':
                window.set_feedback('lan_checking')
            elif event['event'] == 'game_closed':
                window.set_feedback('game_error' if event['exit_code'] else 'game_closed')

    def finished(self, code, status):
        self.read_output()
        self.ready = self.client_running = False
        if self.last_error:
            self.window.set_feedback(self.last_error[0], **self.last_error[1])
        else:
            self.window.set_feedback('lan_disconnected' if code == 0 else 'session_error')
        self.window.refresh_profile()
        if self.close_when_stopped:
            self.window.close()

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.window.set_feedback('server_start_error', error=self.process.errorString())
            self.window.refresh_profile()
