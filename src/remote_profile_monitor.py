"""Refresh LAN profile displays without blocking Qt or modifying local saves."""
import hashlib
import time
from PyQt6.QtCore import QObject, QEvent, QThread, QTimer, pyqtSignal
from .lan_profiles import check_connection, load_connection, checked_identity


class ProfileRead(QThread):
    result = pyqtSignal(object, object)
    def __init__(self, connection, parent):
        super().__init__(parent)
        self.connection = connection

    def run(self):
        try:
            self.result.emit(None, check_connection(self.connection, timeout=2, ports=False))
        except Exception as error:
            self.result.emit(error, None)


class RemoteProfileMonitor(QObject):
    def __init__(self, panel):
        super().__init__(panel.window)
        self.panel, self.window = panel, panel.window
        self.key, self.error, self.worker = None, None, None
        self.generation = 0
        self.pending = self.closing = False
        self.last_read = 0.
        self.last_value_time = 0.
        self.interval = 5.
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.synchronize)
        self.timer.start()
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(400)
        self.debounce.timeout.connect(lambda: self.synchronize(force=True))
        self.window.installEventFilter(self)

    def eventFilter(self, watched, event):
        # Qt may call an installed filter while Python clears a widget cycle.
        if watched is getattr(self, 'window', None) and event.type() == QEvent.Type.Show:
            QTimer.singleShot(0, lambda: self.synchronize(force=True))
        return False

    def connection(self):
        if not self.panel.joining or self.window.profile is None:
            return None, None
        connection = load_connection(self.window.root, self.window.profile, self.panel.address.text().strip())
        identity = connection['identity']
        key = (str(self.window.profile.save_path), connection['bootstrap_url'], identity['credential'],
               identity['device_id'], hashlib.sha256(identity['password'].encode('utf-8')).hexdigest())
        return connection, key

    def invalidate(self):
        self.generation += 1
        self.key = None
        self.panel.summary = None
        self.error = None
        self.last_read = 0.
        self.last_value_time = 0.

    def address_changed(self):
        self.invalidate()
        if not self.closing:
            self.debounce.start()

    def synchronize(self, force=False):
        if self.closing:
            return
        if not self.panel.joining:
            if self.key is not None or self.panel.summary is not None:
                self.invalidate()
            return
        try:
            connection, key = self.connection()
        except (ValueError, OSError, RuntimeError) as error:
            self.invalidate()
            self.error = error
            self.render()
            return
        if key != self.key:
            self.invalidate()
            self.key = key
        if connection is None or self.pending or not self.window.isVisible():
            return
        if not force and time.monotonic() - self.last_read < self.interval:
            return
        self.pending = True
        self.last_read = time.monotonic()
        generation = self.generation
        worker = ProfileRead(connection, self)
        self.worker = worker
        def received(error, value):
            if generation != self.generation or self.closing:
                return
            try:
                _, current = self.connection()
            except (ValueError, OSError, RuntimeError):
                return
            if current != key:
                return
            if error is None:
                self.accept(value)
            else:
                self.panel.summary = None
                self.error = error
                self.render()
        def finished():
            self.pending = False
            if self.closing:
                QTimer.singleShot(0, self.window.close)
            elif generation != self.generation:
                QTimer.singleShot(0, lambda: self.synchronize(force=True))
            worker.deleteLater()
            if self.worker is worker:
                self.worker = None
        worker.result.connect(received)
        worker.finished.connect(finished)
        worker.start()

    def accept(self, value):
        """Service/check results are accepted only for this current connection."""
        try:
            connection, key = self.connection()
            if connection is None or value['account'] != checked_identity(connection['identity']):
                return False
            from urllib.parse import urlsplit
            if value['host'] != urlsplit(connection['bootstrap_url']).hostname:
                return False
        except (ValueError, OSError, RuntimeError, KeyError, TypeError):
            return False
        if self.key != key:
            self.invalidate()
            self.key = key
        observed = value.get('observed_at', 0.)
        if type(observed) not in (int, float) or observed < self.last_value_time:
            return False
        self.last_value_time = observed
        self.panel.summary = dict(value)
        self.error = None
        self.render()
        return True

    def render(self):
        self.panel.render()
        if hasattr(self.window, 'profile_name'):
            self.window.render_profile_summary(self.panel)

    def close(self):
        self.closing = True
        self.window.removeEventFilter(self)
        self.timer.stop()
        self.debounce.stop()
        return not self.pending
