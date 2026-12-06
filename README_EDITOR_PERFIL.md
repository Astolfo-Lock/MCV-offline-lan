# Editor local de perfil (PyQt6)

Abre **LAUNCHER.cmd → Editor de perfil**. También está disponible en `accesos_anteriores/EDITOR_PERFIL.cmd`. Edita únicamente **player-one**. Si el launcher estaba abierto al actualizar el editor, ciérralo y vuelve a abrirlo.

1. Cierra el juego para que guarde sus resultados.
2. Pulsa **Detener servicios y cargar** si hay servidor o backend activos.
3. Marca los agentes que quieras habilitar o pulsa **Desbloquear todos los agentes**.
4. En **Desbloquear inventario instalado**, elige **Todas las skins**, **Todas las armas**, **Todos los camuflajes** y/o **Todas las camisetas**. **Marcar todo el inventario** selecciona las cuatro opciones; **Quitar marcas** cancela la selección pendiente, sin retirar objetos ya poseídos.
5. Si quieres editar monedas, introduce el saldo total deseado de Créditos, Gemas, Monedas Versus, Fichas de mejora o Tickets de temporada.
6. Revisa los cambios pendientes y pulsa **Guardar cambios**. Cierra el editor y abre el menú desde el launcher.

Los desbloqueos de inventario se aplican a todos los agentes presentes en el perfil. La disponibilidad de los agentes se controla por separado en la tabla. Marcar opciones prepara el cambio; los archivos solo se modifican al guardar. Tras guardar o recargar, las cuatro opciones quedan desmarcadas.

El catálogo actual contiene 63 entradas de skins (21 básicas y 42 alternativas), 34 armas (21 básicas y 13 alternativas), 4619 asignaciones de camuflajes y 280 camisetas compatibles por cada uno de los 21 agentes. Los contadores pendientes muestran únicamente los elementos que faltan en tu perfil. Se verifican las tablas, imágenes y plantillas instaladas; se omiten referencias sin los recursos necesarios. El juego conserva sus filtros regionales de visibilidad, aunque esos elementos también queden poseídos.

El editor añade los objetos que falten, conserva los que ya tengas y no cobra monedas por desbloquear inventario. Mantiene lo que llevas equipado, fragmentos, niveles, experiencia, equipo, progreso e historial de monedas. No activa Developer/QA ni modifica credenciales u otras cuentas. Los saldos solo cambian si editas sus casillas.

Antes de cada guardado crea una copia completa verificada en `research/backups/save-editor`. **Restaurar una copia** vuelve exactamente a ese archivo y conserva otra copia del estado reemplazado. Una copia antigua incluye todo su progreso y sus saldos antiguos: comprueba la fecha.

La edición se bloquea mientras el juego o los servicios están activos. El backend comparte un bloqueo de mantenimiento. Si el archivo cambió desde que lo cargaste, recarga antes de guardar. Guardar otra vez los mismos desbloqueos no duplica objetos ni vuelve a escribir un perfil sin cambios.

No se exportan perfiles al kit LAN. Steam original permanece intacto. La interfaz usa exclusivamente PyQt6.

Validación de esta ampliación: 141 pruebas Python aprobadas, incluidos guardado/restauración exacta, categorías independientes, listas inválidas, concurrencia y controles PyQt6. El núcleo real del editor desbloqueó una copia desechable, creó su respaldo y produjo un segundo guardado sin cambios. El juego original cargó y volvió a guardar las cuatro categorías para los 21 agentes. Evidencia: `research/runtime/editor-inventory-probe.json`; vista previa: `research/runtime/editor-inventory-preview.png`. Los perfiles habituales conservaron su SHA-256; los desbloqueos no se aplicaron automáticamente a ellos.
