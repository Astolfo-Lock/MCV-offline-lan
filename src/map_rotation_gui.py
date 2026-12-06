"""PyQt6 map panel for the human operator of this host."""
from pathlib import Path
import json

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QPushButton, QRadioButton,
                             QScrollArea, QVBoxLayout, QWidget)

from .map_rotation import load_maps, next_map, read_settings, read_state, save_settings
from .launcher_i18n import LauncherLanguage
from .launcher_appearance import theme_window


class MapRotationWindow(QDialog):
    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.root = Path(root)
        self.maps = load_maps(self.root)
        settings = read_settings(self.root, self.maps)
        self.setWindowTitle('MCV · '+self.t('map_title'))
        self.resize(1120, 740)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        title = QLabel(self.t('map_title'))
        title.setObjectName('dialogTitle')
        self.title = title
        layout.addWidget(title)
        note = QLabel(self.t('map_help'))
        self.note = note
        note.setWordWrap(True)
        layout.addWidget(note)
        self.automatic = QCheckBox(self.t('map_auto'))
        self.automatic.setChecked(settings['automatic'])
        layout.addWidget(self.automatic)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        grid = QGridLayout(container)
        grid.setSpacing(14)
        self.choices = QButtonGroup(self)
        self.radios = {}
        self.images = {}
        art_root=Path(__file__).resolve().parents[1]/'assets/launcher'
        art_catalog=json.loads((art_root/'maps.json').read_bytes()) if (art_root/'maps.json').is_file() else []
        artwork={row['id']:art_root/row['image'] for row in art_catalog}
        for index, (key, item) in enumerate(self.maps.items()):
            card = QFrame()
            card.setObjectName('mapCard')
            card_layout = QVBoxLayout(card)
            image = QLabel()
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pixmap = QPixmap(str(artwork.get(key,self.root/'assets/maps'/item['image'])))
            if pixmap.isNull():
                raise ValueError('No se pudo cargar la imagen original de ' + item['name'])
            scaled=pixmap.scaled(220,124,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
            image.setPixmap(scaled.copy((scaled.width()-220)//2,(scaled.height()-124)//2,220,124))
            image.setToolTip(item['name'])
            self.images[key] = image
            card_layout.addWidget(image)
            radio = QRadioButton(item['name'])
            radio.setChecked(key == settings['manual_map'])
            self.choices.addButton(radio)
            self.radios[key] = radio
            def select_image(event, button=radio):
                if event.button() == Qt.MouseButton.LeftButton and button.isEnabled():
                    button.setChecked(True)
            image.mousePressEvent = select_image
            card_layout.addWidget(radio)
            grid.addWidget(card, index // 4, index % 4)
            radio.toggled.connect(self.update_summary)
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)
        self.status_key = 'map_initial'
        self.status = QLabel(self.t(self.status_key))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.close_button = QPushButton(self.t('close'))
        self.close_button.clicked.connect(self.close)
        self.save_button = QPushButton(self.t('map_save'))
        self.save_button.setObjectName('saveChanges')
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.close_button)
        buttons.addStretch()
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)
        self.automatic.toggled.connect(self.update_summary)
        self.setStyleSheet('''QWidget {background:#122126; color:#e3eeee; font:13px "Segoe UI";}
            QFrame#mapCard {background:#1d353c; border:1px solid #41646b; border-radius:6px;}
            QPushButton {background:#27515a; padding:12px; border:1px solid #41646b; border-radius:5px;}
            QPushButton:hover {background:#356c75;}
            QRadioButton, QCheckBox {padding:6px;} QRadioButton:disabled {color:#8ca0a4;}
            QCheckBox::indicator {width:18px; height:18px; border:1px solid #8aa5aa; border-radius:3px; background:#122126;}
            QCheckBox::indicator:checked {background:#57d7cd; border:2px solid #d9fffc;}
            QScrollArea {border:0;}''')
        self.update_summary()
        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self.update_summary)
        self.state_timer.start(3000)
        theme_window(self,self.root)

    def t(self,key,**values):return LauncherLanguage(self.root).text(key,**values)

    def retranslate(self):
        self.setWindowTitle('MCV · '+self.t('map_title'))
        self.title.setText(self.t('map_title'))
        self.note.setText(self.t('map_help'))
        self.automatic.setText(self.t('map_auto'))
        self.close_button.setText(self.t('close'))
        self.save_button.setText(self.t('map_save'))
        if self.status_key:self.status.setText(self.t(self.status_key))
        self.update_summary()
        theme_window(self,self.root)

    def selected_map(self):
        return next(key for key, radio in self.radios.items() if radio.isChecked())

    def update_summary(self, _=None):
        automatic = self.automatic.isChecked()
        for radio in self.radios.values():
            radio.setEnabled(not automatic)
        try:
            state = read_state(self.root, self.maps)
            settings = {'automatic': automatic, 'manual_map': self.selected_map()}
            following = self.maps[next_map(settings, state['last_map'], self.maps)]['name']
            previous = self.maps[state['current_map']]['name'] if state['current_map'] else self.t('map_unassigned')
            mode = self.t('map_auto_summary',count=len(self.maps)) if automatic else self.t('map_manual_summary')
            self.summary.setText(self.t('map_summary',mode=mode,next=following,previous=previous))
        except (ValueError, OSError, KeyError) as error:
            self.summary.setText(str(error))

    def save(self):
        try:
            save_settings(self.root, self.automatic.isChecked(), self.selected_map())
        except (ValueError, OSError) as error:
            self.status_key = None
            self.status.setText(self.t('map_save_error',error=str(error)))
            return
        self.update_summary()
        self.status_key = 'map_saved'
        self.status.setText(self.t(self.status_key))

    def closeEvent(self, event):
        self.state_timer.stop()
        event.accept()
