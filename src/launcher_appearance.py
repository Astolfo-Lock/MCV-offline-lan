"""Shared, persistent launcher/dialog appearance without changing save operations."""
from pathlib import Path
import re

from PyQt6.QtCore import QObject, QEvent, Qt
from PyQt6.QtGui import QFontDatabase, QPalette, QColor
from PyQt6.QtWidgets import QApplication, QDialog, QMainWindow, QLabel

from .launcher_i18n import LauncherLanguage
from .launcher_visuals import ASSETS, STYLE

EXTRA = '''
QDialog {background:#0b191e;}
QMainWindow {background:#081114;}
QLabel#dialogTitle {font:900 25px "TCF Noli"; color:#e9efed; padding-bottom:12px; border-bottom:1px solid #426b60;}
QFrame#mapCard {background:#10272b; border:1px solid #386258;}
QGroupBox {background:#0d2227; border:1px solid #385d54; margin-top:14px; padding:16px;}
QGroupBox::title {subcontrol-origin:margin; left:12px; color:#89d1bd;}
QLineEdit, QSpinBox {background:#0b191e; color:#e0ece7; border:1px solid #38534f; padding:8px; min-height:22px; selection-background-color:#34776c;}
QTableWidget {background:#0b1a20; alternate-background-color:#11272b; gridline-color:#294a42; border:1px solid #385d54; selection-background-color:#28584c; selection-color:white;}
QTreeView, QListView {background:#0b1a20; alternate-background-color:#11272b; color:#e0ece7; border:1px solid #385d54; selection-background-color:#28584c;}
QToolButton {background:#183b37; color:#e0ece7; padding:5px; border:1px solid #385d54;}
QSpinBox::up-button, QSpinBox::down-button {background:#183b37; width:18px; border-left:1px solid #385d54;}
QSpinBox::up-arrow {width:0; height:0; border-left:4px solid transparent; border-right:4px solid transparent; border-bottom:5px solid #cfead9;}
QSpinBox::down-arrow {width:0; height:0; border-left:4px solid transparent; border-right:4px solid transparent; border-top:5px solid #cfead9;}
QHeaderView::section {background:#183b37; color:#d1e6dc; padding:9px; border:0; font-weight:600;}
QCheckBox, QRadioButton {spacing:9px; padding:6px;}
QCheckBox::indicator {width:17px; height:17px; border:1px solid #719c8c; background:#0b191e;}
QCheckBox::indicator:checked {background:#5eb49b; border:2px solid #b8eed5;}
QRadioButton::indicator {width:16px; height:16px; border:1px solid #719c8c; border-radius:9px; background:#0b191e;}
QRadioButton::indicator:checked {background:#dfb668; border:3px solid #f4dba5;}
QCheckBox:disabled, QRadioButton:disabled {color:#6d8980;}
QMessageBox QLabel {min-width:230px;}
QMessageBox QPushButton, QInputDialog QPushButton {min-width:78px;}
QPushButton#saveChanges {background:#c49c50; color:#101d1a; border:1px solid #f2d895; font-weight:900;}
QPushButton#saveChanges:hover {background:#e4be70;}
QTabBar::tab {background:#142c30; color:#b2cfc3; padding:10px 18px; border:1px solid #385d54;}
QTabBar::tab:selected {background:#295b4f; color:white;}
QScrollArea, QAbstractScrollArea {border:0;}
'''


def appearance_style(language):
    text = STYLE + EXTRA
    if language.code == 'hi':
        text = text.replace('"TCF Noli"', '"Nirmala UI"').replace('"Play"', '"Nirmala UI"')
        text += '\nQLabel#heroTitle {font-size:31px;} QLabel#eyebrow, QLabel#micro, QLabel#navCaption {letter-spacing:0;}'
    scale = language.text_scale / 100
    for pattern in (r'(font-size:\s*)(\d+)(px)', r'(font:\s*(?:\d+\s+)?)(\d+)(px)'):
        text = re.sub(pattern, lambda m:m[1]+str(round(int(m[2])*scale))+m[3], text)
    return text


def theme_window(window, root):
    language = LauncherLanguage(root)
    from .launcher_qt_i18n import install_qt_language
    install_qt_language(QApplication.instance(),language.code)
    QApplication.instance().setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
    for name in ('heading.ttf','body.ttf','technical.ttf'):
        path = ASSETS/name
        if path.is_file() and not getattr(QApplication.instance(),'_mcv_fonts_ready',False):
            QFontDatabase.addApplicationFont(str(path))
    QApplication.instance()._mcv_fonts_ready = True
    palette=window.palette()
    for role,color in ((QPalette.ColorRole.Window,'#0b191e'),(QPalette.ColorRole.Base,'#0b1a20'),
                       (QPalette.ColorRole.AlternateBase,'#11272b'),(QPalette.ColorRole.WindowText,'#e0ece7'),
                       (QPalette.ColorRole.Text,'#e0ece7'),(QPalette.ColorRole.Button,'#183b37'),
                       (QPalette.ColorRole.ButtonText,'#e0ece7'),(QPalette.ColorRole.Highlight,'#28584c'),
                       (QPalette.ColorRole.HighlightedText,'#ffffff')):
        palette.setColor(role,QColor(color))
    window.setPalette(palette)
    window.setStyleSheet(appearance_style(language))
    # Former inline Segoe styles must not override the common heading style.
    for title in window.findChildren(QLabel):
        if title.objectName() == 'dialogTitle':title.setStyleSheet('')
    table = getattr(window, 'table', None)
    if table is not None:
        table.verticalHeader().setDefaultSectionSize(max(30, table.fontMetrics().height()+12))


class LauncherAppearance(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.root = Path(owner.root).resolve()
        QApplication.instance().setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs, True)
        QApplication.instance().installEventFilter(self)

    def belongs(self, window):
        if Path(getattr(window,'root',self.root/'_unrelated')).resolve() == self.root:
            return True
        parent = window
        while parent is not None:
            if parent is self.owner or Path(getattr(parent,'root',self.root/'_unrelated')).resolve()==self.root:return True
            parent = parent.parentWidget()
        return False

    def refresh(self):
        for window in QApplication.topLevelWidgets():
            if isinstance(window,(QDialog,QMainWindow)) and self.belongs(window):
                theme_window(window,self.root)
                update = getattr(window,'retranslate',None)
                if update and window is not self.owner:update()

    def eventFilter(self, watched, event):
        if event.type()==QEvent.Type.Show and isinstance(watched,(QDialog,QMainWindow)) and self.belongs(watched):
            theme_window(watched,self.root)
        return False
