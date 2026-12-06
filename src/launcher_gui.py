"""Single PyQt6 entry point for the existing local server scripts."""
import json
import hashlib
import os
from pathlib import Path
import sys

from PyQt6.QtCore import QLockFile, QProcess, QTimer
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QComboBox, QFormLayout, QHBoxLayout,
                             QLabel, QLineEdit, QMainWindow, QMessageBox,
                             QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .local_networking import read_network_settings, private_ipv4
from .launcher_profile_actions import SteamProfileStore
from .launcher_profile_ui import ProfileTools
from .window_fit import install_screen_fit, responsive_row
from .lan_ui import HostEnrollment, JoinPanel, worker_busy
from .steam_join_controller import SteamJoinController

ROOT = Path(__file__).resolve().parents[1]


def action_arguments(root, action, mode, address):
    if action not in {'Server', 'Play', 'Menu', 'Stop'}:
        raise ValueError('Acción no válida.')
    args = ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
            '-File', str(Path(root) / 'scripts/Invoke-Launcher.ps1'), '-Action', action]
    if action != 'Stop':
        if mode not in {'local', 'lan'}:
            raise ValueError('Modo de red no válido.')
        address = '127.0.0.1' if mode == 'local' else private_ipv4(address.strip())
        args += ['-Mode', mode, '-HostAddress', address]
    return args


class LauncherWindow(ProfileTools, QMainWindow):
    def __init__(self, root=ROOT):
        super().__init__()
        font_path = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/segoeui.ttf'
        if font_path.is_file() and 'Segoe UI' not in QFontDatabase.families():
            QFontDatabase.addApplicationFont(str(font_path))
        QApplication.instance().setFont(QFont('Segoe UI', 10))
        self.root = Path(root).resolve()
        self.setup_language()
        self.profile = None
        self.last_status = {}
        self.action_pending = False
        self.editor = None
        self.rotation_window = None
        self.bind_text(self, 'title_steam', 'setWindowTitle')
        self.resize(850, 850)
        content = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel('Modern Combat Versus')
        title.setObjectName('title')
        layout.addWidget(title)
        self.add_language_selector(layout)
        note = self.bind_text(QLabel(), 'note_steam')
        note.setWordWrap(True)
        layout.addWidget(note)
        network = QFormLayout()
        self.mode = QComboBox()
        self.mode.addItem(self.t('local_mode'), 'local')
        self.mode.addItem(self.t('lan_mode'), 'lan')
        self.mode.addItem(self.t('lan_join_mode'), 'join')
        self.address = QLineEdit()
        self.bind_text(self.address, 'ip_hint', 'setPlaceholderText')
        network.addRow(self.bind_text(QLabel(), 'server_for'), self.mode)
        self.address_label = self.bind_text(QLabel(), 'lan_ip')
        network.addRow(self.address_label, self.address)
        layout.addLayout(network)
        self.host_enrollment = HostEnrollment(self, layout)
        self.config_error = ''
        try:
            settings = read_network_settings(self.root / 'research/runtime/network-settings.json')
            self.mode.setCurrentIndex(1 if settings.mode == 'lan' else 0)
            if settings.mode == 'lan':
                self.address.setText(settings.advertise_host)
        except ValueError:
            self.config_error = 'config_error'
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.mode_changed()
        self.client_panel = JoinPanel(self, steam=True)
        layout.addWidget(self.client_panel)
        self.profile_name = QLabel()
        self.profile_name.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_name.setStyleSheet('font-size:18px; font-weight:600; color:#57d7cd;')
        layout.addWidget(self.profile_name)
        self.profile_path = QLabel()
        self.profile_path.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_path.setWordWrap(True)
        layout.addWidget(self.profile_path)
        self.add_profile_actions(layout, SteamProfileStore(self.root), steam=True)
        self.state = QLabel()
        self.set_state('server_query')
        self.state.setWordWrap(True)
        layout.addWidget(self.state)
        self.buttons = {}
        self.action_details = {}
        for key in ('Server', 'Play', 'Stop', 'Menu'):
            row = QHBoxLayout()
            responsive_row(self, row)
            button = self.bind_text(QPushButton(), key)
            button.setMinimumWidth(220)
            button.clicked.connect(lambda checked=False, action=key: self.run_action(action))
            self.buttons[key] = button
            row.addWidget(button)
            text = self.bind_text(QLabel(), 'desc_' + key)
            text.setWordWrap(True)
            self.action_details[key] = text
            row.addWidget(text, 1)
            layout.addLayout(row)
        self.editor_button = self.bind_text(QPushButton(), 'editor')
        self.editor_button.clicked.connect(self.open_editor)
        extras = QHBoxLayout()
        responsive_row(self, extras)
        extras.addWidget(self.editor_button)
        self.rotation_button = self.bind_text(QPushButton(), 'rotation')
        self.rotation_button.clicked.connect(self.open_rotation)
        extras.addWidget(self.rotation_button)
        layout.addLayout(extras)
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.set_feedback(self.config_error or 'ready')
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        self.bind_text(self.log, 'log', 'setPlaceholderText')
        layout.addWidget(self.log, 1)
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.remote = SteamJoinController(self)
        self.status_process = QProcess(self)
        self.status_process.setWorkingDirectory(str(self.root))
        self.status_process.finished.connect(self.status_finished)
        self.status_process.errorOccurred.connect(lambda _: self.set_state('status_error'))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_status)
        self.timer.start(5000)
        self.setStyleSheet('''QWidget {background:#122126; color:#e3eeee; font:13px "Segoe UI";}
            QLabel#title {font-size:26px; font-weight:600; color:#57d7cd;}
            QPushButton {background:#27515a; padding:12px; border:1px solid #41646b; border-radius:5px;}
            QPushButton:hover {background:#356c75;} QPushButton:disabled {color:#74898e;}
            QLineEdit, QComboBox, QPlainTextEdit {background:#1d353c; padding:8px; border:1px solid #41646b; border-radius:5px;}''')
        self.refresh_profile()
        self.refresh_status()
        self.mode_changed()
        install_screen_fit(self)
        from .launcher_shell import install_mcv_shell
        install_mcv_shell(self, steam=True)

    def retranslate_extra(self):
        self.mode.setItemText(0, self.t('local_mode'))
        self.mode.setItemText(1, self.t('lan_mode'))
        self.mode.setItemText(2, self.t('lan_join_mode'))
        self.client_panel.retranslate()
        self.apply_network_labels()
        self.render_status()

    def refresh_profile(self):
        try:
            self.profile = self.profile_store.discover()
            self.profile_name.setText(self.t('profile', name=self.profile.name, level=self.profile.level, agents=self.profile.unlocked_agents))
            self.profile_path.setText(self.t('save_path', path=str(self.profile.save_path)))
        except FileNotFoundError:
            self.profile = None
            self.profile_name.setText(self.t('profile_missing'))
            self.profile_path.clear()
        except (ValueError, OSError):
            self.profile = None
            self.profile_name.setText(self.t('profile_invalid'))
            self.profile_path.clear()
        busy = (self.process.state() != QProcess.ProcessState.NotRunning or
                any(self.last_status.get(k) for k in ('clients', 'host_running', 'bootstrap_running', 'untracked_ports')))
        self.update_profile_actions(self.profile, busy)
        if worker_busy(self):
            self.update_profile_actions(self.profile, True)
        self.host_enrollment.refresh(not busy and not worker_busy(self))
        remote = self.remote.active
        pending = self.action_pending or self.process.state() != QProcess.ProcessState.NotRunning
        self.client_panel.refresh(pending or remote or worker_busy(self))
        self.host_enrollment.refresh(self.mode.currentData() == 'lan' and not busy and not remote and not worker_busy(self))
        self.update_profile_actions(self.profile, busy or pending or remote or worker_busy(self))
        if pending:
            for button in self.buttons.values():
                button.setEnabled(False)
        elif remote:
            self.buttons['Server'].setEnabled(False)
            for key in ('Play', 'Menu'):
                self.buttons[key].setEnabled(self.remote.ready and not self.remote.client_running)
            self.buttons['Stop'].setEnabled(self.remote.ready and not self.remote.client_running)
        else:
            for button in self.buttons.values():
                button.setEnabled(True)
        self.rotation_button.setEnabled(not remote and self.mode.currentData() != 'join' and not pending)
        self.editor_button.setEnabled(not remote and not pending and self.mode.currentData() != 'join' and not worker_busy(self))
        self.editor_button.setToolTip(self.t('lan_manage_local') if self.client_panel.joining else '')
        self.client_panel.monitor.synchronize()
        self.render_profile_summary(self.client_panel)
        self.apply_network_labels()

    def mode_changed(self):
        self.address.setEnabled(self.mode.currentData() in {'lan', 'join'})
        self.address_label.setText(self.t('lan_remote_ip' if self.mode.currentData() == 'join' else 'lan_ip'))
        if hasattr(self, 'remote'):
            self.client_panel.retranslate()
            self.apply_network_labels()
            self.refresh_profile()

    def network_mode_changed(self):
        self.mode_changed()

    def apply_network_labels(self):
        joining = self.mode.currentData() == 'join'
        keys = {'Server': 'lan_connect', 'Play': 'lan_join_play', 'Menu': 'Menu', 'Stop': 'lan_disconnect'}
        for key, button in self.buttons.items():
            label = keys[key] if joining else key
            if key == 'Stop' and joining and not self.remote.active and any(self.last_status.get(k) for k in ('host_running', 'bootstrap_running')):
                label = 'Stop'
            button.setText(self.t(label))
            description = ('lan_desc_connect' if key == 'Server' else 'lan_desc_play' if key in {'Play', 'Menu'} else 'lan_desc_stop') if joining else 'desc_' + key
            if key == 'Stop' and label == 'Stop':
                description = 'desc_Stop'
            self.action_details[key].setText(self.t(description))

    def set_busy(self, busy):
        self.action_pending = busy
        self.host_enrollment.refresh(not busy and not worker_busy(self))
        for button in [*self.buttons.values(), self.editor_button, self.rotation_button]:
            button.setEnabled(not busy)
        self.mode.setEnabled(not busy)
        self.address.setEnabled(not busy and self.mode.currentData() == 'lan')
        self.update_profile_actions(self.profile, busy or any(self.last_status.get(k) for k in ('clients', 'host_running', 'bootstrap_running', 'untracked_ports')))

    def run_action(self, action):
        if worker_busy(self):
            self.set_feedback('lan_checking')
            return
        if self.action_pending or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        if self.remote.active:
            self.remote.send('stop' if action == 'Stop' else 'play')
            return
        if self.mode.currentData() == 'join' and action != 'Stop':
            if self.profile is None:
                self.set_feedback('profile_missing')
                return
            if not self.prepare_profile_action():
                return
            try:
                from .firewall_access import request_access
                if not request_access(self,lambda:self.run_action(action)):
                    return
                self.remote.start(action)
            except (ValueError, OSError, RuntimeError) as error:
                self.show_error(error)
            return
        if action != 'Stop' and self.editor_is_busy():
            return
        if action != 'Stop' and self.editor is not None:
            self.editor.close()
            self.editor = None
        try:
            args = action_arguments(self.root, action, self.mode.currentData(), self.address.text())
        except ValueError as error:
            self.set_feedback('ip_error', error=str(error))
            return
        if self.status_process.state() != QProcess.ProcessState.NotRunning:
            self.status_process.kill()
        self.set_busy(True)
        self.set_feedback('action_wait', action=self.buttons[action].text())
        self.log.clear()
        self.action_log = self.root / 'research/runtime/launcher-last-action.log'
        try:
            self.action_log.parent.mkdir(parents=True, exist_ok=True)
            self.action_log.write_text('', encoding='utf-8')
        except OSError as error:
            self.set_busy(False)
            self.show_error(error)
            return
        if action != 'Stop':
            try:
                self.client_panel.save()
            except (ValueError, OSError) as error:
                self.set_busy(False)
                self.show_error(error)
                return
        if action != 'Stop':
            from .firewall_access import request_access
            if not request_access(self,lambda:self.run_action(action)):
                self.set_busy(False)
                return
        self.process.start('powershell.exe', args)

    def read_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode('utf-8', errors='replace')
        if text:
            self.log.insertPlainText(text)
            try:
                with self.action_log.open('a', encoding='utf-8') as stream:
                    stream.write(text)
            except OSError as error:
                self.log.insertPlainText(f'\n{error}\n')
            self.log.ensureCursorVisible()

    def finished(self, code, status):
        self.read_output()
        self.set_busy(False)
        if code == 0 and status == QProcess.ExitStatus.NormalExit:
            self.set_feedback('completed')
        else:
            lines = self.log.toPlainText().splitlines()
            detail = next((line.removeprefix('MCV_ERROR: ') for line in reversed(lines)
                           if line.startswith('MCV_ERROR: ')), f'PowerShell exit code: {code}')
            if not lines:
                self.log.insertPlainText(detail)
            self.set_feedback('operation_error', error=detail)
        self.refresh_status()

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.set_busy(False)
            self.set_feedback('powershell_error', error=self.process.errorString())

    def refresh_status(self):
        self.refresh_profile()
        if self.remote.active:
            return
        if any(process.state() != QProcess.ProcessState.NotRunning for process in (self.process, self.status_process)):
            return
        self.status_process.start('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                                  '-File', str(self.root / 'scripts/Profile-EditorServices.ps1')])

    def status_finished(self, code, exit_status):
        raw = bytes(self.status_process.readAllStandardOutput())
        self.status_process.readAllStandardError()
        if self.remote.active:
            return
        try:
            if code or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError()
            state = json.loads(raw.decode('utf-8-sig'))
            self.last_status = state
            if state['untracked_ports']:
                label = 'ports_busy'
            elif state['host_running'] and state['bootstrap_running']:
                label = 'server_on'
            elif state['host_running'] or state['bootstrap_running']:
                label = 'server_partial'
            else:
                label = 'server_off'
            settings = read_network_settings(self.root / 'research/runtime/network-settings.json')
            self.status_label = label
            self.status_values = (settings.mode, settings.advertise_host, len(state['clients']))
            self.render_status()
            self.refresh_profile()
        except (ValueError, KeyError, TypeError, OSError):
            self.set_state('status_error')

    def render_status(self):
        if self.mode.currentData() == 'join' and not self.remote.active and not any(self.last_status.get(k) for k in ('host_running', 'bootstrap_running')):
            self.set_state('lan_disconnected')
            return
        if hasattr(self, 'status_values'):
            mode, address, count = self.status_values
            self.set_state('status', label=self.t(self.status_label), mode=self.t('this_pc') if mode == 'local' else 'LAN', address=address, count=count)

    def open_editor(self):
        if not self.allow_local_profile_action():
            return
        from .save_editor_gui import EditorWindow
        if self.editor is None:
            try:
                self.editor = EditorWindow(self.root)
            except Exception as error:
                self.show_error(error)
                return
        elif (not self.editor.profile_loaded
              or (not self.editor.isVisible() and not self.editor.has_pending_changes())):
            self.editor.reload()
        self.editor.show()
        install_screen_fit(self.editor, scroll=True).schedule()
        self.editor.raise_()
        self.editor.activateWindow()

    def open_rotation(self):
        from .map_rotation_gui import MapRotationWindow
        if self.rotation_window is None or not self.rotation_window.isVisible():
            try:
                self.rotation_window = MapRotationWindow(self.root, self)
            except (ValueError, OSError, KeyError) as error:
                self.show_error(error)
                return
        self.rotation_window.show()
        install_screen_fit(self.rotation_window, scroll=True).schedule()
        self.rotation_window.raise_()
        self.rotation_window.activateWindow()

    def closeEvent(self, event):
        if self.remote.client_running:
            event.ignore()
            self.set_feedback('close_game')
            return
        if self.remote.active:
            self.remote.close_when_stopped = True
            self.remote.send('exit')
            event.ignore()
            return
        if worker_busy(self):
            event.ignore()
            self.set_feedback('lan_checking')
            return
        if self.process.state() != QProcess.ProcessState.NotRunning:
            event.ignore()
            self.set_feedback('close_wait')
            return
        if self.editor is not None and not self.editor.close():
            event.ignore()
            return
        if not self.client_panel.monitor.close():
            event.ignore()
            self.set_feedback('close_wait')
            return
        self.timer.stop()
        if self.status_process.state() != QProcess.ProcessState.NotRunning:
            self.status_process.kill()
            self.status_process.waitForFinished(1000)
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont('Segoe UI', 10))
    runtime = ROOT / 'research/runtime'
    runtime.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(runtime / 'launcher.lock'))
    server_name = 'mcv-launcher-' + hashlib.sha256(str(ROOT).lower().encode('utf-8')).hexdigest()[:24]
    if not lock.tryLock(0):
        # A second double-click brings the first window back, including when minimized.
        socket = QLocalSocket()
        socket.connectToServer(server_name)
        if socket.waitForConnected(500):
            socket.disconnectFromServer()
            return 0
        QMessageBox.information(None, 'MCV', 'El launcher ya está abierto. Busca su ventana en la barra de tareas.')
        return 0
    if (ROOT / 'portable.json').is_file() or (ROOT / 'research/current-hdd-candidate.json').is_file():
        from .standalone_launcher_gui import StandaloneLauncherWindow
        window = StandaloneLauncherWindow(ROOT)
    else:
        window = LauncherWindow()
    QLocalServer.removeServer(server_name)
    server = QLocalServer(app)
    def activate():
        connection = server.nextPendingConnection()
        if connection is not None:
            connection.deleteLater()
        window.showNormal()
        window.raise_()
        window.activateWindow()
    server.newConnection.connect(activate)
    if not server.listen(server_name):
        raise RuntimeError('No se pudo preparar la activación del launcher: ' + server.errorString())
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
