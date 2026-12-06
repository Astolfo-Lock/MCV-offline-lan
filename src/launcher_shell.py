"""MCV presentation for both existing launcher controllers.

Reparents the real controls; presentation shortcuts click those same buttons.
No profile, networking or session implementation lives in this module.
"""
import json
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFontDatabase, QPixmap
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QScrollArea,
                             QStackedWidget, QVBoxLayout, QWidget, QButtonGroup, QComboBox, QCheckBox, QLineEdit)

from .launcher_visuals import ASSETS, STYLE, Backdrop, Hero, MapCard, button, icon
from .launcher_appearance import LauncherAppearance, appearance_style


class LauncherShell(Backdrop):
    def __init__(self, window, steam, legacy):
        super().__init__()
        self.owner = window
        self.steam = steam
        # Existing text bindings and layout objects remain valid for the controller.
        self.legacy = legacy
        legacy.hide()
        self.proxies = []
        self.selected_map = None
        self.setMinimumSize(880, 670)
        for font in ('heading.ttf', 'body.ttf', 'technical.ttf'):
            QFontDatabase.addApplicationFont(str(ASSETS/font))
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self.sidebar())
        main = QVBoxLayout()
        main.setContentsMargins(26, 0, 26, 12)
        main.setSpacing(14)
        outer.addLayout(main, 1)
        main.addWidget(self.header())
        self.pages = QStackedWidget()
        main.addWidget(self.pages, 1)
        self.pages.addWidget(self.home())
        self.pages.addWidget(self.network())
        self.pages.addWidget(self.profile())
        self.pages.addWidget(self.settings())
        self.pages.addWidget(self.log_page())
        window.feedback.setObjectName('notice')
        window.feedback.setWordWrap(True)
        main.addWidget(window.feedback)
        main.addWidget(self.text('ui_footer', 'micro'))
        self.poll = QTimer(self)
        self.poll.setInterval(400)
        self.poll.timeout.connect(self.refresh)
        self.appearance = LauncherAppearance(window)
        self.retranslate()
        self.select_page(0)

    def text(self, key, name='body'):
        widget = self.owner.bind_text(QLabel(), key)
        widget.setTextFormat(Qt.TextFormat.PlainText)
        widget.setWordWrap(True)
        widget.setObjectName(name)
        return widget

    def panel(self, key, help_key=None):
        frame = QFrame()
        frame.setObjectName('panel')
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(23, 23, 23, 23)
        layout.setSpacing(12)
        layout.addWidget(self.text(key, 'sectionTitle'))
        if help_key:
            layout.addWidget(self.text(help_key, 'muted'))
        return frame, layout

    def proxy(self, target, key=None, name='secondary'):
        proxy = button('', name, target.click)
        if key:
            self.owner.bind_text(proxy, key)
        self.proxies.append((proxy, target, key is None))
        return proxy

    def sidebar(self):
        side = QFrame()
        side.setObjectName('sidebar')
        side.setFixedWidth(105)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(7, 15, 7, 15)
        logo = QLabel()
        logo.setPixmap(QPixmap(str(ASSETS/'logo.png')).scaled(85, 66, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo)
        layout.addSpacing(25)
        self.navigation = []
        for index, (key, glyph) in enumerate((('ui_home','home'),('ui_network','network'),('ui_profile','profile'),('ui_settings','settings'),('ui_log','log'))):
            nav = button('', 'nav', lambda checked=False, i=index:self.select_page(i))
            nav.setCheckable(True)
            nav.setMinimumHeight(76)
            self.owner.bind_text(nav, key, 'setAccessibleName')
            stack = QVBoxLayout(nav)
            stack.setContentsMargins(1, 7, 1, 7)
            image = QLabel()
            image.setPixmap(icon(glyph).pixmap(30, 30))
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption = self.text(key, 'navCaption')
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for item in (image, caption):
                item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                stack.addWidget(item)
            self.navigation.append(nav)
            layout.addWidget(nav)
        layout.addStretch()
        mark = QLabel('MCV\nLAN / 10')
        mark.setObjectName('sidebarBuild')
        layout.addWidget(mark)
        return side

    def header(self):
        frame = QFrame()
        frame.setObjectName('header')
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(0, 17, 0, 17)
        brand = QVBoxLayout()
        for text, name in (('MODERN COMBAT','brandSmall'),('VERSUS','brand')):
            widget = QLabel(text)
            widget.setObjectName(name)
            brand.addWidget(widget)
        layout.addLayout(brand)
        layout.addStretch()
        language = QVBoxLayout()
        language.addWidget(self.text('language', 'micro'))
        self.owner.language_combo.setMinimumWidth(140)
        language.addWidget(self.owner.language_combo)
        layout.addLayout(language)
        layout.addSpacing(15)
        layout.addWidget(self.text('ui_steam' if self.steam else 'ui_standalone', 'previewBadge'))
        return frame

    def home(self):
        owner = self.owner
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(self.text('ui_operations', 'pageTitle'))
        row = QHBoxLayout()
        row.setSpacing(16)
        self.hero = Hero(owner.buttons['Play'].click, owner.t)
        self.proxies.append((self.hero.play_button, owner.buttons['Play'], False))
        row.addWidget(self.hero, 1)
        session, controls = self.panel('ui_session')
        session.setFixedWidth(316)
        mode = owner.mode if self.steam else owner.lan.mode
        address = owner.address if self.steam else owner.lan.address
        address_label = owner.address_label if self.steam else owner.lan.address_label
        # Move the existing form widgets too, including their translated labels.
        mode_label = next(widget for widget, key, setter, values in owner.text_bindings
                          if key == 'server_for' and isinstance(widget, QLabel))
        controls.addWidget(mode_label)
        controls.addWidget(mode)
        controls.addWidget(address_label)
        controls.addWidget(address)
        owner.state.setObjectName('cardStatus')
        owner.state.setWordWrap(True)
        controls.addWidget(owner.state)
        controls.addStretch()
        for key in ('Server', 'Menu', 'Stop'):
            owner.buttons[key].setMinimumWidth(0)
            owner.buttons[key].setObjectName('connect' if key == 'Server' else 'secondary')
            controls.addWidget(owner.buttons[key])
        options = self.owner.bind_text(button('', 'textButton', lambda:self.select_page(1)), 'ui_network_options')
        controls.addWidget(options)
        row.addWidget(session)
        layout.addLayout(row, 1)
        maps_title = QHBoxLayout()
        maps_title.addWidget(self.text('ui_maps', 'sectionTitle'))
        maps_title.addStretch()
        self.map_previous = button('‹', 'pager', lambda:self.change_map_page(-1))
        self.map_next = button('›', 'pager', lambda:self.change_map_page(1))
        for control, key in ((self.map_previous,'ui_prev_maps'),(self.map_next,'ui_next_maps')):
            control.setFixedSize(30, 30)
            owner.bind_text(control, key, 'setAccessibleName')
            owner.bind_text(control, key, 'setToolTip')
        self.map_page_caption = QLabel()
        self.map_page_caption.setObjectName('micro')
        maps_title.addWidget(self.map_previous)
        maps_title.addWidget(self.map_page_caption)
        maps_title.addWidget(self.map_next)
        rotation = self.proxy(owner.rotation_button, 'rotation', 'textButton')
        maps_title.addWidget(rotation)
        layout.addLayout(maps_title)
        self.maps = json.loads((ASSETS/'maps.json').read_bytes())
        self.map_pages = QStackedWidget()
        self.map_pages.setFixedHeight(124)
        self.map_buttons = QButtonGroup(self)
        for offset in range(0, len(self.maps), 3):
            map_page = QWidget()
            cards = QHBoxLayout(map_page)
            cards.setContentsMargins(0, 0, 0, 0)
            for i, entry in enumerate(self.maps[offset:offset+3]):
                name = entry['name']
                tile = MapCard(name, '', entry['image'], lambda checked=False,n=name:self.view_map(n), owner.t)
                tile.setChecked(offset+i == 0)
                self.map_buttons.addButton(tile)
                cards.addWidget(tile, 1)
            for unused in range(3-len(self.maps[offset:offset+3])):
                cards.addStretch(1)
            self.map_pages.addWidget(map_page)
        layout.addWidget(self.map_pages)
        self.map_note = self.text('ui_maps_help', 'micro')
        layout.addWidget(self.map_note)
        self.change_map_page(0)
        return page

    def network(self):
        owner = self.owner
        page, layout = self.panel('ui_network', 'ui_network_help')
        if self.steam:
            note = next(widget for widget,key,setter,values in owner.text_bindings if key == 'note_steam')
        else:
            note = owner.platform_note
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(owner.client_panel if self.steam else owner.lan)
        layout.addWidget(owner.host_enrollment.button)
        layout.addWidget(owner.host_enrollment.update_button)
        for key in ('Server','Play','Menu','Stop'):
            layout.addWidget(self.proxy(owner.buttons[key]))
            layout.addWidget(owner.action_details[key])
        layout.addStretch()
        return page

    def profile(self):
        owner = self.owner
        page, layout = self.panel('ui_profile', 'ui_profile_help')
        owner.profile_name.setObjectName('profileTitle')
        owner.profile_name.setWordWrap(True)
        layout.addWidget(owner.profile_name)
        owner.profile_path.setWordWrap(True)
        owner.profile_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(owner.profile_path)
        for widget in (owner.create_button, owner.rename_button, owner.delete_button, owner.editor_button):
            widget.setMinimumWidth(0)
            layout.addWidget(widget)
        if hasattr(owner, 'folder_button'):
            layout.addWidget(owner.folder_button)
        layout.addWidget(self.proxy((owner.client_panel if self.steam else owner.lan).export_button))
        layout.addStretch()
        return page

    def settings(self):
        page, layout = self.panel('ui_settings', 'ui_settings_help')
        layout.addWidget(self.text('language_note', 'muted'))
        layout.addWidget(self.text('ui_text_size','sectionTitle'))
        self.text_size = QComboBox()
        for scale in (100,115,130,150):self.text_size.addItem(f'{scale} %',scale)
        self.text_size.setCurrentIndex(self.text_size.findData(self.owner.language.text_scale))
        self.owner.bind_text(self.text_size,'ui_text_size','setAccessibleName')
        self.text_size.currentIndexChanged.connect(self.scale_changed)
        layout.addWidget(self.text_size)
        layout.addWidget(self.text('ui_text_size_help','muted'))
        self.hide_ip = QCheckBox()
        self.owner.bind_text(self.hide_ip,'ui_hide_ip')
        self.hide_ip.setChecked(self.owner.language.hide_ip)
        self.hide_ip.toggled.connect(self.privacy_changed)
        layout.addWidget(self.hide_ip)
        layout.addWidget(self.text('ui_hide_ip_help','muted'))
        from .firewall_access import request_access
        firewall=button('',slot=lambda:request_access(self.owner,force=True))
        self.owner.bind_text(firewall,'firewall_setup')
        layout.addWidget(firewall)
        layout.addWidget(self.text('firewall_help','muted'))
        layout.addWidget(self.owner.rotation_button)
        layout.addWidget(self.text('ui_maps_help', 'muted'))
        layout.addStretch()
        return page

    def scale_changed(self):
        try:self.owner.language.select_scale(self.text_size.currentData())
        except (OSError,ValueError) as error:
            self.text_size.blockSignals(True)
            self.text_size.setCurrentIndex(self.text_size.findData(self.owner.language.text_scale))
            self.text_size.blockSignals(False)
            self.owner.show_error(error)
            return
        self.retranslate()
        self.appearance.refresh()

    def privacy_changed(self, hidden):
        try:self.owner.language.select_privacy(hidden)
        except (OSError,ValueError) as error:
            self.hide_ip.blockSignals(True)
            self.hide_ip.setChecked(self.owner.language.hide_ip)
            self.hide_ip.blockSignals(False)
            self.owner.show_error(error)
            return
        # Re-render retained message values, never replace a network setting.
        for widget,key,setter,values in self.owner.text_bindings:
            getattr(widget,setter)(self.owner.t(key,**values))
        for attr,setter in (('feedback_text',self.owner.set_feedback),('state_text',self.owner.set_state)):
            value=getattr(self.owner,attr,None)
            if value:setter(value[0],**value[1])
        panel=self.owner.client_panel if self.steam else self.owner.lan
        panel.retranslate()
        self.owner.render_profile_summary(panel)
        self.apply_privacy()

    def apply_privacy(self):
        hidden=self.owner.language.hide_ip
        address=self.owner.address if self.steam else self.owner.lan.address
        address.setEchoMode(QLineEdit.EchoMode.Password if hidden else QLineEdit.EchoMode.Normal)
        self.owner.log.setVisible(not hidden)
        self.private_log_note.setVisible(hidden)

    def log_page(self):
        page, layout = self.panel('ui_log', 'ui_log_help')
        self.private_log_note=self.text('ui_private_log','muted')
        self.private_log_note.setWordWrap(True)
        layout.addWidget(self.private_log_note)
        layout.addWidget(self.owner.log, 1)
        return page

    def change_map_page(self, step):
        index = max(0, min(self.map_pages.count()-1, self.map_pages.currentIndex()+step))
        self.map_pages.setCurrentIndex(index)
        first = index*3+1
        self.map_page_caption.setText(f'{first:02}–{min(first+2,len(self.maps)):02} / {len(self.maps):02}')
        self.map_previous.setEnabled(index > 0)
        self.map_next.setEnabled(index < self.map_pages.count()-1)

    def view_map(self, name):
        self.selected_map = name
        self.map_note.setText(self.owner.t('ui_map_notice', name=name))

    def select_page(self, index):
        self.pages.setCurrentIndex(index)
        for i, nav in enumerate(self.navigation):
            nav.setChecked(i == index)
        self.refresh()

    def refresh(self):
        for proxy, source, mirror_text in self.proxies:
            proxy.setEnabled(source.isEnabled())
            proxy.setToolTip(source.text())
            if mirror_text:
                proxy.setText(source.text())

    def retranslate(self):
        self.apply_privacy()
        self.owner.setStyleSheet(appearance_style(self.owner.language))
        scale = self.owner.language.text_scale/100
        self.setMinimumWidth(round(880*scale))
        self.hero.setMinimumWidth(round(435*scale))
        self.hero.setMinimumHeight(round(350*scale))
        self.owner.state.parentWidget().setFixedWidth(round(316*scale))
        self.hero.retranslate()
        self.hero.pause_agent.setFixedWidth(max(66,self.hero.pause_agent.fontMetrics().horizontalAdvance(self.hero.pause_agent.text())+18))
        self.appearance.refresh()
        for tile in self.map_buttons.buttons():
            tile.setAccessibleName(self.owner.t('ui_map_access', name=tile.map_name))
            tile.setToolTip(tile.accessibleName())
            tile.update()
        if self.selected_map:
            self.view_map(self.selected_map)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.poll.start()

    def hideEvent(self, event):
        self.poll.stop()
        super().hideEvent(event)


def install_mcv_shell(window, *, steam):
    # Some diagnostic fixtures intentionally omit all optional artwork.
    if not (ASSETS/'agents.json').is_file():
        return False
    legacy = window.takeCentralWidget()
    shell = LauncherShell(window, steam, legacy)
    window.mcv_shell = shell
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(shell)
    window.setCentralWidget(area)
    # Apply after reparenting as well, so moved controls shed the old cascade.
    shell.retranslate()
    available = window.screen().availableGeometry()
    window.resize(min(1360, available.width()-40), min(910, available.height()-65))
    return True
