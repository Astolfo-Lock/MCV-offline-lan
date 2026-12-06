"""PyQt6 controls for explicit enrollment and joining an existing LAN host."""
import json
from pathlib import Path
from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout
from .local_accounts import atomic_json_write
from .lan_profiles import (LanError, check_connection, export_player, import_connection,
                           load_connection, origin_for, register_player)
from .window_fit import responsive_row
from .lan_profile_update import preview_player_update, update_registered_player
from .remote_profile_monitor import RemoteProfileMonitor


class LanWork(QThread):
    result = pyqtSignal(object, object)
    def __init__(self, callback, parent):
        super().__init__(parent)
        self.callback = callback

    def run(self):
        try:
            self.result.emit(None, self.callback())
        except Exception as error:
            self.result.emit(error, None)


def worker_busy(window):
    return getattr(window, 'lan_worker', None) is not None and window.lan_worker.isRunning()


def run_lan_work(window, callback, done):
    if worker_busy(window):
        return
    window.set_feedback('lan_checking')
    work = LanWork(callback, window)
    window.lan_worker = work
    def finish(error, value):
        if error is not None:
            window.show_error(error)
        else:
            done(value)
        window.refresh_profile()
    work.result.connect(finish)
    work.started.connect(window.refresh_profile)
    work.finished.connect(window.refresh_profile)
    window.refresh_profile()
    work.start()


class HostEnrollment:
    def __init__(self, window, layout):
        self.window = window
        self.button = window.bind_text(QPushButton(), 'lan_register')
        self.button.clicked.connect(self.register)
        layout.addWidget(self.button)
        self.update_button = window.bind_text(QPushButton(), 'lan_update')
        self.update_button.clicked.connect(self.update)
        layout.addWidget(self.update_button)

    def refresh(self, enabled):
        self.button.setEnabled(enabled)
        self.update_button.setEnabled(enabled)

    def update(self):
        window = self.window
        if worker_busy(window) or not window.prepare_profile_action():
            return
        steam = getattr(window, 'steam_profile', True)
        mode = window.mode if steam else window.lan.mode
        if mode.currentData() not in {'lan', 'host'}:
            window.set_feedback('lan_select_host_mode')
            return
        source, _ = QFileDialog.getOpenFileName(window, window.t('lan_request_file'), '', 'MCV (*.mcvplayer)')
        if not source:
            return
        host_profile = None if steam else window.profile
        if not steam and host_profile is None:
            return
        def previewed(summary):
            dialog = QMessageBox(window)
            dialog.setWindowTitle(window.t('lan_update'))
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setIcon(QMessageBox.Icon.Warning)
            dialog.setText(window.t('lan_update_prompt', account=summary['account']))
            def describe(value):
                labels = {key: window.t('currency_' + key) for key in ('Credits','HardCurrency','VersusCoins','UpgradeTokens','SeasonTickets')}
                return window.t('lan_update_summary', name=value['name'], xp=value['xp'], agents=value['agents'], skins=value['skins']) + '\n' + ', '.join(
                    labels.get(key, str(key)) + ': ' + str(value['currencies'][key]) for key in sorted(value['currencies']))
            dialog.setInformativeText(window.t('lan_update_comparison', before=describe(summary['before']), after=describe(summary['after'])))
            apply = dialog.addButton(window.t('lan_update'), QMessageBox.ButtonRole.DestructiveRole)
            cancel = dialog.addButton(window.t('cancel'), QMessageBox.ButtonRole.RejectRole)
            dialog.setDefaultButton(cancel)
            dialog.setEscapeButton(cancel)
            dialog.exec()
            if dialog.clickedButton() != apply:
                window.set_feedback('lan_update_cancelled')
                return
            def start_update():
                run_lan_work(window, lambda: update_registered_player(window.root, source, summary, host_profile=host_profile),
                             lambda value: window.set_feedback('lan_updated', name=value['after']['name'], path=value['backup']))
            QTimer.singleShot(0, start_update)
        run_lan_work(window, lambda: preview_player_update(window.root, source, host_profile=host_profile), previewed)

    def register(self):
        window = self.window
        if worker_busy(window) or not window.prepare_profile_action():
            return
        steam = getattr(window, 'steam_profile', True)
        mode = window.mode if steam else window.lan.mode
        address = window.address if steam else window.lan.address
        if mode.currentData() not in {'lan', 'host'}:
            window.set_feedback('lan_select_host_mode')
            return
        try:
            host = address.text().strip()
            origin_for(host)
        except ValueError as error:
            window.show_error(error)
            return
        source, _ = QFileDialog.getOpenFileName(window, window.t('lan_request_file'), '', 'MCV (*.mcvplayer)')
        if not source:
            return
        destination, _ = QFileDialog.getSaveFileName(window, window.t('lan_connection_file'),
                         str(window.root / 'exports/conexion-laptop.mcvlan'), 'MCV (*.mcvlan)')
        if not destination:
            return
        if Path(destination).suffix.lower() != '.mcvlan':
            destination += '.mcvlan'
        host_profile = None if steam else window.profile
        if not steam and host_profile is None:
            return
        run_lan_work(window, lambda: register_player(window.root, source, host, destination, host_profile=host_profile),
                     lambda value: window.set_feedback('lan_registered_existing' if value.get('existing_save_preserved') else 'lan_registered',
                                                        name=value['name'], path=value['connection_file']))


class JoinPanel(QGroupBox):
    def __init__(self, window, steam=False):
        super().__init__(window)
        self.window = window
        self.steam = steam
        self.settings_path = window.root / ('research/steam-join-network.json' if steam else 'research/standalone-network.json')
        layout = QVBoxLayout(self)
        form = QFormLayout()
        if steam:
            self.mode, self.address = window.mode, window.address
            self.address_label = None
        else:
            self.mode = QComboBox()
            self.mode.addItem(window.t('lan_local_mode'), 'local')
            self.mode.addItem(window.t('lan_join_mode'), 'join')
            self.mode.addItem(window.t('lan_host_mode'), 'host')
            self.address = QLineEdit()
            window.bind_text(self.address, 'lan_host_hint', 'setPlaceholderText')
            form.addRow(window.bind_text(QLabel(), 'server_for'), self.mode)
            self.address_label = QLabel()
            form.addRow(self.address_label, self.address)
            layout.addLayout(form)
        row = QHBoxLayout()
        responsive_row(window, row)
        self.export_button = window.bind_text(QPushButton(), 'lan_export')
        self.import_button = window.bind_text(QPushButton(), 'lan_import')
        self.check_button = window.bind_text(QPushButton(), 'lan_check')
        for button in (self.export_button, self.import_button, self.check_button):
            row.addWidget(button)
        layout.addLayout(row)
        note = window.bind_text(QLabel(), 'lan_progress_note')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.details = QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.summary = None
        self.monitor = RemoteProfileMonitor(self)
        self.export_button.clicked.connect(self.export)
        self.import_button.clicked.connect(self.import_file)
        self.check_button.clicked.connect(self.check)
        try:
            document = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if document.get('format') != 1 or document.get('mode') not in {'local', 'join', 'host', 'lan'}:
                raise ValueError()
            if document.get('host'):
                origin_for(document['host'])
                self.address.setText(document['host'])
            mode = document['mode']
            if steam and mode == 'host':
                mode = 'lan'
            elif not steam and mode == 'lan':
                mode = 'host'
            self.mode.setCurrentIndex(self.mode.findData(mode))
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        if not steam:
            self.mode.currentIndexChanged.connect(window.network_mode_changed)
        self.address.textChanged.connect(self.address_changed)
        self.retranslate()

    @property
    def joining(self):
        return self.mode.currentData() == 'join'

    @property
    def hosting(self):
        return self.mode.currentData() in {'host', 'lan'}

    def address_changed(self):
        self.monitor.address_changed()
        self.monitor.render()

    def save(self):
        host = self.address.text().strip()
        if self.joining or self.hosting:
            origin_for(host)
        atomic_json_write(self.settings_path, {'format': 1, 'mode': self.mode.currentData(), 'host': host})

    def retranslate(self):
        if not self.steam:
            self.mode.setItemText(0, self.window.t('lan_local_mode'))
            self.mode.setItemText(1, self.window.t('lan_join_mode'))
            self.mode.setItemText(2, self.window.t('lan_host_mode'))
        if self.address_label is not None:
            self.address_label.setText(self.window.t('lan_ip' if self.hosting else 'lan_remote_ip'))
        self.export_button.setText(self.window.t('lan_export_local' if self.joining else 'lan_export'))
        self.render()

    def render(self):
        if self.joining and self.summary:
            label = self.window.t('lan_remote_profile', **{key: self.summary[key] for key in ('name', 'level', 'host')})
            if self.summary.get('needs_initiation'):
                label += '\n' + self.window.t('lan_initiation')
            if 'xp' in self.summary:
                label += '\n' + self.window.t('lan_stats', xp=self.summary['xp'], agents=self.summary['agents'], skins=self.summary['skins'])
                labels = {key: self.window.t('currency_' + key) for key in ('Credits','HardCurrency','VersusCoins','UpgradeTokens','SeasonTickets')}
                label += '\n' + ', '.join(labels.get(key, key) + ': ' + str(value)
                                          for key, value in sorted(self.summary['currencies'].items()))
            self.details.setText(label)
        elif self.joining and self.monitor.error:
            error = self.monitor.error
            self.details.setText(self.window.t(error.code, **error.values) if isinstance(error, LanError)
                                 else self.window.t('operation_error', error=str(error)))
        else:
            self.details.clear()

    def refresh(self, busy):
        has_profile = self.window.profile is not None
        self.mode.setEnabled(not busy)
        self.address.setEnabled((self.joining or self.hosting) and not busy)
        for button in (self.export_button, self.import_button, self.check_button):
            button.setEnabled(has_profile and not busy)
        self.check_button.setEnabled(has_profile and self.joining and not busy)
        self.render()

    def export(self):
        window = self.window
        if not window.profile or not window.prepare_profile_action() or worker_busy(window):
            return
        destination, _ = QFileDialog.getSaveFileName(window, window.t('lan_request_file'),
                         str(window.root / 'exports' / (window.profile.account + '.mcvplayer')), 'MCV (*.mcvplayer)')
        if not destination:
            return
        if Path(destination).suffix.lower() != '.mcvplayer':
            destination += '.mcvplayer'
        profile = window.profile
        run_lan_work(window, lambda: export_player(window.root, profile, destination),
                     lambda value: window.set_feedback('lan_exported', path=str(value)))

    def import_file(self):
        window = self.window
        if not window.profile or not window.prepare_profile_action() or worker_busy(window):
            return
        source, _ = QFileDialog.getOpenFileName(window, window.t('lan_connection_file'), '', 'MCV (*.mcvlan)')
        if not source:
            return
        try:
            document = import_connection(window.root, window.profile, source)
            from urllib.parse import urlsplit
            self.address.setText(urlsplit(document['bootstrap_url']).hostname)
            self.mode.setCurrentIndex(self.mode.findData('join'))
            self.save()
            window.set_feedback('lan_imported')
        except (ValueError, OSError, RuntimeError) as error:
            window.show_error(error)
        window.refresh_profile()

    def check(self):
        window = self.window
        if not window.profile or not window.prepare_profile_action() or worker_busy(window):
            return
        try:
            self.save()
            connection = load_connection(window.root, window.profile, self.address.text())
        except (ValueError, OSError, RuntimeError) as error:
            window.show_error(error)
            return
        def done(value):
            self.monitor.accept(value)
            window.set_feedback('lan_checked')
        run_lan_work(window, lambda: check_connection(connection), done)
