# Cómo preparar y registrar un jugador LAN

Sirve tanto para Steam como para sin Steam. El **invitado** es quien se conecta;
el **anfitrión** es el equipo que guarda las cuentas LAN y aloja la partida.

## 1. El invitado genera su archivo de jugador

1. Abre **LAUNCHER.cmd** en el equipo invitado. En sin Steam, el primer arranque
   crea su perfil automáticamente. Conserva ese perfil para los siguientes pasos.
2. Selecciona **Este PC** para comprobar el nombre y progreso locales que vas a
   exportar. Puedes cambiar el nombre desde el launcher.
3. Cierra el juego, detén su servidor local y termina o descarta los cambios
   pendientes del editor. Si quieres incluir cambios del editor, guárdalos antes.
4. Pulsa **Exportar perfil LAN**. Elige una carpeta y un nombre, por ejemplo
   `jugador-laptop.mcvplayer`. El launcher crea el archivo completo, con la
   identidad de esa cuenta y una copia de su progreso local.
5. Pasa ese **.mcvplayer** al anfitrión mediante USB o una carpeta compartida.

Si el launcher está mostrando el perfil remoto, el botón se llama **Exportar
perfil local para LAN**: siempre exporta la cuenta local. Para revisar lo que
envías, vuelve primero a **Este PC**.

**No copies un JSON del guardado ni cambies su extensión a .mcvplayer.** Tampoco
uses el archivo del anfitrión o de otro jugador. El botón Exportar genera el
formato y la identidad correctos sin programas externos.

## 2. El anfitrión registra al invitado

1. Cierra los juegos conectados y pulsa **Detener servidor** en el anfitrión.
2. En Steam selecciona **LAN / VPN · alojar para tu red**; en sin Steam,
   **Alojar LAN / VPN**.
3. Introduce la IPv4 del **anfitrión**, no la del invitado. En una LAN física,
   consulta su adaptador activo con `ipconfig` (por ejemplo `192.168.1.8`).
4. Pulsa **Registrar jugador LAN**, abre el `.mcvplayer` recibido y elige dónde
   guardar la respuesta, por ejemplo `conexion-laptop.mcvlan`.
5. Espera el mensaje de registro completado y devuelve ese **.mcvlan** al invitado.

Si la cuenta ya estaba registrada, **Registrar jugador LAN conserva su progreso
actual en el anfitrión**. Para reemplazarlo deliberadamente por un `.mcvplayer`
actualizado, usa **Actualizar jugador LAN**, revisa la comparación y confirma.
Se guarda una copia de seguridad antes del reemplazo.

## 3. El invitado importa la conexión

1. Vuelve al launcher del invitado con **el mismo perfil que exportó**.
2. Pulsa **Importar conexión** y abre el `.mcvlan` devuelto por el anfitrión.
   El launcher selecciona **Unirse a LAN / VPN** y rellena la dirección.
3. Inicia el servidor desde el launcher del anfitrión.
4. El invitado puede pulsar **Comprobar conexión** y después abrir el menú LAN.
   Con el anfitrión disponible, el resumen de nombre, nivel y agentes se consulta
   automáticamente cada cinco segundos.

El `.mcvlan` conecta con la cuenta guardada en el anfitrión. No copia su progreso
al guardado local del invitado. Si la cuenta aún tiene la iniciación pendiente,
completa las pantallas y el tutorial que solicite el juego antes del multijugador.

## Qué archivo va en cada dirección

| Archivo | Quién lo genera | Quién lo recibe | Qué contiene |
| --- | --- | --- | --- |
| `.mcvplayer` | Invitado: **Exportar perfil LAN** | Anfitrión: **Registrar jugador LAN** | Identidad y copia del progreso local |
| `.mcvlan` | Anfitrión: al registrar | Invitado: **Importar conexión** | Dirección y credenciales de acceso a esa cuenta LAN |

Para volver a jugar con el mismo anfitrión y perfil no hay que repetir el
intercambio. Al actualizar la versión sin Steam, conserva la carpeta **profiles**
completa y cópiala a la nueva versión **antes de abrir su launcher**.

Ambos archivos contienen credenciales de ese jugador: compártelos solo entre
el invitado y su anfitrión.
