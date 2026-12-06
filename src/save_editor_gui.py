"""PyQt6 editor for the local player-one save."""
from pathlib import Path
import sys
import os
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QLineEdit, QTableWidget, QTableWidgetItem,
                             QHeaderView, QMessageBox, QInputDialog, QGroupBox,
                             QGridLayout, QSpinBox, QCheckBox)
from .save_editor_core import (EditorSession, player_data, service_status,
                               CURRENCY_LABELS, MAX_CURRENCY, currency_balances, INVENTORY_LABELS)
from .editor_close import EditorCloseGuard
from .editor_presentation import EditorPresentation

ROOT = Path(__file__).resolve().parents[1]


class Work(QThread):
    result = pyqtSignal(object, object)
    def __init__(self, callback, parent):
        super().__init__(parent)
        self.callback = callback
    def run(self):
        try:
            self.result.emit(None, self.callback())
        except Exception as error:
            self.result.emit(str(error), None)


class EditorWindow(EditorPresentation, EditorCloseGuard, QMainWindow):
    def __init__(self, root=ROOT):
        super().__init__()
        # Qt's offscreen renderer may not enumerate Windows fonts. Load the
        # installed system font explicitly; no font files are redistributed.
        font_path = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/segoeui.ttf'
        if font_path.is_file() and 'Segoe UI' not in QFontDatabase.families():
            QFontDatabase.addApplicationFont(str(font_path))
        QApplication.instance().setFont(QFont('Segoe UI', 10))
        self.root = Path(root)
        self.session = EditorSession(self.root)
        self.worker = None
        self.profile_loaded = False
        self.setWindowTitle('MCV · Editor de perfil · player-one')
        self.resize(1000, 920)
        content = QWidget(); self.setCentralWidget(content)
        layout = QVBoxLayout(content); layout.setContentsMargins(24, 22, 24, 22); layout.setSpacing(14)
        title = QLabel('Agentes, inventario y monedas para tus partidas locales')
        title.setStyleSheet('font-size:24px; font-weight:600; color:#57d7cd;')
        layout.addWidget(title)
        note = QLabel('Perfil: player-one. Cada guardado crea una copia completa que puedes restaurar.\nCierra el juego y detén los servicios antes de editar.')
        note.setWordWrap(True); layout.addWidget(note)
        self.stats = QLabel(self.t('loading')); layout.addWidget(self.stats)
        self.load_notice = QLabel(self.t('ed_reading'))
        self.load_notice.setWordWrap(True)
        self.load_notice.setStyleSheet('color:#ffd28a; font-weight:600;')
        layout.addWidget(self.load_notice)
        self.currency_group = QGroupBox('Monedas · introduce el saldo total que quieres guardar')
        currency_layout = QGridLayout(self.currency_group)
        self.currency_inputs = {}
        for index, (key, label) in enumerate(CURRENCY_LABELS.items()):
            spin = QSpinBox()
            spin.setRange(0, MAX_CURRENCY)
            spin.setGroupSeparatorShown(True)
            spin.setKeyboardTracking(False)
            spin.setToolTip(f'{key} · saldo total entre 0 y {MAX_CURRENCY:,}')
            spin.valueChanged.connect(self.update_preview)
            row, column = divmod(index, 3)
            currency_layout.addWidget(QLabel(label), row * 2, column)
            currency_layout.addWidget(spin, row * 2 + 1, column)
            self.currency_inputs[key] = spin
        self.currency_group.setEnabled(False)
        self.currency_group.hide()
        layout.addWidget(self.currency_group)
        self.inventory_group = QGroupBox('Desbloquear inventario instalado · se aplica al guardar')
        inventory_layout = QGridLayout(self.inventory_group)
        self.inventory_checks = {}
        for index, (key, label) in enumerate(INVENTORY_LABELS.items()):
            check = QCheckBox('Todas las ' + label.lower() if key in ('Skins', 'Weapons', 'Accessories') else 'Todos los camuflajes')
            check.toggled.connect(self.update_preview)
            inventory_layout.addWidget(check, 0, index)
            self.inventory_checks[key] = check
        self.inventory_all_button = QPushButton('Marcar todo el inventario')
        self.inventory_all_button.clicked.connect(lambda: self.mark_inventory(True))
        self.inventory_clear_button = QPushButton('Quitar marcas')
        self.inventory_clear_button.clicked.connect(lambda: self.mark_inventory(False))
        inventory_layout.addWidget(self.inventory_all_button, 1, 0, 1, 2)
        inventory_layout.addWidget(self.inventory_clear_button, 1, 2, 1, 2)
        self.inventory_note = QLabel('Para todos los agentes del perfil. Conserva lo que llevas equipado y los fragmentos.')
        self.inventory_note.setWordWrap(True)
        inventory_layout.addWidget(self.inventory_note, 2, 0, 1, 4)
        self.inventory_group.hide()
        self.inventory_available = False
        layout.addWidget(self.inventory_group)
        tools = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText('Buscar agente…')
        self.search.textChanged.connect(self.filter_rows); tools.addWidget(self.search)
        self.all_button = QPushButton('Desbloquear todos los agentes'); self.all_button.clicked.connect(self.unlock_all)
        tools.addWidget(self.all_button); layout.addLayout(tools)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Disponible', 'Agente', 'Nivel actual', 'ID'])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self.update_preview)
        self.table.hide()
        layout.addWidget(self.table)
        self.preview = QLabel(''); layout.addWidget(self.preview)
        buttons = QHBoxLayout()
        self.stop_button = QPushButton('Detener servicios y cargar')
        self.stop_button.clicked.connect(self.stop_and_load)
        self.reload_button = QPushButton('Recargar'); self.reload_button.clicked.connect(self.reload)
        self.save_button = QPushButton('Guardar cambios'); self.save_button.clicked.connect(self.save)
        self.restore_button = QPushButton('Restaurar una copia'); self.restore_button.clicked.connect(self.restore)
        for button in [self.stop_button, self.reload_button, self.restore_button, self.save_button]: buttons.addWidget(button)
        layout.addLayout(buttons)
        self.status = QLabel(''); self.status.setWordWrap(True); self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.setStyleSheet('''QWidget {background:#122126; color:#e3eeee; font:12px "Segoe UI";}
            QTableWidget {background:#172a30; alternate-background-color:#1b3037; gridline-color:#31464c;}
            QHeaderView::section {background:#234049; padding:8px; border:0; font-weight:600;}
            QPushButton {background:#27515a; padding:11px; border:1px solid #41646b; border-radius:5px;}
            QPushButton:hover {background:#356c75;} QPushButton:disabled {color:#74898e;}
            QLineEdit, QSpinBox {padding:10px; background:#1d353c; border:1px solid #41646b; border-radius:5px;}
            QGroupBox {border:1px solid #41646b; border-radius:5px; margin-top:12px; padding:14px;}
            QGroupBox::title {subcontrol-origin:margin; left:12px;}''')
        self.setup_presentation()
        self.reload()

    def perform(self, action, done, loading=False):
        if self.worker and self.worker.isRunning(): return
        if loading:
            self.profile_loaded = False
            self.load_notice.setText(self.t('ed_reading'))
            self.load_notice.show()
        for button in [self.stop_button, self.reload_button, self.restore_button, self.save_button, self.all_button]: button.setEnabled(False)
        self.currency_group.setEnabled(False)
        self.inventory_group.setEnabled(False)
        self.table.setEnabled(False)
        self.status.setText(self.t('ed_checking'))
        self.worker = Work(action, self)
        def completed(error, result):
            for button in [self.stop_button, self.reload_button, self.restore_button]: button.setEnabled(True)
            if error:
                self.status.setText(error)
                if loading:
                    self.stats.setText(self.t('ed_not_loaded'))
                    self.load_notice.setText(self.t('ed_load_error',error=error)
                                             + self.t('ed_stop_hint'))
                    self.currency_group.hide()
                    self.inventory_group.hide()
                    self.table.hide()
                    self.preview.clear()
            else:
                done(result)
            loaded = self.profile_loaded and self.session.document is not None
            self.currency_group.setEnabled(loaded)
            self.inventory_group.setEnabled(loaded and self.inventory_available)
            self.table.setEnabled(loaded)
            self.save_button.setEnabled(loaded); self.all_button.setEnabled(loaded)
            self.finish_pending_close(error)
        self.worker.result.connect(completed)
        self.worker.start()

    def populate(self, _=None):
        player = player_data(self.session.document)
        balances = currency_balances(player)
        for key, spin in self.currency_inputs.items():
            spin.blockSignals(True)
            spin.setValue(balances[key])
            spin.blockSignals(False)
        mercs = {merc['Id']: merc for merc in player['Mercs']}
        rows = [(key, data) for key, data in self.session.catalog.items() if key in mercs]
        self.table.blockSignals(True); self.table.setRowCount(len(rows))
        for row, (key, data) in enumerate(rows):
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            check.setCheckState(Qt.CheckState.Unchecked if mercs[key]['Locked'] else Qt.CheckState.Checked)
            self.table.setItem(row, 0, check)
            for col, text in enumerate([data['name'], str(mercs[key].get('Level', 1)), key], 1):
                item = QTableWidgetItem(text); item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        self.profile_loaded = True
        try:
            self.session.inventory_catalog()
            self.inventory_available = True
            self.inventory_note.setText(self.t('ed_inventory_note'))
        except (OSError, ValueError) as error:
            self.inventory_available = False
            self.inventory_note.setText(self.t('ed_inventory_error',error=str(error)))
        for check in self.inventory_checks.values():
            check.blockSignals(True); check.setChecked(False); check.blockSignals(False)
        self.inventory_group.show()
        self.inventory_group.setEnabled(self.inventory_available)
        self.load_notice.hide()
        self.currency_group.show()
        self.table.show()
        self.stats.setText(self.t('ed_stats',matches=player.get('AllTimePVPMatches',0),wins=player.get('AllTimeOfflineVictories',0),agents=len(rows)))
        self.status.setText(self.t('ed_initial_backup',path=str(self.session.initial_backup)))
        self.update_preview(); self.filter_rows()

    def availability(self):
        return {self.table.item(row, 3).text(): self.table.item(row, 0).checkState() == Qt.CheckState.Checked for row in range(self.table.rowCount())}

    def update_preview(self, _=None):
        if not self.profile_loaded or self.session.document is None: return
        original = {merc['Id']: not merc['Locked'] for merc in player_data(self.session.document)['Mercs']}
        choices = self.availability()
        changes = sum(value != original[key] for key, value in choices.items())
        balances = currency_balances(player_data(self.session.document))
        currency_changes = [f'{self.currency_label(key)}: {balances[key]:,} → {spin.value():,}'
                            for key, spin in self.currency_inputs.items() if spin.value() != balances[key]]
        inventory = self.inventory_choices()
        try:
            counts = self.session.inventory_preview(inventory) if inventory else {}
            inventory_text = ' · '.join(f'{self.inventory_label(key)}: +{counts[key]}' for key in INVENTORY_LABELS if key in counts)
        except (OSError, ValueError) as error:
            counts, inventory_text = {}, str(error)
        self.preview.setText(self.t('ed_preview',agents=sum(choices.values()),changes=changes+len(currency_changes)+sum(counts.values()))
                             + ('\n' + ' · '.join(currency_changes) if currency_changes else '')
                             + ('\n' + inventory_text if inventory_text else ''))
        self.preview.setWordWrap(True)

    def filter_rows(self, _=None):
        query = self.search.text().strip().lower()
        for row in range(self.table.rowCount()):
            text = self.table.item(row, 1).text().lower() + ' ' + self.table.item(row, 3).text()
            self.table.setRowHidden(row, query not in text)

    def unlock_all(self):
        for row in range(self.table.rowCount()): self.table.item(row, 0).setCheckState(Qt.CheckState.Checked)

    def mark_inventory(self, checked):
        if not self.profile_loaded or not self.inventory_available:
            return
        for check in self.inventory_checks.values():
            check.setChecked(checked)

    def inventory_choices(self):
        return {key for key, check in self.inventory_checks.items() if check.isChecked()} if self.inventory_available else set()

    def has_pending_changes(self):
        if not self.profile_loaded or self.session.document is None:
            return False
        player = player_data(self.session.document)
        original = {merc['Id']: not merc['Locked'] for merc in player['Mercs']}
        balances = currency_balances(player)
        return (any(value != original[key] for key, value in self.availability().items())
                or any(spin.value() != balances[key] for key, spin in self.currency_inputs.items())
                or bool(self.inventory_choices()))

    def reload(self): self.perform(self.session.load, self.populate, loading=True)

    def stop_and_load(self):
        def action():
            service_status(self.root, 'StopServices')
            return self.session.load()
        self.perform(action, self.populate, loading=True)

    def save(self):
        choices = self.availability()
        for spin in self.currency_inputs.values():
            spin.interpretText()
        currencies = {key: spin.value() for key, spin in self.currency_inputs.items()}
        inventory = self.inventory_choices()
        def done(backup):
            self.populate()
            self.status.setText(self.t('ed_no_changes') if backup is None else self.t('ed_saved',path=str(backup)) + self.t('ed_play_hint'))
        self.perform(lambda: self.session.save_changes(choices, currencies, inventory), done)

    def restore(self):
        copies = self.session.list_backups()
        if not copies:
            self.status.setText(self.t('ed_no_backups')); return
        name, accepted = QInputDialog.getItem(self, self.t('ed_restore_title',name='player-one'), self.t('ed_backup_prompt'), copies, 0, False)
        if not accepted: return
        decision = QMessageBox.question(self, self.t('ed_restore'), self.t('ed_restore_confirm',backup=name))
        if decision != QMessageBox.StandardButton.Yes: return
        def done(backup):
            self.populate(); self.status.setText(self.t('ed_restored',path=str(backup)))
        self.perform(lambda: self.session.restore(name), done)

def main():
    app = QApplication(sys.argv)
    try:
        window = EditorWindow()
    except Exception as error:
        QMessageBox.critical(None, 'Editor de perfil', str(error)); return 1
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
