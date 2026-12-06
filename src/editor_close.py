"""Resolve unsaved editor changes before hiding a persistent Qt window."""
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import QMessageBox
from .launcher_i18n import LauncherLanguage


def commit_editor_fields(editor):
    # A spin box with keyboard tracking disabled may still contain typed text.
    for spin in editor.currency_inputs.values():
        spin.interpretText()


class EditorCloseGuard:
    def closeEvent(self, event):
        language = LauncherLanguage(self.root)
        if self.worker and self.worker.isRunning():
            event.ignore()
            self.status.setText(language.text('editor_wait'))
            return
        commit_editor_fields(self)
        if not self.has_pending_changes():
            event.accept()
            return
        event.ignore()
        dialog = QMessageBox(self)
        dialog.setWindowTitle(language.text('editor_close_title'))
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setText(language.text('editor_close_prompt'))
        save = dialog.addButton(language.text('save'), QMessageBox.ButtonRole.AcceptRole)
        discard = dialog.addButton(language.text('discard'), QMessageBox.ButtonRole.DestructiveRole)
        cancel = dialog.addButton(language.text('cancel'), QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.setEscapeButton(cancel)
        dialog.exec()
        if dialog.clickedButton() == discard:
            # Reset the hidden window as well as accepting its close; otherwise
            # the launcher later sees stale choices and resurrects this editor.
            self.populate()
            event.accept()
        elif dialog.clickedButton() == save:
            self._close_after_save = True
            self.save()

    def finish_pending_close(self, error):
        if not getattr(self, '_close_after_save', False):
            return
        if error:
            self._close_after_save = False
            return
        def close_when_finished():
            if self.worker and self.worker.isRunning():
                QTimer.singleShot(20, close_when_finished)
                return
            self._close_after_save = False
            if not self.has_pending_changes():
                self.close()
        QTimer.singleShot(0, close_when_finished)
