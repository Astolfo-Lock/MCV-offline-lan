"""Qt's common file/confirmation controls in the launcher's selected language."""
from PyQt6.QtCore import QTranslator

WORDS={
 'Open':('Abrir','Open','Открыть','खोलें'), 'Save':('Guardar','Save','Сохранить','सहेजें'),
 'Cancel':('Cancelar','Cancel','Отмена','रद्द करें'), 'Close':('Cerrar','Close','Закрыть','बंद करें'),
 'Yes':('Sí','Yes','Да','हाँ'), 'No':('No','No','Нет','नहीं'),
 'Discard':('Descartar','Discard','Не сохранять','छोड़ें'), 'Apply':('Aplicar','Apply','Применить','लागू करें'),
 'OK':('Aceptar','OK','ОК','ठीक है'), 'Reset':('Restablecer','Reset','Сбросить','रीसेट करें'),
 'File name:':('Nombre de archivo:','File name:','Имя файла:','फ़ाइल का नाम:'),
 'Files of type:':('Tipo de archivo:','Files of type:','Тип файлов:','फ़ाइल प्रकार:'),
 'Look in:':('Buscar en:','Look in:','Папка:','यहाँ देखें:'),
 'Save in:':('Guardar en:','Save in:','Сохранить в:','यहाँ सहेजें:'),
 'File':('Archivo','File','Файл','फ़ाइल'), 'Name':('Nombre','Name','Имя','नाम'),
 'Size':('Tamaño','Size','Размер','आकार'), 'Type':('Tipo','Type','Тип','प्रकार'),
 'Date Modified':('Fecha de modificación','Date Modified','Дата изменения','बदलने की तिथि'),
 'Back':('Atrás','Back','Назад','वापस'), 'Forward':('Adelante','Forward','Вперёд','आगे'),
 'Parent Directory':('Carpeta superior','Parent Directory','Родительская папка','ऊपरी फ़ोल्डर'),
 'Create New Folder':('Crear carpeta','Create New Folder','Создать папку','नया फ़ोल्डर बनाएँ'),
 'List View':('Vista de lista','List View','Список','सूची दृश्य'),
 'Detail View':('Vista de detalles','Detail View','Подробности','विस्तृत दृश्य'),
 'All Files (*)':('Todos los archivos (*)','All Files (*)','Все файлы (*)','सभी फ़ाइलें (*)'),
 'Choose':('Elegir','Choose','Выбрать','चुनें'),
}


class LauncherQtTranslator(QTranslator):
    def __init__(self,code,parent=None):
        super().__init__(parent)
        self.index=('es','en','ru','hi').index(code)

    def isEmpty(self):return False

    def translate(self,context,sourceText,disambiguation=None,n=-1):
        if context not in ('QFileDialog','QDialogButtonBox','QMessageBox','QFileSystemModel','QPlatformTheme','QInputDialog'):
            return ''
        key=sourceText.replace('&','')
        return WORDS[key][self.index] if key in WORDS else ''


def install_qt_language(app,code):
    if getattr(app,'_mcv_qt_language',None)==code:return
    previous=getattr(app,'_mcv_qt_translator',None)
    if previous is not None:app.removeTranslator(previous)
    translator=LauncherQtTranslator(code,app)
    app.installTranslator(translator)
    app._mcv_qt_translator=translator
    app._mcv_qt_language=code
