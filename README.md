# Modern Combat Versus · Steam local y LAN

Código del proyecto comunitario para Windows. Cada jugador de Steam prepara su copia a partir de su instalación del juego y usa su propia sesión de Steam. El servidor local se ejecuta en Windows.

## Preparar y jugar

1. Ten instalado Modern Combat Versus en Steam (build 6372049, versión 1.17.30), Python 3.10 o posterior de 64 bits con la opción **Add Python to PATH** y el SDK de .NET 10.
2. En GitHub, pulsa **Code → Download ZIP** y extrae todo a una carpeta nueva.
3. Abre **LAUNCHER.cmd**. En el primer inicio busca el juego en tus bibliotecas de Steam, incluso si están en otro disco. Si no lo encuentra, elige la carpeta que muestra Steam en **Administrar → Ver archivos locales**. El launcher descarga los componentes de preparación y genera la copia local. Para este primer inicio necesitas internet y unos 4 GB libres.
4. Inicia sesión en Steam. En el launcher, elige **Este PC** o configura **Alojar LAN / VPN** o **Unirse a LAN / VPN**. En LAN, el invitado exporta su perfil, el anfitrión lo registra y le devuelve el archivo de conexión.

En los siguientes inicios abre **LAUNCHER.cmd** directamente. Si la primera preparación se interrumpe después de empezar a copiar el juego, vuelve a extraer el ZIP en una carpeta nueva.

- [Registro de jugadores LAN](GUIA_REGISTRAR_JUGADOR_LAN.md)
- [Conexión y puertos](README_LAN_MODES.md)
- [Editor de perfil](README_EDITOR_PERFIL.md)

## Licencia y archivos generados

El código del proyecto se publica bajo [MIT](LICENSE). Los binarios y recursos del juego se obtienen de cada instalación Steam. La preparación genera binarios, arte y tablas del juego en directorios ignorados por Git. Guarda los archivos de perfil y conexión, las carpetas de ejecución, los respaldos, el juego instalado y los ZIP privados fuera del repositorio.

Steam y sin Steam conservan la misma base 1.17.30. Se completó una partida mixta en dos equipos con el anfitrión de la línea de corrección TCP v8. Para diagnosticar LAN, comprueba por separado autenticación y perfil, sala compartida, partida y regreso al menú. La prueba de compilación de este árbol y las pruebas históricas de juego cubren configuraciones distintas.
