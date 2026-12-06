# Conectar Steam y sin Steam por LAN o VPN

**Ambas versiones pueden alojar partidas o unirse a otro anfitrión.** Elige un
solo equipo como anfitrión. El otro equipo será el invitado, tenga Steam o no.
Usa el launcher actualizado en ambos equipos y extrae completa la copia portátil.
Las ventanas se ajustan al espacio disponible de cada monitor; si falta espacio,
las barras de desplazamiento permiten llegar a todos los controles.

## Resumen automático del jugador

En **Unirse a LAN / VPN**, con una conexión importada y el host encendido, el
launcher consulta automáticamente el perfil del host cada cinco segundos. El
encabezado **Perfil LAN** muestra su nombre, nivel y agentes; debajo aparecen XP,
skins y monedas. No hace falta pulsar Comprobar conexión para refrescar esos datos.
El nivel se calcula con los XP y la tabla original del juego, aunque el guardado
no contenga un campo Level.

Al cambiar IP o cuenta se descarta la información anterior. Si el host no
responde, se muestra el perfil pendiente de conexión y el motivo; al volver a
estar disponible, el resumen se recupera solo. La consulta no sobrescribe el
guardado local ni importa automáticamente archivos editados.

En **Este PC**, el resumen corresponde al guardado local. Los botones para
renombrar, eliminar o editar ese guardado se habilitan en ese modo. En LAN,
**Exportar perfil local para LAN** conserva su función de preparar la cuenta
local para registrarla; su nombre distingue esa copia de lo que muestra el host.

## Elegir la dirección del anfitrión

| Conexión | Dirección que debes usar en ambos launchers |
| --- | --- |
| Misma red Wi-Fi/Ethernet | IPv4 del PC anfitrión mostrada por `ipconfig`, normalmente 192.168.x.x, 10.x.x.x o 172.16–31.x.x |
| Hamachi | IPv4 del PC anfitrión dentro de Hamachi, normalmente 25.x.x.x |
| Radmin VPN | IPv4 del PC anfitrión dentro de Radmin VPN, normalmente 26.x.x.x |

En Hamachi o Radmin VPN, crea una red privada en el PC y une la laptop a esa misma
red con su nombre/identificador y contraseña. Ambos equipos deben verse conectados.
Usa la dirección de la aplicación VPN para jugar por esa VPN. El launcher admite
las direcciones numéricas de estos rangos; no utiliza nombres de equipo ni busca
partidas por difusión automática.

Fuentes de los proveedores: [Hamachi: dirección virtual](https://lmi-documentation-origin.azurewebsites.net/webhelp/EN/CentralUserGuide/LogMeIn/c_hamachi_Virtual_IP.html),
[Hamachi: crear red](https://lmi-documentation-origin.azurewebsites.net/webhelp/EN/CentralUserGuide/LogMeIn/t_hamachi_nw_add_fromclient.html),
[Radmin VPN: ayuda](https://www.radmin-vpn.com/help/index.html).

## Registrar el perfil una vez

Guía para compartir con otros jugadores: [Cómo preparar y registrar un jugador
LAN](GUIA_REGISTRAR_JUGADOR_LAN.md). Los archivos se generan desde los botones del
launcher; no es necesario convertir guardados JSON ni usar programas externos.

1. En el equipo **invitado**, abre LAUNCHER.cmd. Se detecta o crea su perfil local.
   Cierra el juego y cualquier servidor local. Puedes cambiar su nombre ahora.
   Pulsa **Exportar perfil LAN** y guarda el archivo `.mcvplayer`.
2. Pasa ese archivo al **PC anfitrión** con USB o una carpeta compartida.
3. En el launcher del **anfitrión**, detén el servidor y cierra los juegos.
   En Steam selecciona **LAN / VPN · alojar para tu red**; en sin Steam selecciona
   **Alojar LAN / VPN**. Introduce la IP propia del anfitrión
   elegida en la tabla anterior. Debe pertenecer a una interfaz de ese equipo.
4. Pulsa **Registrar jugador LAN**, abre el `.mcvplayer` y elige dónde guardar
   el archivo de conexión `.mcvlan`. El registro importa la cuenta y su progreso
   inicial. Si ya estaba registrada con las mismas credenciales, conserva el
   progreso actual del anfitrión; no lo reemplaza por una copia vieja de la laptop.
5. Devuelve el `.mcvlan` al **invitado**. En cualquiera de los dos launchers pulsa
   **Importar conexión**. Se selecciona **Unirse a LAN / VPN** y se rellena la IP.

Estos archivos contienen la conexión de ese jugador: pásalos solo entre tus
equipos. No contienen el secreto de administración del servidor. Cada laptop debe
exportar su propio perfil; una conexión de otro perfil se rechaza.

## Actualizar una cuenta ya registrada

El `.mcvplayer` contiene el guardado completo exportado del jugador. El `.mcvlan`
contiene la conexión a su cuenta del anfitrión: importarlo no transfiere monedas,
skins ni progreso al guardado local. Volver a **Registrar jugador LAN** conserva
el progreso que ya tiene el anfitrión y lo indica en el mensaje de resultado.

Para aplicar deliberadamente un `.mcvplayer` más reciente o editado:

1. Cierra los juegos conectados y detén el servidor del anfitrión.
2. En el launcher del anfitrión, selecciona el modo de alojar LAN/VPN y pulsa
   **Actualizar jugador LAN**. Abre el nuevo `.mcvplayer` de esa misma cuenta.
3. Compara el nombre, XP, monedas, agentes y skins actuales con los del archivo.
   **Actualizar jugador LAN** reemplaza el guardado completo; **Cancelar** lo conserva.
4. Se guarda una copia completa y verificada antes de aplicar el archivo. El
   mensaje de resultado muestra su ruta. Si el archivo o el guardado cambian
   después de la comparación, la operación se cancela para volver a revisarlos.
5. Inicia de nuevo el anfitrión. En el invitado usa **Unirse a LAN / VPN** y abre
   el menú LAN: se leerá la cuenta actualizada desde ese anfitrión.

La conexión `.mcvlan` existente sigue sirviendo si la identidad es la misma.
La actualización está disponible en anfitriones Steam y sin Steam. En Steam,
las copias quedan en `research/backups/lan-profile-updates/`; en sin Steam, en
`profiles/<perfil-del-anfitrion>/backups/lan-profile-updates/`.

## Jugar

1. En el **anfitrión**, inicia sesión en Steam si usas esa versión. Conserva
   **LAN / VPN**, revisa la IP y pulsa **Abrir servidor y jugar**.
2. En el **invitado**, conserva **Unirse a LAN / VPN** y esa misma IP del anfitrión.
   Pulsa **Comprobar conexión**. Se comprueban los puertos TCP, la autenticación
   y la lectura del perfil real del anfitrión.
3. Pulsa **Conectar y abrir menú LAN**. El invitado abre únicamente su cliente:
   no inicia un segundo servidor local.
   Si es la versión Steam, mantén tu sesión de Steam iniciada. Si ese equipo
   alojaba antes otra partida, detén su servidor antes de conectarlo como invitado.
4. Si el perfil es nuevo, aparecerán sus pantallas originales de primer uso y
   su iniciación. Complétalas en el juego. Cuando se active el multijugador,
   cierra el juego y vuelve a abrir el menú LAN desde el launcher.
5. En ambos juegos entra en **BATALLAS → Multijugador clásico**. Selecciona tu
   agente y confirma que apareces en la misma sala. Si aparece el grupo,
   pulsa **Combatir ya**.
6. Para salir, cierra primero el juego del invitado y pulsa **Desconectar**.
   El servidor del PC sigue encendido. Cuando todos hayan salido, el anfitrión
   puede pulsar **Detener servidor**.

Para cambiar entre LAN física, Hamachi y Radmin, cierra las partidas y detén el
servidor. Cambia la IP del anfitrión en **ambos launchers** y vuelve a iniciarlo.
No necesitas registrar de nuevo la cuenta si siguen siendo los mismos equipos y
credenciales. No uses 127.0.0.1 en la laptop: esa dirección apunta a la propia laptop.

## Si no conecta

En el anfitrión permite conexiones entrantes desde la dirección de la laptop a:

| Protocolo | Puertos | Uso |
| --- | --- | --- |
| TCP | 18080 | Autenticación, perfiles y búsqueda de salas |
| TCP | 51740 y 51741 | Lobby y control del juego |
| UDP | 51742–51749 | Sincronización de las partidas |

El launcher no cambia el firewall. Puedes crear las reglas en Windows Defender
Firewall → Configuración avanzada → Reglas de entrada. Para VPN, comprueba también
el perfil de red de su adaptador. Usa como ámbito la IP de la laptop o la red que
hayas elegido. No hace falta desactivar el firewall ni abrir estos puertos al
Internet público del router para una conexión LAN/VPN.

Alternativa en **PowerShell como administrador del anfitrión**, sustituyendo las
dos IP por las de la conexión elegida:

```powershell
$mcvHostIp = '192.168.1.8'
$mcvLaptopIp = '192.168.1.9'
New-NetFirewallRule -DisplayName 'MCVS LAN TCP' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 18080,51740,51741 -LocalAddress $mcvHostIp -RemoteAddress $mcvLaptopIp -Profile Any
New-NetFirewallRule -DisplayName 'MCVS LAN UDP' -Direction Inbound -Action Allow -Protocol UDP -LocalPort '51742-51749' -LocalAddress $mcvHostIp -RemoteAddress $mcvLaptopIp -Profile Any
```

[Microsoft: crear reglas del firewall](https://learn.microsoft.com/en-us/powershell/module/netsecurity/new-netfirewallrule).

Si falla el puerto 18080, revisa IP, servidor y firewall. Si se autentica pero no
abre el menú, revisa 51740/51741. Si el menú funciona pero la partida se desconecta,
comprueba UDP y la conexión entre los participantes de la VPN. Un chequeo TCP
aprobado no verifica UDP ni la calidad de la conexión entre dos equipos físicos.

## Guardado

El progreso de la sesión LAN se guarda en el **anfitrión**. Con anfitrión Steam:

```text
research/runtime/profiles/<cuenta-de-la-laptop>.json
```

Con anfitrión sin Steam, tanto el anfitrión como sus invitados se guardan dentro
del perfil activo del anfitrión:

```text
profiles/<perfil-del-anfitrion>/data/<cuenta-del-jugador>.json
```

Conserva ese perfil para volver a alojar a los mismos jugadores. Eliminarlo
retira también sus registros y guardados de invitados a la copia recuperable.

El guardado local de la laptop se conserva aparte en `profiles/<cuenta>/data/`.
No se sincroniza automáticamente de vuelta al disco de la laptop. La conexión
se recuerda en `profiles/<cuenta>/lan-connection.json`. Renombrar o eliminar el
perfil local de la laptop no borra el guardado remoto del anfitrión. Si creas una
cuenta nueva en la laptop, tendrás que exportarla y registrarla de nuevo.

En un invitado Steam, su identidad LAN propia y la conexión se guardan en
`research/runtime/player-lan/player-one/`. Al exportar se genera una identidad
distinta para esa instalación, evitando que dos jugadores llamados internamente
`player-one` compartan cuenta. El guardado local `player-one.json` se conserva.
Su progreso remoto también permanece en el anfitrión.

La validación en este PC usa cuentas desechables y clientes nativos reales. La
conexión entre dos equipos físicos y el transporte entre pares de Hamachi/Radmin
se deben comprobar en tus equipos. Los perfiles de pruebas no se incluyen en el ZIP.
