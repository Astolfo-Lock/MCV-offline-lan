"""Translate and theme editor widgets without reloading or discarding edits."""
from PyQt6.QtWidgets import QLabel, QPushButton, QGroupBox
from .launcher_i18n import LauncherLanguage
from .launcher_appearance import theme_window
from .save_editor_core import CURRENCY_LABELS, player_data

STATIC = {
 'Agentes, inventario y monedas para tus partidas locales':'ed_title',
 'Monedas · introduce el saldo total que quieres guardar':'ed_currency',
 'Desbloquear inventario instalado · se aplica al guardar':'ed_inventory',
 'Para todos los agentes del perfil. Conserva lo que llevas equipado y los fragmentos.':'ed_inventory_note',
 'Marcar todo el inventario':'ed_all_inventory','Quitar marcas':'ed_clear_inventory',
 'Desbloquear todos los agentes':'ed_unlock_agents','Detener servicios y cargar':'ed_stop_load',
 'Recargar':'ed_reload','Guardar cambios':'ed_save','Restaurar una copia':'ed_restore',
 'Cargando perfil…':'loading','Leyendo el perfil guardado…':'ed_reading',
}


class EditorPresentation:
    def t(self,key,**values):return LauncherLanguage(self.root).text(key,**values)

    def currency_label(self,key):return self.t('currency_'+key)

    def inventory_label(self,key):
        return self.t({'Skins':'ed_skins','Weapons':'ed_weapons','Camos':'ed_camos','Accessories':'ed_accessories'}[key])

    def setup_presentation(self):
        self._editor_bindings=[]
        for widget in self.findChildren((QLabel)) + self.findChildren(QPushButton) + self.findChildren(QGroupBox):
            if widget in (self.stats,self.load_notice):continue
            setter='setTitle' if isinstance(widget,QGroupBox) else 'setText'
            value=widget.title() if isinstance(widget,QGroupBox) else widget.text()
            key=STATIC.get(value)
            if key:
                self._editor_bindings.append((widget,key,setter))
                if key=='ed_title':widget.setObjectName('dialogTitle');widget.setStyleSheet('')
            elif isinstance(widget,QLabel) and value.startswith('Perfil: '):
                self._editor_note=widget
            for currency,name in CURRENCY_LABELS.items():
                if isinstance(widget,QLabel) and value==name:
                    self._editor_bindings.append((widget,'currency_'+currency,setter))
        self.save_button.setObjectName('saveChanges')
        self.retranslate()

    def current_player(self):
        return self.session.player_data() if hasattr(self.session,'player_data') else player_data(self.session.document)

    def retranslate(self):
        if not hasattr(self,'_editor_bindings'):return
        for widget,key,setter in self._editor_bindings:getattr(widget,setter)(self.t(key))
        name=getattr(self,'profile_label','player-one')
        self.setWindowTitle('MCV · '+self.t('editor_named',name=name))
        if hasattr(self,'_editor_note'):self._editor_note.setText(self.t('ed_note',name=name))
        self.search.setPlaceholderText(self.t('ed_search'))
        self.table.setHorizontalHeaderLabels([self.t('ed_available'),self.t('ed_agent'),self.t('ed_level'),'ID'])
        for key,widget in self.inventory_checks.items():
            widget.setText(self.t({'Skins':'ed_skins','Weapons':'ed_weapons','Camos':'ed_camos','Accessories':'ed_accessories'}[key]))
        for key,spin in self.currency_inputs.items():
            spin.setToolTip(self.t('ed_balance_hint',currency=self.t('currency_'+key),maximum=f'{spin.maximum():,}'))
        if self.profile_loaded:
            p=self.current_player()
            self.stats.setText(self.t('ed_stats',matches=p.get('AllTimePVPMatches',0),wins=p.get('AllTimeOfflineVictories',0),agents=self.table.rowCount()))
            self.update_preview()
        theme_window(self,self.root)
