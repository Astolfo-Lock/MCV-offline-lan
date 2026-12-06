"""Shared MCV Qt artwork, gallery and agent carousel; no simulated actions."""
import json
from pathlib import Path
from PyQt6.QtCore import QAbstractAnimation, QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QLabel, QPushButton, QWidget, QVBoxLayout, QHBoxLayout, QSizePolicy

ASSETS = Path(__file__).resolve().parents[1] / 'assets/launcher'
TEAL = '#67cbbb'
GOLD = '#e7b861'


def label(text, style='body', wrap=False):
    result = QLabel(text)
    result.setObjectName(style)
    result.setWordWrap(wrap)
    result.setTextFormat(Qt.TextFormat.PlainText)
    return result

def button(text, style='secondary', slot=None):
    result = QPushButton(text)
    result.setObjectName(style)
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.setMinimumHeight(42)
    if slot:
        result.clicked.connect(slot)
    return result

def icon(name, color=TEAL):
    """Resolution-independent line icons, with the angular MCV visual language."""
    pixmap = QPixmap(40, 40)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(color), 1.8))
    if name == 'home':
        p.drawPolyline([QPointF(7, 19), QPointF(20, 8), QPointF(33, 19)])
        p.drawPolyline([QPointF(11, 18), QPointF(11, 32), QPointF(29, 32), QPointF(29, 18)])
        p.drawRect(QRectF(17, 23, 6, 9))
    elif name == 'network':
        p.drawRect(QRectF(15, 6, 10, 8))
        p.drawRect(QRectF(3, 27, 10, 8))
        p.drawRect(QRectF(27, 27, 10, 8))
        p.drawLine(20, 14, 20, 21)
        p.drawLine(8, 21, 32, 21)
        p.drawLine(8, 21, 8, 27)
        p.drawLine(32, 21, 32, 27)
    elif name == 'profile':
        p.drawEllipse(QRectF(14, 6, 12, 12))
        path = QPainterPath(QPointF(7, 33))
        path.cubicTo(7, 14, 33, 14, 33, 33)
        p.drawPath(path)
        p.drawLine(7, 33, 33, 33)
    elif name == 'settings':
        for y, x in ((10, 14), (20, 27), (30, 12)):
            p.drawLine(5, y, 35, y)
            p.fillRect(QRectF(x-4, y-4, 8, 8), QColor('#0b191e'))
            p.drawRect(QRectF(x-4, y-4, 8, 8))
    else:
        p.drawRect(QRectF(8, 7, 24, 27))
        for y in (14, 21, 28):
            p.drawLine(13, y, 27, y)
    p.end()
    return QIcon(pixmap)

class Backdrop(QWidget):
    def __init__(self):
        super().__init__()
        self.art = QPixmap(str(ASSETS / 'background.png'))

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#081114'))
        p.setOpacity(.42)
        p.drawPixmap(self.rect(), self.art)
        p.setOpacity(1)
        shade = QLinearGradient(0, 0, self.width(), self.height())
        shade.setColorAt(0, QColor(5, 13, 16, 80))
        shade.setColorAt(.55, QColor(5, 13, 16, 175))
        shade.setColorAt(1, QColor(50, 7, 14, 120))
        p.fillRect(self.rect(), shade)
        p.setPen(QColor(90, 182, 171, 10))
        for x in range(0, self.width(), 38):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 38):
            p.drawLine(0, y, self.width(), y)

class Hero(QWidget):
    def __init__(self, play, translate):
        super().__init__()
        self.tr = translate
        self._texts = []
        self.setMinimumHeight(350)
        self.setMinimumWidth(435)
        self.agents = json.loads((ASSETS/'agents.json').read_bytes())
        self.agent_index = 0
        self.next_index = 0
        self.blend = 0.0
        self.paused = False
        self.pixmap_cache = {}
        self.agent = self.agent_pixmap(0)
        self.next_agent = self.agent
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(1100)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.valueChanged.connect(self.set_blend)
        self.animation.finished.connect(self.finish_transition)
        self.rotation = QTimer(self)
        self.rotation.setInterval(6000)
        self.rotation.timeout.connect(self.advance_agent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 25, 24, 25)
        layout.setSpacing(10)
        layout.addWidget(self.text('ui_hero_kicker', 'eyebrow'))
        title = self.text('ui_hero_title', 'heroTitle')
        layout.addWidget(title)
        note = self.text('ui_hero_copy', 'heroCopy')
        layout.addWidget(note)
        layout.addStretch()
        bottom_row = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self.text('ui_preparation', 'eyebrow'))
        play_button = button(self.tr('ui_play'), 'play', play)
        play_button.setFixedWidth(222)
        play_button.setMinimumHeight(57)
        self.play_button = play_button
        left.addWidget(play_button)
        left.addWidget(self.text('ui_play_hint', 'micro'))
        bottom_row.addLayout(left)
        bottom_row.addStretch()
        right = QVBoxLayout()
        right.addStretch()
        self.agent_caption = label('', 'eyebrow')
        self.agent_caption.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.agent_caption)
        controls = QHBoxLayout()
        controls.setSpacing(5)
        self.previous_agent = button('‹', 'pager', lambda: self.advance_agent(-1))
        self.previous_agent.setFixedSize(30, 30)
        self.previous_agent.setAccessibleName(self.tr('ui_prev_agent'))
        self.previous_agent.setToolTip(self.tr('ui_prev_agent'))
        self.pause_agent = button(self.tr('ui_pause'), 'carouselPause', self.toggle_rotation)
        self.pause_agent.setFixedSize(66, 30)
        self.pause_agent.setAccessibleName(self.tr('ui_pause_agents'))
        self.following_agent = button('›', 'pager', self.advance_agent)
        self.following_agent.setFixedSize(30, 30)
        self.following_agent.setAccessibleName(self.tr('ui_next_agent'))
        self.following_agent.setToolTip(self.tr('ui_next_agent'))
        for control in (self.previous_agent, self.pause_agent, self.following_agent):
            controls.addWidget(control)
        right.addLayout(controls)
        bottom_row.addLayout(right)
        layout.addLayout(bottom_row)
        self.update_caption()

    def text(self, key, style):
        widget = label(self.tr(key), style)
        self._texts.append((widget, key))
        return widget

    def retranslate(self):
        for widget, key in self._texts:
            widget.setText(self.tr(key))
        self.play_button.setText(self.tr('ui_play'))
        self.previous_agent.setAccessibleName(self.tr('ui_prev_agent'))
        self.previous_agent.setToolTip(self.tr('ui_prev_agent'))
        self.following_agent.setAccessibleName(self.tr('ui_next_agent'))
        self.following_agent.setToolTip(self.tr('ui_next_agent'))
        self.pause_agent.setText(self.tr('ui_resume' if self.paused else 'ui_pause'))
        self.pause_agent.setAccessibleName(self.tr('ui_resume_agents' if self.paused else 'ui_pause_agents'))
        self.update_caption()

    def agent_pixmap(self, index):
        if index not in self.pixmap_cache:
            pixmap = QPixmap(str(ASSETS/self.agents[index]['image']))
            if pixmap.isNull():
                raise RuntimeError(self.tr('ui_missing_art'))
            self.pixmap_cache[index] = pixmap
        return self.pixmap_cache[index]

    def update_caption(self):
        entry = self.agents[self.agent_index]
        self.agent_caption.setText(self.tr('ui_agent_caption', name=entry['name'].upper(), current=self.agent_index+1, total=len(self.agents)))

    def set_blend(self, value):
        self.blend = float(value)
        self.update()

    def advance_agent(self, step=1):
        if self.animation.state() != QAbstractAnimation.State.Stopped:
            return
        # clicked(bool) and timeout() both select the next agent.
        if isinstance(step, bool):
            step = 1
        self.next_index = (self.agent_index+step) % len(self.agents)
        self.next_agent = self.agent_pixmap(self.next_index)
        self.rotation.stop()
        self.animation.start()

    def finish_transition(self):
        self.agent_index = self.next_index
        self.agent = self.next_agent
        self.blend = 0.0
        self.update_caption()
        # Two texture slots during the blend; release all older portraits.
        self.pixmap_cache = {self.agent_index:self.agent}
        if not self.paused and self.isVisible():
            self.rotation.start()
        self.update()

    def toggle_rotation(self):
        self.paused = not self.paused
        self.pause_agent.setText(self.tr('ui_resume' if self.paused else 'ui_pause'))
        self.pause_agent.setAccessibleName(self.tr('ui_resume_agents' if self.paused else 'ui_pause_agents'))
        if self.paused:
            self.rotation.stop()
        elif self.animation.state() == QAbstractAnimation.State.Stopped and self.isVisible():
            self.rotation.start()

    def showEvent(self, event):
        super().showEvent(event)
        if self.animation.state() == QAbstractAnimation.State.Paused:
            self.animation.resume()
        elif not self.paused and self.animation.state() == QAbstractAnimation.State.Stopped:
            self.rotation.start()

    def hideEvent(self, event):
        self.rotation.stop()
        if self.animation.state() == QAbstractAnimation.State.Running:
            self.animation.pause()
        super().hideEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(10, 26, 30, 215))
        glow = QLinearGradient(0, 0, self.width(), self.height())
        glow.setColorAt(0, QColor(25, 77, 75, 65))
        glow.setColorAt(.55, QColor(9, 24, 28, 0))
        glow.setColorAt(1, QColor(120, 24, 27, 100))
        p.fillRect(self.rect(), glow)
        p.setPen(QPen(QColor(81, 184, 170, 24), 1))
        for i in range(5):
            x = self.width()*.65+i*44
            p.drawLine(QPointF(x, 0), QPointF(x-160, self.height()))
        compact = self.width() < 620
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for pixmap, opacity in ((self.agent, 1-self.blend), (self.next_agent, self.blend)):
            if opacity <= 0:
                continue
            height = self.height()*1.08
            width = height*pixmap.width()/pixmap.height()
            p.setOpacity(opacity)
            p.drawPixmap(QRectF(self.width()-width, -8, width, height), pixmap, QRectF(pixmap.rect()))
        p.setOpacity(1)
        veil = QLinearGradient(0, 0, self.width(), 0)
        veil.setColorAt(0, QColor('#0b1a1f'))
        veil.setColorAt(.37, QColor(11, 26, 31, 242 if compact else 228))
        veil.setColorAt(.65, QColor(11, 26, 31, 175 if compact else 35))
        veil.setColorAt(1, QColor(11, 26, 31, 0))
        p.fillRect(self.rect(), veil)
        bottom = QLinearGradient(0, self.height()*.65, 0, self.height())
        bottom.setColorAt(0, QColor(6, 15, 18, 0))
        bottom.setColorAt(1, QColor(6, 15, 18, 190))
        p.fillRect(self.rect(), bottom)
        p.setPen(QColor('#356158'))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.setPen(QPen(QColor(TEAL), 2))
        p.drawLine(0, 0, 45, 0)
        p.drawLine(0, 0, 0, 35)
        p.drawLine(self.width()-45, self.height()-1, self.width(), self.height()-1)

class MapCard(QPushButton):
    def __init__(self, name, subtitle, image, clicked, translate):
        super().__init__()
        self.tr = translate
        self.map_name = name
        self.subtitle = subtitle
        self.art = QPixmap(str(ASSETS/image))
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(130, 116)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(124)
        self.setAccessibleName(self.tr('ui_map_access', name=name))
        self.setToolTip(self.tr('ui_map_access', name=name))
        self.clicked.connect(clicked)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        scaled = self.art.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        p.drawPixmap((self.width()-scaled.width())//2, (self.height()-scaled.height())//2, scaled)
        shade = QLinearGradient(0, 0, 0, self.height())
        shade.setColorAt(0, QColor(4, 12, 16, 20 if self.underMouse() else 65))
        shade.setColorAt(1, QColor(4, 12, 16, 245))
        p.fillRect(self.rect(), shade)
        p.setPen(QColor('white'))
        p.setFont(QFont('TCF Noli', 15, QFont.Weight.Black))
        p.drawText(14, self.height()-30, self.map_name.upper())
        p.setFont(QFont('Play', 8))
        p.setPen(QColor(TEAL if self.isChecked() else '#9cb2b6'))
        p.drawText(14, self.height()-12, self.tr('ui_selected') if self.isChecked() else self.tr('ui_map_card_hint'))
        p.setPen(QPen(QColor(GOLD if self.isChecked() else '#31504e'), 2 if self.isChecked() else 1))
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))
        if self.hasFocus():
            p.setPen(QPen(QColor(TEAL), 2, Qt.PenStyle.DashLine))
            p.drawRect(self.rect().adjusted(5, 5, -5, -5))

STYLE = '\nQMainWindow, QScrollArea {background:#081114;}\nQWidget {color:#e9efed; font-family:"TCF Noli"; font-size:14px;}\nQLabel, QStackedWidget, QScrollArea > QWidget > QWidget {background:transparent;}\nQFrame#sidebar {background:rgba(6,18,22,240); border-right:1px solid #28413f;}\nQFrame#header {background:transparent; border-bottom:1px solid #29403f;}\nQFrame#panel {background:rgba(10,25,30,233); border:1px solid #2c4948;}\nQLabel#brandSmall {font:12px "TCF Noli"; letter-spacing:4px; color:#c3d4ce;}\nQLabel#brand {font:900 30px "TCF Noli"; letter-spacing:7px; color:white;}\nQLabel#pageTitle {font:900 24px "TCF Noli"; color:#f4f6f1;}\nQLabel#sectionTitle {font:900 18px "TCF Noli"; letter-spacing:1px;}\nQLabel#heroTitle {font:900 42px "TCF Noli"; color:#f8f7f2;}\nQLabel#heroCopy {font:15px "TCF Noli"; color:#b9cbc8;}\nQLabel#eyebrow {font:10px "Play"; letter-spacing:1px; color:#81c9bd;}\nQLabel#micro {font:9px "Play"; letter-spacing:1px; color:#809995;}\nQLabel#muted {font-size:14px; color:#9fb5b0;}\nQLabel#navCaption {font:10px "TCF Noli"; color:#8ec4ba;}\nQLabel#sidebarBuild {font:10px "Play"; color:#547f78; padding-left:10px;}\nQLabel#previewBadge {font:9px "Play"; color:#ddbb79; border:1px solid #6c5a38; padding:8px;}\nQLabel#statusBadge {font:10px "Play"; color:#9bb4ac; padding:8px;}\nQLabel#cardStatus {font:12px "Play"; color:#d5e7dc; border-top:1px solid #2c4948; padding-top:15px;}\nQLabel#notice {font:12px "TCF Noli"; color:#a5bdb7; min-height:19px; padding:4px 0;}\nQLabel#logText {font:13px "Play"; color:#9bc7bd;}\nQLabel#profileEmblem {font:900 45px "TCF Noli"; color:#e5c279; border:2px solid #bd9955; background:#283c39;}\nQPushButton {background:#183534; color:#c9ded8; border:1px solid #3c6660; padding:10px 15px; font:12px "TCF Noli";}\nQPushButton:hover {background:#24504a; border-color:#7acabc; color:white;}\nQPushButton:pressed {background:#357066;}\nQPushButton:focus {border:2px solid #9cdfd1;}\nQPushButton:disabled {color:#718d84; border-color:#283e39;}\nQPushButton#nav {padding:0; background:transparent; border:0; border-left:2px solid transparent;}\nQPushButton#nav:hover {background:rgba(65,136,122,30);}\nQPushButton#nav:checked {background:rgba(65,136,122,48); border-left:2px solid #66c6b5;}\nQPushButton#nav:focus {border:1px solid #72b6a7;}\nQPushButton#play {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #f2ce7d,stop:1 #c5923c); border:1px solid #ffe5a5; border-left:4px solid #fff0b8; color:#1b241f; font:900 26px "TCF Noli"; padding:10px 22px; text-align:left;}\nQPushButton#play:hover {background:#f5d48d; border-color:#fff3c9;}\nQPushButton#play:pressed {background:#ba8e41;}\nQPushButton#connect {background:#34776c; border:1px solid #71bba9; color:#f4f7ec; font:900 13px "TCF Noli";}\nQPushButton#connect:hover {background:#449282;}\nQPushButton#textButton {font:10px "Play"; background:transparent; border:0; color:#81baae; padding:5px;}\nQPushButton#textButton:hover {color:white;}\nQPushButton#pager {padding:0; font:22px "TCF Noli"; background:rgba(12,33,37,215); border:1px solid #456d63;}\nQPushButton#pager:hover {background:#34695c;}\nQPushButton#carouselPause {padding:0; font:9px "Play"; background:rgba(12,33,37,215);}\nQComboBox, QLineEdit {background:#0b191e; color:#e0ece7; border:1px solid #38534f; padding:9px 11px; min-height:18px; font:13px "TCF Noli"; selection-background-color:#34776c;}\nQComboBox:focus, QLineEdit:focus {border:1px solid #8ad7c5;}\nQLineEdit:disabled {color:#657e77; background:#102024;}\nQComboBox::drop-down {border:0; width:22px;}\nQComboBox::down-arrow {width:0; height:0; border-left:4px solid transparent; border-right:4px solid transparent; border-top:5px solid #82b6a9;}\nQComboBox QAbstractItemView {background:#10282b; color:#e4f0e9; selection-background-color:#2b5d54; padding:4px;}\nQScrollBar:vertical {background:#0b1a1f; width:9px;}\nQScrollBar::handle:vertical {background:#375a51; min-height:35px;}\nQScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}\nQToolTip {background:#17332f; color:#e8eee5; border:1px solid #6daa9d; padding:6px;}\n\nQPlainTextEdit {background:#08181d; color:#b4d2c6; border:1px solid #35534c; padding:12px; font:13px "Segoe UI";}\nQLabel#profileTitle {color:#84d7bc; font-weight:600; font-size:18px;}\nQPushButton#primaryProxy {background:transparent;}\nQComboBox QAbstractItemView {font-family:"Segoe UI";}\n'
