# Modern Combat Versus · Steam local y LAN

Código del proyecto comunitario para Windows. Cada jugador de Steam prepara su copia a partir de su instalación del juego y usa su propia sesión de Steam. El servidor local se ejecuta en Windows.

## Preparar la copia Steam

Necesitas el juego Steam App ID 723780 build 6372049 (1.17.30), Python 3.10 o posterior, .NET SDK 10, .NET Framework 4.x de Windows y una copia local de Mono.Cecil.dll compatible con el SDK. Se ha usado Mono.Cecil de ilspycmd 11.1.0.9782.

Descarga el código desde **Code → Download ZIP** y extrae el ZIP, o clona el repositorio con Git. Desde la raíz de la copia, en PowerShell:

```powershell
python -m pip install -r requirements.txt
python scripts/prepare_steam.py --steam-game 'C:\Program Files (x86)\Steam\steamapps\common\Modern Combat Versus' --cecil 'C:\ruta\a\Mono.Cecil.dll'
```

Si Steam está en otra biblioteca, cambia la ruta al juego. La preparación verifica la versión y los hashes de los dos ensamblados originales que parchea. Copia el juego a esta carpeta, genera localmente los recursos de interfaz y compila los parches. Reserva unos 4 GB para la copia. Si la preparación se interrumpe, vuelve a intentar en otra carpeta nueva.

Después de preparar la copia, inicia sesión en Steam y abre `LAUNCHER.cmd`. Elige **Este PC** para jugar en local. Para LAN, un equipo elige **Alojar LAN / VPN** y el otro **Unirse a LAN / VPN**. El invitado exporta primero su propio perfil, el anfitrión lo registra y le devuelve la conexión. Las cuentas y los archivos de conexión se generan en cada instalación.

- [Registro de jugadores LAN](GUIA_REGISTRAR_JUGADOR_LAN.md)
- [Conexión y puertos](README_LAN_MODES.md)
- [Editor de perfil](README_EDITOR_PERFIL.md)

## Licencia y archivos generados

El código del proyecto se publica bajo [MIT](LICENSE). Los binarios y recursos del juego se obtienen de cada instalación Steam. La preparación genera binarios, arte y tablas del juego en directorios ignorados por Git. Guarda los archivos de perfil y conexión, las carpetas de ejecución, los respaldos, el juego instalado y los ZIP privados fuera del repositorio.

Steam y sin Steam conservan la misma base 1.17.30. Se completó una partida mixta en dos equipos con el anfitrión de la línea de corrección TCP v8. Para diagnosticar LAN, comprueba por separado autenticación y perfil, sala compartida, partida y regreso al menú. La prueba de compilación de este árbol y las pruebas históricas de juego cubren configuraciones distintas.
