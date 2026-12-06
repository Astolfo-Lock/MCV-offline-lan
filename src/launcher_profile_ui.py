"""Shared PyQt6 language selector and explicit profile actions."""
import os
from pathlib import Path
from PyQt6.QtCore import QProcess, Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton
from .launcher_i18n import LANGUAGES, LauncherLanguage
from .launcher_profile_actions import ProfileActionError
from .profile_maintenance import MaintenanceBusy
from .lan_profiles import LanError
from .window_fit import responsive_row
from .editor_close import commit_editor_fields


class ProfileTools:
    def setup_language(self):
        for filename in ('segoeui.ttf', 'Nirmala.ttf', 'Nirmala.ttc'):
            font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / filename
            if font.is_file():
                QFontDatabase.addApplicationFont(str(font))
        self.language = LauncherLanguage(self.root)
        self.text_bindings = []
        self.feedback_text = None
        self.state_text = None

    def t(self, key, **values):
        return self.language.text(key, **values)

    def bind_text(self, widget, key, setter='setText', **values):
        self.text_bindings.append((widget, key, setter, values))
        getattr(widget, setter)(self.t(key, **values))
        return widget

    def set_feedback(self, key, **values):
        self.feedback_text = (key, values)
        self.feedback.setText(self.t(key, **values))

    def set_state(self, key, **values):
        self.state_text = (key, values)
        self.state.setText(self.t(key, **values))

    def show_error(self, error):
        if isinstance(error, LanError):
            self.set_feedback(error.code, **error.values)
        elif isinstance(error, ProfileActionError):
            self.set_feedback(error.code)
        elif isinstance(error, MaintenanceBusy):
            self.set_feedback('profile_busy')
        else:
            self.set_feedback('operation_error', error=str(error))

    def add_language_selector(self, layout):
        row = QHBoxLayout()
        row.addWidget(self.bind_text(QLabel(), 'language'))
        self.language_combo = QComboBox()
        for code, label in LANGUAGES.items():
            self.language_combo.addItem(label, code)
        self.language_combo.setCurrentIndex(self.language_combo.findData(self.language.code))
        self.language_combo.setToolTip(self.t('language_note'))
        self.language_combo.currentIndexChanged.connect(self.language_changed)
        row.addWidget(self.language_combo)
        row.addStretch()
        layout.addLayout(row)

    def language_changed(self):
        code = self.language_combo.currentData()
        try:
            self.language.select(code)
        except (ValueError, OSError) as error:
            self.language_combo.blockSignals(True)
            self.language_combo.setCurrentIndex(self.language_combo.findData(self.language.code))
            self.language_combo.blockSignals(False)
            self.show_error(error)
            return
        for widget, key, setter, values in self.text_bindings:
            getattr(widget, setter)(self.t(key, **values))
        self.language_combo.setToolTip(self.t('language_note'))
        if self.feedback_text:
            self.set_feedback(self.feedback_text[0], **self.feedback_text[1])
        if self.state_text:
            self.set_state(self.state_text[0], **self.state_text[1])
        self.retranslate_extra()
        self.refresh_profile()
        if hasattr(self, 'mcv_shell'):
            self.mcv_shell.retranslate()

    def add_profile_actions(self, layout, store, steam=False):
        self.profile_store = store
        self.steam_profile = steam
        row = QHBoxLayout()
        responsive_row(self, row)
        self.rename_button = self.bind_text(QPushButton(), 'rename')
        self.delete_button = self.bind_text(QPushButton(), 'delete')
        self.create_button = self.bind_text(QPushButton(), 'create')
        self.rename_button.clicked.connect(self.rename_current_profile)
        self.delete_button.clicked.connect(self.delete_current_profile)
        self.create_button.clicked.connect(self.create_profile)
        for button in (self.rename_button, self.delete_button, self.create_button):
            row.addWidget(button)
        layout.addLayout(row)

    def update_profile_actions(self, profile, busy):
        joining = self.joining_remote_profile()
        busy = busy or joining
        self.rename_button.setEnabled(profile is not None and not busy)
        self.delete_button.setEnabled(profile is not None and not busy)
        self.create_button.setEnabled(profile is None and not busy)
        for button in (self.rename_button, self.delete_button, self.create_button):
            button.setToolTip(self.t('lan_manage_local') if joining else '')

    def joining_remote_profile(self):
        panel = getattr(self, 'client_panel', None) or getattr(self, 'lan', None)
        return bool(panel is not None and panel.joining)

    def allow_local_profile_action(self):
        if self.joining_remote_profile():
            self.set_feedback('lan_manage_local')
            return False
        return True

    def render_profile_summary(self, panel):
        if not panel.joining:
            if self.profile is not None:
                self.profile_name.setText(self.t('profile', name=self.profile.name, level=self.profile.level,
                                                 agents=self.profile.unlocked_agents))
                self.profile_path.setText(self.t('save_path', path=str(self.profile.save_path)))
            return
        if panel.summary:
            value = panel.summary
            self.profile_name.setText(self.t('profile_remote', name=value['name'], level=value['level'], agents=value['agents']))
            self.profile_path.setText(self.t('lan_profile_source', host=value['host'], account=value['account']))
        else:
            self.profile_name.setText(self.t('lan_profile_pending'))
            self.profile_path.setText(self.t('lan_profile_pending_note'))

    def editor_is_busy(self):
        if self.editor is None:
            return False
        if self.editor.worker is not None and self.editor.worker.isRunning():
            self.set_feedback('editor_wait')
            return True
        commit_editor_fields(self.editor)
        if self.editor.has_pending_changes() and not self.editor.close():
            self.set_feedback('editor_wait' if self.editor.worker and self.editor.worker.isRunning() else 'editor_pending')
            return True
        return False

    def prepare_profile_action(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.set_feedback('profile_busy')
            return False
        if self.editor_is_busy():
            return False
        if self.editor is not None:
            if not self.editor.close():
                return False
            self.editor = None
        return True

    def rename_current_profile(self):
        if not self.allow_local_profile_action() or not self.profile or not self.prepare_profile_action():
            return
        expected = self.profile
        dialog = QInputDialog(self)
        dialog.setWindowTitle(self.t('rename'))
        dialog.setLabelText(self.t('rename_prompt'))
        dialog.setTextValue(expected.name)
        dialog.setOkButtonText(self.t('save'))
        dialog.setCancelButtonText(self.t('cancel'))
        if not dialog.exec():
            return
        try:
            current = self.profile_store.rename(expected, dialog.textValue())
            self.set_feedback('renamed', name=current.name)
        except (ValueError, OSError, RuntimeError) as error:
            self.show_error(error)
        self.refresh_profile()

    def delete_current_profile(self):
        if not self.allow_local_profile_action() or not self.profile or not self.prepare_profile_action():
            return
        expected = self.profile
        dialog = QMessageBox(self)
        dialog.setWindowTitle(self.t('delete_title'))
        dialog.setIcon(QMessageBox.Icon.Warning)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        text = self.t('delete_prompt', name=expected.name)
        if self.steam_profile:
            text += '\n' + self.t('steam_identity_note')
        dialog.setText(text)
        remove = dialog.addButton(self.t('delete'), QMessageBox.ButtonRole.DestructiveRole)
        cancel = dialog.addButton(self.t('cancel'), QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        if dialog.clickedButton() != remove:
            return
        try:
            destination = self.profile_store.delete(expected)
            self.set_feedback('deleted', path=str(destination))
        except (ValueError, OSError, RuntimeError) as error:
            self.show_error(error)
        self.refresh_profile()

    def create_profile(self):
        if not self.allow_local_profile_action() or not self.prepare_profile_action():
            return
        try:
            profile = self.profile_store.create()
            self.set_feedback('created', name=profile.name)
        except (ValueError, OSError, RuntimeError) as error:
            self.show_error(error)
        self.refresh_profile()
