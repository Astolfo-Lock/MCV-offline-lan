"""Keep top-level Qt windows inside the usable screen, including high DPI."""
from PyQt6.QtCore import QEvent, QObject, QRect, QTimer
from PyQt6.QtWidgets import QBoxLayout, QDialog, QMainWindow, QScrollArea, QVBoxLayout, QWidget


def fitted_frame(frame, available, margin=8):
    area = available.adjusted(margin, margin, -margin, -margin)
    width, height = min(frame.width(), area.width()), min(frame.height(), area.height())
    return QRect(max(area.left(), min(frame.left(), area.right() - width + 1)),
                 max(area.top(), min(frame.top(), area.bottom() - height + 1)), width, height)


class ScreenFit(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.screen = None
        self.handle = None
        self.pending = False
        window.installEventFilter(self)
        self.schedule()

    def schedule(self, *args):
        if not self.pending:
            self.pending = True
            QTimer.singleShot(0, self.fit)

    def fit(self, available=None):
        self.pending = False
        window = self.window
        if not window.isVisible():
            return
        for row in getattr(window, '_responsive_rows', []):
            row.setDirection(QBoxLayout.Direction.TopToBottom if window.width() < 700 else QBoxLayout.Direction.LeftToRight)
        handle = window.windowHandle()
        if handle is not None and handle != self.handle:
            self.handle = handle
            handle.screenChanged.connect(self.schedule)
        screen = window.screen()
        if screen is None:
            return
        if screen != self.screen:
            if self.screen is not None:
                try:
                    self.screen.availableGeometryChanged.disconnect(self.schedule)
                except (TypeError, RuntimeError):
                    pass
            self.screen = screen
            screen.availableGeometryChanged.connect(self.schedule)
        if window.isMaximized() or window.isFullScreen():
            return
        frame = window.frameGeometry()
        desired = fitted_frame(frame, available if available is not None else screen.availableGeometry())
        if desired.size() != frame.size():
            decoration_w = frame.width() - window.width()
            decoration_h = frame.height() - window.height()
            window.resize(max(1, desired.width() - decoration_w), max(1, desired.height() - decoration_h))
        window.move(desired.topLeft())

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.WindowStateChange):
            self.schedule()
        return False


def install_screen_fit(window, scroll=False):
    if hasattr(window, '_screen_fit'):
        return window._screen_fit
    if scroll:
        if isinstance(window, QMainWindow):
            body = window.centralWidget()
            if body is not None and not isinstance(body, QScrollArea):
                body = window.takeCentralWidget()
                area = QScrollArea()
                area.setWidgetResizable(True)
                area.setWidget(body)
                window.setCentralWidget(area)
        elif isinstance(window, QDialog) and window.layout() is not None:
            body = QWidget()
            body.setLayout(window.layout())
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(body)
            layout = QVBoxLayout(window)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(area)
    window.setMinimumSize(0, 0)
    window._screen_fit = ScreenFit(window)
    return window._screen_fit


def responsive_row(window, row):
    if not hasattr(window, '_responsive_rows'):
        window._responsive_rows = []
    window._responsive_rows.append(row)
