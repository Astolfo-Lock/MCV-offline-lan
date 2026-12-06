"""Launcher text and per-installation language preference; game language is separate."""
import json
import re
from pathlib import Path
from .local_accounts import atomic_json_write

LANGUAGES = {'es': 'Español', 'en': 'English', 'ru': 'Русский', 'hi': 'हिन्दी'}
ORDER = tuple(LANGUAGES)
# Each row has Spanish, English, Russian and Hindi, with identical placeholders.
TEXT = {
    'profile_remote': ('Perfil LAN: {name} · Nivel {level} · {agents} agentes', 'LAN profile: {name} · Level {level} · {agents} agents', 'Профиль LAN: {name} · Уровень {level} · Агенты: {agents}', 'LAN प्रोफ़ाइल: {name} · स्तर {level} · {agents} एजेंट'),
    'lan_profile_source': ('Guardado en el anfitrión: {host}\nCuenta: {account}', 'Saved on host: {host}\nAccount: {account}', 'Сохранение на сервере: {host}\nУчётная запись: {account}', 'होस्ट पर सेव: {host}\nखाता: {account}'),
    'lan_profile_pending': ('Perfil del anfitrión pendiente de conexión', 'Waiting for the host profile', 'Ожидание профиля сервера', 'होस्ट प्रोफ़ाइल की प्रतीक्षा है'),
    'lan_profile_pending_note': ('Con una conexión importada y el host encendido, los datos se consultan automáticamente.', 'With an imported connection and the host running, profile details refresh automatically.', 'Если подключение импортировано и сервер запущен, данные обновляются автоматически.', 'कनेक्शन आयात होने और होस्ट चालू होने पर प्रोफ़ाइल अपने आप अपडेट होती है।'),
    'lan_manage_local': ('Para gestionar el guardado local, selecciona Este PC. El progreso LAN pertenece al anfitrión.', 'Select This PC to manage the local save. LAN progress belongs to the host.', 'Для управления локальным сохранением выберите «Этот ПК». Прогресс LAN хранится на сервере.', 'स्थानीय सेव बदलने के लिए यह कंप्यूटर चुनें। LAN की प्रगति होस्ट पर रहती है।'),
    'lan_export_local': ('Exportar perfil local para LAN', 'Export local profile for LAN', 'Экспорт локального профиля для LAN', 'LAN के लिए स्थानीय प्रोफ़ाइल निर्यात करें'),
    'lan_stats': ('XP: {xp} · Agentes: {agents} · Skins: {skins}', 'XP: {xp} · Agents: {agents} · Skins: {skins}', 'Опыт: {xp} · Агенты: {agents} · Облики: {skins}', 'XP: {xp} · एजेंट: {agents} · स्किन: {skins}'),
    'currency_Credits': ('Créditos', 'Credits', 'Кредиты', 'क्रेडिट'),
    'currency_HardCurrency': ('Gemas', 'Gems', 'Кристаллы', 'रत्न'),
    'currency_VersusCoins': ('Monedas Versus', 'Versus coins', 'Монеты Versus', 'Versus सिक्के'),
    'currency_UpgradeTokens': ('Fichas de mejora', 'Upgrade tokens', 'Жетоны улучшения', 'अपग्रेड टोकन'),
    'currency_SeasonTickets': ('Tickets de temporada', 'Season tickets', 'Сезонные билеты', 'सीज़न टिकट'),
    'lan_registered_existing': ('{name} ya estaba registrado. Se conservó su progreso actual en el anfitrión. Para aplicar cambios del .mcvplayer usa Actualizar jugador LAN. Conexión: {path}', '{name} was already registered. The current host progress was preserved. To apply changes from the .mcvplayer, use Update LAN player. Connection: {path}', '{name} уже зарегистрирован. Текущий прогресс на сервере сохранён. Для применения изменений из .mcvplayer используйте обновление игрока LAN. Подключение: {path}', '{name} पहले से पंजीकृत है। होस्ट की वर्तमान प्रगति सुरक्षित रखी गई है। .mcvplayer के बदलाव लागू करने के लिए LAN खिलाड़ी अपडेट करें का उपयोग करें। कनेक्शन: {path}'),
    'lan_update': ('Actualizar jugador LAN', 'Update LAN player', 'Обновить игрока LAN', 'LAN खिलाड़ी अपडेट करें'),
    'lan_update_prompt': ('¿Reemplazar el guardado de {account} en este anfitrión por el archivo seleccionado? Se conservará una copia completa del guardado anterior. El progreso se reemplaza, no se combina.', 'Replace the save for {account} on this host with the selected file? A full backup of the previous save will be kept. Progress is replaced, not merged.', 'Заменить сохранение {account} на этом сервере выбранным файлом? Полная копия предыдущего сохранения будет сохранена. Прогресс заменяется, а не объединяется.', 'इस होस्ट पर {account} का सेव चुनी गई फ़ाइल से बदलें? पुराने सेव का पूरा बैकअप रखा जाएगा। प्रगति बदली जाएगी, मिलाई नहीं जाएगी।'),
    'lan_update_summary': ('{name} · XP: {xp} · Agentes: {agents} · Skins: {skins}', '{name} · XP: {xp} · Agents: {agents} · Skins: {skins}', '{name} · Опыт: {xp} · Агенты: {agents} · Облики: {skins}', '{name} · XP: {xp} · एजेंट: {agents} · स्किन: {skins}'),
    'lan_update_comparison': ('Actual en el anfitrión:\n{before}\n\nArchivo seleccionado:\n{after}', 'Currently on this host:\n{before}\n\nSelected file:\n{after}', 'Сейчас на сервере:\n{before}\n\nВыбранный файл:\n{after}', 'होस्ट पर वर्तमान सेव:\n{before}\n\nचुनी गई फ़ाइल:\n{after}'),
    'lan_updated': ('Perfil {name} actualizado en el anfitrión. Copia anterior: {path}. Vuelve a abrir el juego del invitado conectado por LAN.', 'Profile {name} updated on the host. Previous save: {path}. Reopen the guest game connected over LAN.', 'Профиль {name} обновлён на сервере. Предыдущее сохранение: {path}. Заново откройте игру гостя с подключением по LAN.', 'होस्ट पर {name} की प्रोफ़ाइल अपडेट हुई। पुराना सेव: {path}। LAN से जुड़े अतिथि का गेम दोबारा खोलें।'),
    'lan_update_cancelled': ('Actualización cancelada. Se conservó el guardado del anfitrión.', 'Update cancelled. The host save was preserved.', 'Обновление отменено. Сохранение сервера не изменено.', 'अपडेट रद्द किया गया। होस्ट का सेव सुरक्षित है।'),
    'lan_not_registered': ('Esta cuenta todavía no está registrada en este anfitrión. Usa Registrar jugador LAN primero.', 'This account is not registered on this host yet. Use Register LAN player first.', 'Эта учётная запись ещё не добавлена на сервер. Сначала добавьте игрока LAN.', 'यह खाता अभी इस होस्ट पर पंजीकृत नहीं है। पहले LAN खिलाड़ी जोड़ें का उपयोग करें।'),
    'editor_close_title': ('Cerrar editor', 'Close editor', 'Закрыть редактор', 'संपादक बंद करें'),
    'editor_close_prompt': ('Hay cambios sin guardar. ¿Quieres guardarlos antes de cerrar?', 'You have unsaved changes. Save them before closing?', 'Есть несохранённые изменения. Сохранить их перед закрытием?', 'कुछ बदलाव सहेजे नहीं गए हैं। बंद करने से पहले सहेजें?'),
    'discard': ('Descartar cambios', 'Discard changes', 'Не сохранять', 'बदलाव छोड़ें'),
    'language': ('Idioma', 'Language', 'Язык', 'भाषा'),
    'language_note': ('Idioma del launcher; el juego conserva su propia configuración.', 'Launcher language; the game keeps its own settings.', 'Язык лаунчера; язык игры настраивается отдельно.', 'यह भाषा लॉन्चर के लिए है; गेम की भाषा अलग से चुनी जाती है।'),
    'title_steam': ('MCV · Launcher · Steam', 'MCV · Launcher · Steam', 'MCV · Лаунчер · Steam', 'MCV · लॉन्चर · Steam'),
    'title_standalone': ('MCV · Launcher · Sin Steam', 'MCV · Launcher · Without Steam', 'MCV · Лаунчер · Без Steam', 'MCV · लॉन्चर · Steam के बिना'),
    'note_steam': ('Elige qué quieres abrir. Steam debe tener tu sesión iniciada.', 'Choose what to open. Sign in to Steam first.', 'Выберите действие. Сначала войдите в Steam.', 'चुनें कि क्या खोलना है। पहले Steam में साइन इन करें।'),
    'note_standalone': ('Versión sin Steam · servidor en este PC', 'Without Steam · server on this PC', 'Без Steam · сервер на этом ПК', 'Steam के बिना · सर्वर इस कंप्यूटर पर'),
    'profile': ('Perfil: {name} · Nivel {level} · {agents} agentes', 'Profile: {name} · Level {level} · {agents} agents', 'Профиль: {name} · Уровень {level} · Агенты: {agents}', 'प्रोफ़ाइल: {name} · स्तर {level} · {agents} एजेंट'),
    'save_path': ('Guardado del jugador:\n{path}', 'Player save:\n{path}', 'Сохранение игрока:\n{path}', 'खिलाड़ी की सेव फ़ाइल:\n{path}'),
    'profile_missing': ('Sin perfil local. Puedes crear uno nuevo.', 'No local profile. You can create a new one.', 'Локального профиля нет. Можно создать новый.', 'कोई स्थानीय प्रोफ़ाइल नहीं है। नई प्रोफ़ाइल बना सकते हैं।'),
    'profile_invalid': ('No se pudo leer el perfil. Revisa los archivos antes de continuar.', 'Could not read the profile. Check its files before continuing.', 'Не удалось прочитать профиль. Проверьте файлы.', 'प्रोफ़ाइल पढ़ी नहीं जा सकी। आगे बढ़ने से पहले फ़ाइलें जाँचें।'),
    'rename': ('Cambiar nombre', 'Rename profile', 'Изменить имя', 'नाम बदलें'),
    'delete': ('Eliminar perfil', 'Delete profile', 'Удалить профиль', 'प्रोफ़ाइल हटाएँ'),
    'create': ('Crear perfil nuevo', 'Create new profile', 'Создать профиль', 'नई प्रोफ़ाइल बनाएँ'),
    'rename_prompt': ('Nuevo nombre (2 a 32 caracteres):', 'New name (2–32 characters):', 'Новое имя (2–32 символа):', 'नया नाम (2–32 अक्षर):'),
    'delete_title': ('Eliminar perfil', 'Delete profile', 'Удаление профиля', 'प्रोफ़ाइल हटाएँ'),
    'delete_prompt': ('¿Eliminar el perfil «{name}» y su progreso local?\nSe conservará una copia recuperable en research/backups/deleted-profiles.\nLos demás jugadores no se modifican.', 'Delete profile “{name}” and its local progress?\nA recoverable copy will be kept in research/backups/deleted-profiles.\nOther players are unchanged.', 'Удалить профиль «{name}» и его локальный прогресс?\nКопия для восстановления останется в research/backups/deleted-profiles.\nДругие игроки не затрагиваются.', '«{name}» प्रोफ़ाइल और उसकी स्थानीय प्रगति हटाएँ?\nवापस पाने के लिए एक प्रति research/backups/deleted-profiles में रहेगी।\nदूसरे खिलाड़ियों में बदलाव नहीं होगा।'),
    'steam_identity_note': ('Tu cuenta y sesión de Steam se conservan.', 'Your Steam account and session are preserved.', 'Аккаунт и сеанс Steam сохранятся.', 'आपका Steam खाता और सत्र सुरक्षित रहेगा।'),
    'cancel': ('Cancelar', 'Cancel', 'Отмена', 'रद्द करें'),
    'save': ('Guardar', 'Save', 'Сохранить', 'सहेजें'),
    'renamed': ('Nombre cambiado a {name}. El progreso se conservó.', 'Renamed to {name}. Progress was preserved.', 'Имя изменено на {name}. Прогресс сохранён.', 'नाम बदलकर {name} किया गया। प्रगति सुरक्षित है।'),
    'deleted': ('Perfil eliminado. Copia recuperable: {path}', 'Profile deleted. Recoverable copy: {path}', 'Профиль удалён. Копия для восстановления: {path}', 'प्रोफ़ाइल हटाई गई। वापस पाने के लिए प्रति: {path}'),
    'created': ('Perfil {name} creado.', 'Profile {name} created.', 'Профиль {name} создан.', '{name} प्रोफ़ाइल बनाई गई।'),
    'invalid_name': ('Usa de 2 a 32 caracteres visibles para el nombre.', 'Use 2–32 visible characters for the name.', 'Введите имя из 2–32 видимых символов.', 'नाम में 2–32 दिखाई देने वाले अक्षर इस्तेमाल करें।'),
    'profile_changed': ('El perfil cambió. Recárgalo antes de intentarlo otra vez.', 'The profile changed. Reload it before trying again.', 'Профиль изменился. Обновите его и повторите попытку.', 'प्रोफ़ाइल बदल गई है। फिर कोशिश करने से पहले दोबारा लोड करें।'),
    'profile_busy': ('Cierra el juego, detén el servidor y termina las operaciones del editor primero.', 'Close the game, stop the server and finish editor operations first.', 'Сначала закройте игру, остановите сервер и завершите работу редактора.', 'पहले गेम बंद करें, सर्वर रोकें और संपादक का काम पूरा करें।'),
    'unsafe_path': ('La ruta del perfil no es válida. No se modificó.', 'The profile path is invalid. Nothing was changed.', 'Недопустимый путь профиля. Изменений нет.', 'प्रोफ़ाइल का पथ मान्य नहीं है। कोई बदलाव नहीं हुआ।'),
    'backup_failed': ('No se pudo verificar la copia de seguridad. No se modificó el perfil.', 'Could not verify the backup. The profile was not changed.', 'Не удалось проверить копию. Профиль не изменён.', 'बैकअप की जाँच नहीं हो सकी। प्रोफ़ाइल नहीं बदली गई।'),
    'operation_error': ('No se pudo completar la operación. Detalle: {error}', 'Could not complete the operation. Details: {error}', 'Не удалось выполнить действие. Подробности: {error}', 'कार्रवाई पूरी नहीं हो सकी। विवरण: {error}'),
    'editor_wait': ('Espera a que termine la operación del editor.', 'Wait for the editor operation to finish.', 'Дождитесь завершения операции редактора.', 'संपादक का काम पूरा होने तक प्रतीक्षा करें।'),
    'editor_pending': ('Guarda los cambios del editor o pulsa Recargar antes de continuar.', 'Save editor changes or press Reload before continuing.', 'Сохраните изменения редактора или нажмите «Обновить».', 'आगे बढ़ने से पहले संपादक के बदलाव सहेजें या दोबारा लोड करें।'),
    'editor': ('Editor de perfil', 'Profile editor', 'Редактор профиля', 'प्रोफ़ाइल संपादक'),
    'editor_named': ('Editor de perfil · {name}', 'Profile editor · {name}', 'Редактор профиля · {name}', 'प्रोफ़ाइल संपादक · {name}'),
    'folder': ('Abrir carpeta del perfil', 'Open profile folder', 'Открыть папку профиля', 'प्रोफ़ाइल फ़ोल्डर खोलें'),
    'rotation': ('Rotación manual · mapas', 'Map rotation', 'Ротация карт', 'मैप क्रम'),
    'Server': ('Abrir servidor', 'Start server', 'Запустить сервер', 'सर्वर शुरू करें'),
    'Play': ('Abrir servidor y jugar', 'Start server and play', 'Запустить сервер и игру', 'सर्वर और गेम शुरू करें'),
    'PlayStandalone': ('Abrir servidor y menú', 'Start server and menu', 'Запустить сервер и меню', 'सर्वर और मेन्यू खोलें'),
    'Stop': ('Detener servidor', 'Stop server', 'Остановить сервер', 'सर्वर रोकें'),
    'Menu': ('Abrir menú', 'Open menu', 'Открыть меню', 'मेन्यू खोलें'),
    'desc_Server': ('Enciende el servidor sin abrir el juego.', 'Start the server without opening the game.', 'Запустить сервер без игры.', 'गेम खोले बिना सर्वर शुरू करें।'),
    'desc_Play': ('Abre el juego. Elige BATALLAS → Multijugador clásico para entrar.', 'Open the game. Choose BATTLES → Classic multiplayer to join.', 'Открыть игру. Выберите БОИ → Классический мультиплеер.', 'गेम खोलें। शामिल होने के लिए BATTLES → Classic multiplayer चुनें।'),
    'desc_PlayStandalone': ('Abre el juego con el perfil detectado.', 'Open the game with the detected profile.', 'Открыть игру с найденным профилем.', 'पहचानी गई प्रोफ़ाइल से गेम खोलें।'),
    'desc_Stop': ('Cierra primero el juego para que guarde tu progreso.', 'Close the game first so it saves your progress.', 'Сначала закройте игру для сохранения прогресса.', 'प्रगति सहेजने के लिए पहले गेम बंद करें।'),
    'desc_Menu': ('Abre el menú usando tu perfil.', 'Open the menu using your profile.', 'Открыть меню вашего профиля.', 'अपनी प्रोफ़ाइल का मेन्यू खोलें।'),
    'server_off': ('Servidor apagado', 'Server stopped', 'Сервер остановлен', 'सर्वर बंद है'),
    'server_on': ('Servidor encendido', 'Server running', 'Сервер работает', 'सर्वर चल रहा है'),
    'server_query': ('Consultando servidor…', 'Checking server…', 'Проверка сервера…', 'सर्वर की जाँच हो रही है…'),
    'other_session': ('El perfil está en uso por otra sesión.', 'Another session is using this profile.', 'Профиль используется другим сеансом.', 'यह प्रोफ़ाइल दूसरे सत्र में खुली है।'),
    'loading': ('Cargando perfil…', 'Loading profile…', 'Загрузка профиля…', 'प्रोफ़ाइल लोड हो रही है…'),
    'setup_required': ('Primer inicio · completa la ventana del juego', 'First launch · complete the game prompts', 'Первый запуск · выполните указания в игре', 'पहली शुरुआत · गेम के निर्देश पूरे करें'),
    'menu_ready': ('Menú {name} listo', '{name} menu ready', 'Меню {name} готово', '{name} का मेन्यू तैयार है'),
    'ready': ('Listo.', 'Ready.', 'Готово.', 'तैयार है।'),
    'ready_profile': ('Listo. El editor y el juego usarán {name}.', 'Ready. The editor and game will use {name}.', 'Готово. Редактор и игра используют профиль {name}.', 'तैयार है। संपादक और गेम {name} इस्तेमाल करेंगे।'),
    'stopping': ('Deteniendo el servidor local…', 'Stopping the local server…', 'Остановка локального сервера…', 'स्थानीय सर्वर रुक रहा है…'),
    'starting': ('Iniciando el servidor local de {name}…', 'Starting the local server for {name}…', 'Запуск локального сервера для {name}…', '{name} के लिए स्थानीय सर्वर शुरू हो रहा है…'),
    'game_started': ('Abriendo el menú de {name}…', 'Opening the menu for {name}…', 'Открытие меню {name}…', '{name} का मेन्यू खुल रहा है…'),
    'game_closed': ('Juego cerrado. Puedes volver al menú o detener el servidor.', 'Game closed. You can reopen the menu or stop the server.', 'Игра закрыта. Можно открыть меню или остановить сервер.', 'गेम बंद है। मेन्यू फिर खोल सकते हैं या सर्वर रोक सकते हैं।'),
    'game_error': ('El juego terminó con un error. Se guardaron sus registros.', 'The game exited with an error. Its logs were saved.', 'Игра завершилась с ошибкой. Журналы сохранены.', 'गेम त्रुटि के साथ बंद हुआ। लॉग सहेजे गए हैं।'),
    'steam_dependency': ('El juego alcanzó una dependencia de Steam pendiente. Se guardó su informe.', 'The game reached an unresolved Steam dependency. A report was saved.', 'Игра обратилась к зависимости Steam. Отчёт сохранён.', 'गेम को Steam की एक अनसुलझी निर्भरता मिली। रिपोर्ट सहेजी गई।'),
    'session_error': ('No se pudo completar la sesión. Revisa el registro.', 'Could not complete the session. Check the log.', 'Не удалось завершить сеанс. Проверьте журнал.', 'सत्र पूरा नहीं हो सका। लॉग देखें।'),
    'server_start_error': ('No se pudo iniciar el servidor local: {error}', 'Could not start the local server: {error}', 'Не удалось запустить локальный сервер: {error}', 'स्थानीय सर्वर शुरू नहीं हुआ: {error}'),
    'close_game': ('Cierra el juego antes de cerrar el launcher para guardar el perfil.', 'Close the game before closing the launcher to save your profile.', 'Для сохранения профиля закройте игру перед лаунчером.', 'प्रोफ़ाइल सहेजने के लिए लॉन्चर से पहले गेम बंद करें।'),
    'closing_server': ('Cerrando el servidor local…', 'Closing the local server…', 'Завершение локального сервера…', 'स्थानीय सर्वर बंद हो रहा है…'),
    'log': ('Resultado y detalles técnicos de las operaciones.', 'Operation results and technical details.', 'Результаты действий и технические сведения.', 'कार्रवाई के परिणाम और तकनीकी विवरण।'),
    'local_mode': ('Este PC · jugar aquí', 'This PC · play here', 'Этот ПК · локальная игра', 'यह कंप्यूटर · यहीं खेलें'),
    'lan_mode': ('LAN / VPN · alojar para tu red', 'LAN / VPN · host for your network', 'LAN / VPN · сервер для вашей сети', 'LAN / VPN · अपने नेटवर्क के लिए होस्ट करें'),
    'server_for': ('Servidor para:', 'Server for:', 'Сервер для:', 'सर्वर के लिए:'),
    'lan_ip': ('IP de este PC en LAN:', 'This PC’s LAN IP:', 'LAN IP этого ПК:', 'इस कंप्यूटर का LAN IP:'),
    'ip_hint': ('IPv4 privada de este PC, por ejemplo 192.168.1.2', 'This PC’s private IPv4, e.g. 192.168.1.2', 'Частный IPv4 этого ПК, например 192.168.1.2', 'इस कंप्यूटर का निजी IPv4, जैसे 192.168.1.2'),
    'config_error': ('No se pudo leer la configuración de red. Revisa el modo antes de iniciar.', 'Could not read network settings. Check the mode before starting.', 'Не удалось прочитать настройки сети. Проверьте режим.', 'नेटवर्क सेटिंग पढ़ी नहीं गई। शुरू करने से पहले मोड जाँचें।'),
    'ip_error': ('Revisa la IP LAN: {error}', 'Check the LAN IP: {error}', 'Проверьте LAN IP: {error}', 'LAN IP जाँचें: {error}'),
    'action_wait': ('{action}… Espera a que termine la operación.', '{action}… Wait for the operation to finish.', '{action}… Дождитесь завершения действия.', '{action}… कार्रवाई पूरी होने तक प्रतीक्षा करें।'),
    'completed': ('Operación completada.', 'Operation completed.', 'Действие выполнено.', 'कार्रवाई पूरी हुई।'),
    'action_failed': ('No se pudo completar la operación. Revisa el detalle de abajo.', 'Could not complete the operation. Check the details below.', 'Не удалось выполнить действие. Смотрите сведения ниже.', 'कार्रवाई पूरी नहीं हुई। नीचे विवरण देखें।'),
    'powershell_error': ('No se pudo ejecutar PowerShell: {error}', 'Could not run PowerShell: {error}', 'Не удалось запустить PowerShell: {error}', 'PowerShell शुरू नहीं हुआ: {error}'),
    'status_error': ('No se pudo comprobar el estado. Revisa el resultado al ejecutar una acción.', 'Could not check status. Check the result when running an action.', 'Не удалось проверить состояние. Проверьте результат действия.', 'स्थिति जाँची नहीं जा सकी। कार्रवाई चलाने पर परिणाम देखें।'),
    'ports_busy': ('Hay puertos ocupados por servicios no registrados.', 'Unregistered services are using the ports.', 'Порты заняты неизвестными службами.', 'पोर्ट अज्ञात सेवाओं द्वारा इस्तेमाल हो रहे हैं।'),
    'server_partial': ('Servidor incompleto · vuelve a abrirlo para recuperar los servicios', 'Server incomplete · start it again to restore services', 'Сервер запущен не полностью · запустите снова', 'सर्वर अधूरा है · सेवाएँ बहाल करने के लिए फिर शुरू करें'),
    'status': ('{label} · {mode}: {address} · Juegos abiertos: {count}', '{label} · {mode}: {address} · Open games: {count}', '{label} · {mode}: {address} · Открытых игр: {count}', '{label} · {mode}: {address} · खुले गेम: {count}'),
    'this_pc': ('Este PC', 'This PC', 'Этот ПК', 'यह कंप्यूटर'),
    'close_wait': ('Espera a que termine la operación antes de cerrar el launcher.', 'Wait for the operation to finish before closing the launcher.', 'Дождитесь завершения действия перед закрытием лаунчера.', 'लॉन्चर बंद करने से पहले कार्रवाई पूरी होने दें।'),
}


TEXT.update({
    'lan_host_mode': ('Alojar LAN / VPN', 'Host LAN / VPN', 'Создать сервер LAN / VPN', 'LAN / VPN होस्ट करें'),
    'lan_note_host': ('Anfitrión sin Steam · otros equipos pueden conectarse', 'Host without Steam · other PCs can connect', 'Сервер без Steam · другие ПК могут подключаться', 'Steam के बिना होस्ट · दूसरे कंप्यूटर जुड़ सकते हैं'),
    'lan_host_ready': ('Servidor LAN / VPN listo en {host}', 'LAN / VPN server ready at {host}', 'Сервер LAN / VPN готов: {host}', 'LAN / VPN सर्वर {host} पर तैयार है'),
    'lan_not_own_ip': ('La IP para alojar debe pertenecer a este equipo.', 'The hosting IP must belong to this PC.', 'IP сервера должен принадлежать этому ПК.', 'होस्ट का IP इस कंप्यूटर का होना चाहिए।'),
    'steam_login_required': ('Inicia sesión en Steam antes de abrir el cliente Steam.', 'Sign in to Steam before opening the Steam client.', 'Войдите в Steam перед запуском клиента Steam.', 'Steam क्लाइंट खोलने से पहले Steam में साइन इन करें।'),
    'lan_initiation': ('Perfil nuevo: se abrirá la iniciación original. Complétala y vuelve a abrir el menú LAN para jugar en clásico.', 'New profile: the original initiation will open. Complete it, then reopen the LAN menu to play classic.', 'Новый профиль: откроется исходное обучение. Завершите его и снова откройте меню LAN для классической игры.', 'नई प्रोफ़ाइल: मूल शुरुआती प्रशिक्षण खुलेगा। इसे पूरा करके क्लासिक खेलने के लिए LAN मेन्यू दोबारा खोलें।'),
    'lan_note_join': ('Cliente LAN / VPN · servidor en otro PC', 'LAN / VPN client · server on another PC', 'Клиент LAN / VPN · сервер на другом ПК', 'LAN / VPN क्लाइंट · सर्वर दूसरे कंप्यूटर पर'),
    'lan_local_mode': ('Este PC · servidor local', 'This PC · local server', 'Этот ПК · локальный сервер', 'यह कंप्यूटर · स्थानीय सर्वर'),
    'lan_join_mode': ('Unirse a LAN / VPN', 'Join LAN / VPN', 'Подключиться по LAN / VPN', 'LAN / VPN से जुड़ें'),
    'lan_remote_ip': ('IP del PC anfitrión:', 'Host PC IP:', 'IP компьютера-сервера:', 'होस्ट कंप्यूटर का IP:'),
    'lan_host_hint': ('IP LAN, Hamachi (25.x) o Radmin VPN (26.x)', 'LAN, Hamachi (25.x) or Radmin VPN (26.x) IP', 'IP LAN, Hamachi (25.x) или Radmin VPN (26.x)', 'LAN, Hamachi (25.x) या Radmin VPN (26.x) का IP'),
    'lan_export': ('Exportar perfil LAN', 'Export LAN profile', 'Экспорт профиля LAN', 'LAN प्रोफ़ाइल निर्यात करें'),
    'lan_import': ('Importar conexión', 'Import connection', 'Импорт подключения', 'कनेक्शन आयात करें'),
    'lan_check': ('Comprobar conexión', 'Check connection', 'Проверить подключение', 'कनेक्शन जाँचें'),
    'lan_register': ('Registrar jugador LAN', 'Register LAN player', 'Добавить игрока LAN', 'LAN खिलाड़ी जोड़ें'),
    'lan_progress_note': ('Para jugar en red: exporta el perfil, regístralo en el anfitrión e importa su archivo de conexión. El progreso LAN se guarda en el anfitrión; el guardado local se conserva aparte.', 'To play over a network: export the profile, register it on the host, then import the connection file. LAN progress is saved on the host; the local save stays separate.', 'Для игры по сети экспортируйте профиль, добавьте его на сервере и импортируйте файл подключения. Прогресс LAN хранится на сервере, локальное сохранение — отдельно.', 'नेटवर्क पर खेलने के लिए प्रोफ़ाइल निर्यात करें, होस्ट पर जोड़ें और कनेक्शन फ़ाइल आयात करें। LAN की प्रगति होस्ट पर सहेजी जाती है; स्थानीय सेव अलग रहती है।'),
    'lan_request_file': ('Perfil del jugador para el anfitrión', 'Player profile for the host', 'Профиль игрока для сервера', 'होस्ट के लिए खिलाड़ी की प्रोफ़ाइल'),
    'lan_connection_file': ('Archivo de conexión para la laptop', 'Connection file for the laptop', 'Файл подключения для ноутбука', 'लैपटॉप के लिए कनेक्शन फ़ाइल'),
    'lan_exported': ('Perfil exportado: {path}. Llévalo al anfitrión y pulsa Registrar jugador LAN.', 'Profile exported: {path}. Take it to the host and select Register LAN player.', 'Профиль экспортирован: {path}. Передайте его на сервер и нажмите «Добавить игрока LAN».', 'प्रोफ़ाइल निर्यात हुई: {path}। इसे होस्ट पर ले जाएँ और LAN खिलाड़ी जोड़ें चुनें।'),
    'lan_registered': ('{name} registrado. Devuelve este archivo a la laptop: {path}', '{name} registered. Return this file to the laptop: {path}', 'Игрок {name} добавлен. Верните этот файл на ноутбук: {path}', '{name} जोड़ा गया। यह फ़ाइल लैपटॉप पर वापस ले जाएँ: {path}'),
    'lan_imported': ('Conexión importada. Enciende el servidor del anfitrión y pulsa Comprobar conexión.', 'Connection imported. Start the host server, then select Check connection.', 'Подключение импортировано. Запустите сервер и проверьте подключение.', 'कनेक्शन आयात हुआ। होस्ट सर्वर शुरू करें, फिर कनेक्शन जाँचें।'),
    'lan_select_host_mode': ('Selecciona LAN e introduce la IP de este PC antes de registrar al jugador. El servidor debe estar detenido.', 'Select LAN and enter this PC’s IP before registering the player. The server must be stopped.', 'Выберите LAN и укажите IP этого ПК. Перед добавлением игрока остановите сервер.', 'खिलाड़ी जोड़ने से पहले LAN चुनें और इस कंप्यूटर का IP भरें। सर्वर बंद होना चाहिए।'),
    'lan_invalid_file': ('El archivo LAN no es válido o pertenece a otra versión.', 'The LAN file is invalid or belongs to a different version.', 'Файл LAN недействителен или относится к другой версии.', 'LAN फ़ाइल मान्य नहीं है या दूसरे संस्करण की है।'),
    'lan_wrong_profile': ('La conexión pertenece a otro perfil. Exporta y registra el perfil seleccionado.', 'The connection belongs to another profile. Export and register the selected profile.', 'Подключение относится к другому профилю. Экспортируйте и добавьте выбранный профиль.', 'कनेक्शन दूसरी प्रोफ़ाइल का है। चुनी हुई प्रोफ़ाइल निर्यात करके होस्ट पर जोड़ें।'),
    'lan_output_exists': ('Ese archivo ya existe. Elige otro nombre para conservarlo.', 'That file already exists. Choose another name to preserve it.', 'Файл уже существует. Выберите другое имя.', 'यह फ़ाइल पहले से है। इसे सुरक्षित रखने के लिए दूसरा नाम चुनें।'),
    'lan_account_conflict': ('El anfitrión ya tiene esa cuenta con otras credenciales. No se reemplazó.', 'The host already has that account with different credentials. It was not replaced.', 'На сервере уже есть эта учётная запись с другими данными. Она не заменена.', 'होस्ट पर यह खाता अलग पहचान के साथ मौजूद है। इसे बदला नहीं गया।'),
    'lan_no_connection': ('Importa primero el archivo de conexión que entrega el anfitrión.', 'First import the connection file supplied by the host.', 'Сначала импортируйте файл подключения с сервера.', 'पहले होस्ट से मिली कनेक्शन फ़ाइल आयात करें।'),
    'lan_checking': ('Comprobando la conexión y la cuenta…', 'Checking the connection and account…', 'Проверка подключения и учётной записи…', 'कनेक्शन और खाते की जाँच हो रही है…'),
    'lan_checked': ('Conexión y cuenta verificadas. La prueba de partida también necesita UDP.', 'Connection and account verified. A game session also needs UDP.', 'Подключение и учётная запись проверены. Для игры также нужен UDP.', 'कनेक्शन और खाता सही हैं। गेम सत्र के लिए UDP भी चाहिए।'),
    'lan_port_closed': ('No responde el puerto TCP {port}. Revisa la IP, el servidor y el firewall del anfitrión.', 'TCP port {port} is not responding. Check the host IP, server and firewall.', 'Порт TCP {port} не отвечает. Проверьте IP, сервер и брандмауэр.', 'TCP पोर्ट {port} जवाब नहीं दे रहा। होस्ट का IP, सर्वर और फ़ायरवॉल जाँचें।'),
    'lan_auth_failed': ('El anfitrión rechazó la cuenta. Registra el perfil e importa su conexión actualizada.', 'The host rejected the account. Register the profile and import its updated connection.', 'Сервер отклонил учётную запись. Добавьте профиль и импортируйте новое подключение.', 'होस्ट ने खाता अस्वीकार किया। प्रोफ़ाइल जोड़ें और नया कनेक्शन आयात करें।'),
    'lan_backend_failed': ('El servidor no pudo autenticar o cargar el perfil LAN. Revisa el anfitrión.', 'The server could not authenticate or load the LAN profile. Check the host.', 'Сервер не смог проверить или загрузить профиль LAN. Проверьте сервер.', 'सर्वर LAN प्रोफ़ाइल की पहचान या लोड नहीं कर सका। होस्ट जाँचें।'),
    'lan_connect': ('Conectar al anfitrión', 'Connect to host', 'Подключиться к серверу', 'होस्ट से जुड़ें'),
    'lan_join_play': ('Conectar y abrir menú LAN', 'Connect and open LAN menu', 'Подключиться и открыть меню LAN', 'जुड़ें और LAN मेन्यू खोलें'),
    'lan_disconnect': ('Desconectar', 'Disconnect', 'Отключиться', 'कनेक्शन बंद करें'),
    'lan_connected': ('Conectado al anfitrión {host}', 'Connected to host {host}', 'Подключено к серверу {host}', 'होस्ट {host} से जुड़ा है'),
    'lan_disconnected': ('Sin conexión al anfitrión', 'Disconnected from host', 'Нет подключения к серверу', 'होस्ट से कनेक्शन नहीं है'),
    'lan_remote_profile': ('Perfil LAN: {name} · Nivel {level} · Anfitrión {host}', 'LAN profile: {name} · Level {level} · Host {host}', 'Профиль LAN: {name} · Уровень {level} · Сервер {host}', 'LAN प्रोफ़ाइल: {name} · स्तर {level} · होस्ट {host}'),
    'lan_desc_connect': ('Comprueba tu cuenta en el servidor del otro PC. No inicia un servidor aquí.', 'Check your account on the other PC’s server. No server starts here.', 'Проверить учётную запись на другом ПК. Сервер здесь не запускается.', 'दूसरे कंप्यूटर के सर्वर पर खाता जाँचें। यहाँ सर्वर शुरू नहीं होता।'),
    'lan_desc_play': ('Abre el juego conectado al anfitrión. Usa BATALLAS → Multijugador clásico.', 'Open the game connected to the host. Choose BATTLES → Classic multiplayer.', 'Открыть игру с подключением к серверу. Выберите БОИ → Классический мультиплеер.', 'होस्ट से जुड़ा गेम खोलें। BATTLES → Classic multiplayer चुनें।'),
    'lan_desc_stop': ('Cierra primero el juego. El servidor del anfitrión seguirá encendido.', 'Close the game first. The host server will keep running.', 'Сначала закройте игру. Сервер другого ПК продолжит работу.', 'पहले गेम बंद करें। होस्ट सर्वर चलता रहेगा।'),
})


from .launcher_theme_i18n import TEXT as THEME_TEXT
TEXT.update(THEME_TEXT)
from .launcher_dialog_i18n import TEXT as DIALOG_TEXT
TEXT.update(DIALOG_TEXT)


class LauncherLanguage:
    def __init__(self, root):
        self.path = Path(root) / 'research/launcher-settings.json'
        document = {}
        try:
            document = json.loads(self.path.read_text(encoding='utf-8'))
            code = document.get('language', 'es') if isinstance(document, dict) else 'es'
        except (OSError, ValueError):
            code = 'es'
        self.code = code if isinstance(code, str) and code in LANGUAGES else 'es'
        scale = document.get('text_scale',100) if isinstance(document,dict) else 100
        self.text_scale = scale if type(scale) is int and scale in (100,115,130,150) else 100
        self.hide_ip = document.get('hide_ip') is True if isinstance(document,dict) else False

    def text(self, key, **values):
        text = TEXT[key][ORDER.index(self.code)].format(**values)
        return re.sub(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])', '•••.•••.•••.•••', text) if self.hide_ip else text

    def select(self, code):
        if code not in LANGUAGES:
            raise ValueError('Unsupported launcher language')
        atomic_json_write(self.path, {'format': 1, 'language': code, 'text_scale': self.text_scale, 'hide_ip': self.hide_ip})
        self.code = code

    def select_scale(self, scale):
        if type(scale) is not int or scale not in (100,115,130,150):
            raise ValueError('Unsupported launcher text scale')
        atomic_json_write(self.path, {'format':1,'language':self.code,'text_scale':scale,'hide_ip':self.hide_ip})
        self.text_scale = scale

    def select_privacy(self, hidden):
        if type(hidden) is not bool:
            raise ValueError('Unsupported launcher privacy setting')
        atomic_json_write(self.path, {'format':1,'language':self.code,'text_scale':self.text_scale,'hide_ip':hidden})
        self.hide_ip = hidden
