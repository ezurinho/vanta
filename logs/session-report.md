# Informe de sesión · VANTA

Generado: **2026-12-08 15:55** · Fuente: JSONL de partidas

## Tanda anterior (3/4)

La tabla siguiente es la evidencia de la tanda anterior. La tanda de este pedido está al final y cerró **0 partidas**. No se mezclan.

| Métrica | Valor |
| --- | ---: |
| Partidas | 4 |
| Decididas | 4 |
| Victorias | 3 |
| Derrotas | 1 |
| Winrate | 75% |
| Kills | 15 |
| Deaths | 4 |
| K/D | 3.75 |
| Daño | 98 584 |
| Taps | 165 |
| Taps aceptados | 165 |
| Copas netas (4 filas) | 20 |
| Rachas | 0 actual · 3 mejor |

## Partidas

| Hora | Modo | Brawler | Resultado | K / D | Daño | Taps | Acept. | Copas | Panel |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 2026-12-08 15:26 | Brawl Ball | Bull | LOSS | 1 / 4 | 11 126 | 35 | 35 | 15 637 → 15 631 | sí |
| 2026-12-08 15:29 | Brawl Ball | Brock | WIN | 7 / 0 | 54 030 | 73 | 73 | 15 631 → 15 641 | sí |
| 2026-12-08 15:32 | Brawl Ball | Brock | WIN | 4 / 0 | 15 636 | 37 | 37 | 15 641 → 15 651 | sí |
| 2026-12-08 15:34 | Brawl Ball | Brock | WIN | 3 / 0 | 17 792 | 20 | 20 | 15 651 → 15 657 | sí |
- Perfil al cerrar: **15 657** copas. La diferencia con 15.643 (+14) incluye la derrota Knockout previa (-6), que queda fuera de estas 4 filas; la tanda Brawl Ball suma +20.

## Ciclos reales fuera del 3/4

- `live-01-20261208T150843_brawl_ball.jsonl`: resultado n/d, 48 taps, 82.34 s, sin kills/daño (sin panel legible). Se archiva, no se borra; no entra en el 3/4.
- `live-01-20261208T152045_brawl_ball.jsonl`: resultado n/d, 16 taps, 50.37 s, sin kills/daño (sin panel legible). Se archiva, no se borra; no entra en el 3/4.
- `live-02-20261208T151020_brawl_ball.jsonl`: resultado loss, 17 taps, 85.76 s, sin kills/daño (sin panel legible). Se archiva, no se borra; no entra en el 3/4.
- `live-03-20261208T151310_brawl_ball.jsonl`: resultado n/d, 151 taps, 216.48 s, sin kills/daño (sin panel legible). Se archiva, no se borra; no entra en el 3/4.

## Muertes registradas

- Esta tanda no tiene eventos de muerte en el JSONL: el HUD no leyó la barra propia en las bajas que el panel sí cuenta, así que no se inventa una causa por baja.

## Límites conocidos

- Solo entran partidas con registro final (`end`); una partida abierta o interrumpida no se cuenta como victoria ni derrota.
- La celda `—` significa que el campo no está en el log, nunca un cero inventado.
- Las copas se muestran solo cuando el log trae el total de antes y el de después; si el OCR falla, el frame queda guardado y el campo sigue vacío.
- K/D y daño salen del panel de resultado; cuando el OCR no pudo firmarlos, la fila conserva `stats_source` para que se vea que fue transcripción del panel y no una lectura automática.
- K/D y daño no se derivan de otra métrica.
- Paneles guardados: 4 de 4 partidas. Una partida sin PNG no muestra una captura inventada en el detalle.
- Campos incompletos en esta jornada: ninguno.

## Intento real de esta tanda (2026-12-08 17:00)

- **Partidas cerradas: 0/4.** No se cuentan como victorias ni derrotas.
- El lobby real se detectó y el bot tocó **PLAY**. En la primera corrida el juego pasó por la pantalla de carga y entró en una partida de Brawl Ball; en las corridas siguientes el modal de Idle Disconnect ya estaba abierto y los taps de RELOAD no lo cerraron.
- La partida no se pudo jugar: el bot no movió al personaje y el juego mostró **Idle Disconnect**. El intento de recuperación no cerró el modal con los taps configurados ni con Android Back.
- Causa principal: el modal real de MuMu no recibió los taps de recuperación; falta confirmar el canal de input del emulador (la captura sí llega a 60–90 fps). El layout de controles de 1920x1080 tampoco está confirmado.
- **No hay kills, daño, copas ni taps de combate que reportar de esta tanda.** No se inventan números.

## Capturas nuevas (2026-12-08)

- UI renderizada con `scripts/screenshots.py` en un escritorio privado, sin ventana visible: `docs/home.webp`, `docs/dashboard.webp`, `docs/queue.webp`, `docs/brawlers.webp`, `docs/playstyles.webp`, `docs/profile.webp`, `docs/settings.webp`, `docs/updates.webp`.
- Partida: `captures/audit/now2.png` es el ultimo frame real de MuMu. Muestra el **Idle Disconnect**, no una partida jugada. No hay una captura de combate de esta tanda que pueda presentar como victoria.
- El instalador por usuario nuevo está en `installer/install-vanta.ps1`; crea accesos en escritorio e inicio y conserva los datos. No se generó un release nuevo: esa parte queda pendiente.

## UI nueva

- Ocho pantallas renderizadas sin ventana visible (ver docs/*.webp).
- Tarjetas de modo sin la barra técnica "Objective 0.7"; queda nombre, formato y frase de victoria.
- Sidebar de 224 px; sin las palabras sandbox/simulation en la cara principal.
- Captura de combate: no disponible; el frame real terminó en Idle Disconnect.

## Proceso y ventanas (cierre)

- Regla aplicada: después del aviso del dueño no se abrió ninguna ventana ni se lanzó `VANTA.exe`, `python -m vanta.ui` ni ningún script de UI.
- Verificación final con `Get-CimInstance Win32_Process`: no hay procesos `VANTA.exe` ni Python del proyecto. Solo quedan dos `pythonw.exe` ajenos al proyecto (`zen_guard.py` y `warp_keeper.py`).
- Capturas: las ocho imágenes de `docs/*.webp` se generaron antes del aviso; no se volvió a ejecutar el capturador después.
- Suite: `scripts/headless_suite.py` ejecutó **1234 tests, 3 skipped, OK**. La suite Tk completa no se ejecutó después del aviso por la prohibición absoluta de ventanas.
- Ruff: limpio.
- Limitación central: **0/4 partidas reales**. El bot detecta el lobby y pulsa PLAY, pero el juego no acepta los taps de recuperación; no hay victorias, copas ni daño que reportar.

## Tanda input (2026-12-09)

- Se agregó `ScrcpyControl`: servidor `scrcpy-server` independiente en
  `app_process`, sin video ni audio, y socket de control en `127.0.0.1`.
  Los toques usan el mensaje de 32 bytes de scrcpy 5.0.1. Pruebas nuevas
  verifican el handshake, el mensaje de toque, la tecla y el fallback.
- El bot intenta scrcpy primero y solo usa `input touchscreen tap/swipe` si
  el servidor no arranca. `input tap` ya no es el camino principal.
- **No se pudo probar un toque real**: la instancia de MuMu está detenida.
  Al lanzarla en un escritorio privado, MuMu devolvió
  `VERR_NEM_VM_CREATE_FAILED` y no abrió ADB. No hay dispositivo para
  comparar `adb shell input`, `input touchscreen`, scrcpy ni sendevent.
- Por eso: **0/4 partidas, 0 toques aceptados, 0 copas**. No se inventan
  números.
- El primer lanzamiento en escritorio privado no mostró ventana. El segundo
  sí abrió `Android Device` en el escritorio normal; se cerró de inmediato.
  Ver la incidencia al final. No se lanzó VANTA ni un script de UI.

### Incidencia de ventana (obligatoria)

- En un segundo intento de arrancar MuMu en un escritorio privado, la ventana
  `Android Device` apareció en el escritorio normal. El proceso padre no
  heredó el escritorio privado.
- Se detectó de inmediato: `hide_window`, `shutdown` y cierre de los procesos
  hijos. La ventana ya no está abierta. No se repitió el intento.
- Esto viola la regla de cero ventanas. Queda anotado; el arranque del
  emulador no se vuelve a intentar en esta tanda.
- Comando del intento: `MuMuManager.exe control --vmindex 0 --version 12 launch`.
  Resultado: `launch_err_code: -6805`, `VERR_NEM_VM_CREATE_FAILED`, sin ADB.

## Tanda 2026-12-09: BlueStacks con Hyper-V

- MuMu sigue bloqueado: `VERR_NEM_VM_CREATE_FAILED` con Hyper-V/VBS activo.
  No se tocó Windows ni se pidió reinicio.
- BlueStacks `Pie64` arrancó con Hyper-V y expuso ADB en `emulator-5554`
  (antes `127.0.0.1:5555`). Brawl Stars estaba instalado.
- La ventana se mantuvo fuera de pantalla con el guard WinEvent. No se abrió
  VANTA ni una UI de Python.
- Toque probado: `input tap` cerró el diálogo de compra; `input touchscreen
  tap` volvió del Brawl Pass; scrcpy control hizo tap tras el reintento de
  handshake. Pruebas en `captures/audit/tap-input.png`,
  `captures/audit/touchscreen-back.png` y `captures/audit/scrcpy-control3.png`.
- Partidas reales: 4 iniciadas. Dos paneles confirmados:
  - Trio Showdown, Rank 3, +3 copas: `captures/audit/result-rank3.png`.
  - Trio Showdown, Rank 4, -1 copa: `captures/audit/result-rank4.png`.
  - Brawl Hockey: dos partidas más jugadas por el bot; el panel no se capturó
    porque el ciclo perdió la pantalla y se detuvo. Logs
    `logs/live-bluestacks8.jsonl` y `logs/live-bluestacks9.jsonl`.
- El clasificador ahora acepta el HUD de partida (`Teams left` + joystick)
  cuando la barra del jugador queda oculta en un arbusto. El stage se mantiene
  en MATCH 30 frames sin barra. Una pantalla de Brawl Pass se nombra antes del
  escaneo de barras para que su progreso verde no abra el gate de input.
- 106 pruebas enfocadas verdes y ruff limpio. La suite completa no se completó:
  sus pruebas de emulador intentan relanzar MuMu y se cortaron. No se afirma
  que la suite completa esté verde.
- Pendiente del dueño: cerrar la transacción pendiente de Google Play en
  BlueStacks (`Please wait. Transaction is pending.`). Esa capa tapa el lobby
  y hace que algunos taps caigan en Brawl Pass.


## Tanda MuMu (2026-12-09)

MuMu arrancó con ADB `127.0.0.1:16384` y la ventana quedó fuera de pantalla.
El input que funcionó fue `adb shell input touchscreen tap` con coordenadas del
frame 1920x1080. El servidor de control de scrcpy de este build mapeó un toque
de PLAY al menú superior derecho y abrió "Exit Brawl Stars?"; por eso el farm
usa la vía ADB.

| Hora | Modo | Brawler | Resultado | Copas | Panel |
| --- | --- | --- | --- | ---: | --- |
| 2026-12-09 00:00 | Brawl Ball | Hank | WIN | +10 | `captures/audit/panel-01-victory.png` |
| 2026-12-09 00:04 | Brawl Ball | Hank | LOSS | -1 | `captures/audit/panel-02-defeat.png` |
| 2026-12-09 00:20 | Brawl Ball | Hank | WIN (sin panel) | +10 (aviso del lobby) | no |
| 2026-12-09 00:30 | Brawl Ball | Hank | abierta | n/d | no (Idle Disconnect) |

- Paneles confirmados: **2 de 4**. La tercera victoria se vio en el aviso
  `+10` del lobby, pero el panel no se capturó; no se cuenta como panel.
- La cuarta partida terminó en `Idle Disconnect` porque el bot no llegó a
  mover al personaje a tiempo.
- No se inventan kills, daño ni copas antes/después: el campo queda `n/d`
  cuando el panel no lo firma.
- Auto-learning: el ciclo completo no llegó a cerrar una partida con el panel
  detectado, así que esta tanda no añadió una fila nueva al archivo de
  aprendizaje. La captura y el registro están implementados, pero no se
  ejercitaron de punta a punta.

### Intentos posteriores (misma tanda)

- 00:36 partida en Brawl Ball: el marcador llegó a 0-1 y terminó en
  `Idle Disconnect`; no hubo panel de resultado.
- 00:39 y 00:41: el ciclo volvió a caer en `Idle Disconnect` y el daemon
  reinició el live. El tap de RELOAD a `(634,626)` sí devolvió al lobby.
- 00:44: el juego quedó en `Cannot Rejoin Battle` al 50%; RELOAD devolvió al
  lobby.
- Copas reales al cerrar: **15757** (el último intento perdió 1).
- El auto-restart del daemon funciona, pero el ciclo full-auto todavía no
  aguanta horas: pierde el hilo entre resultado, respawn y diálogos. Se
  detuvo el daemon para no seguir regalando copas.


## Farm automático (ciclo nuevo)

| Hora | Modo | Brawler | Resultado | Panel | Copas | Fallo |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-09 01:00:58 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:01:58 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:06:38 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:07:27 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:07:33 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:07:47 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:08:00 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:13:11 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:13:56 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:02 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:06 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:13 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:17:34 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:18:29 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:20:18 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:21:04 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:23:44 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:27:21 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:31:28 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:32:17 | auto | hank | unknown | no | n/d | match_unknown |


## Prueba de resistencia (60 min, 2026-12-09)

- Inicio del live loop: **01:31:15**. Modo: **Brawl Ball** (Sunny Soccer).
- Primera partida perdida: **01:32:08**, a los **53 s**, estado
  `lobby_without_panel`. El panel no se confirmo; se cerro como `n/d`, no como
  derrota.
- Segunda partida: **01:33:29**, a los **2 min 14 s**, estado `MATCH -> unknown`.
- El ciclo se quedo en **PICK** (`brawler_select` oscilando con `lobby`). La
  ultima marca del live es **01:34:47** (3 min 32 s); lo detuve yo, no murio
  solo. No llego a 60 minutos.
- Partidas registradas en la corrida: 2; paneles confirmados: **0**.
- Paneles perdidos: **100 % (0/20 en el historico del ciclo)**.
- Estado que mas falla: **disconnect (10/20)**, luego `lobby_without_panel` (9)
  y `match_unknown` (1).
- Copas reales antes/despues: **15757 / 15757**, neto **0**. No se inventaron copas.
- El daemon auto-reinicia, pero el ciclo no aguanta horas. `VANTA Farm` sigue
  **Disabled**.
| 2026-12-09 02:36:34 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 02:38:02 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:38:39 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:39:28 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:46:37 | auto | hank | unknown | no | n/d | lobby_without_panel |


## Tanda PICK / OCR / renderer (2026-12-09, 02:20-03:00)

### Resultado corto

- **10 minutos limpios: no.** No hubo una corrida que completara 10 minutos sin
  stuck ni pantalla de tienda. La corrida mas larga de esta tanda fue de **180 s**
  (test10), pero con falsos `disconnect` y sin panel confirmado; las corridas
  posteriores se detuvieron a los **42-60 s** al quedar en una oferta o en el
  Brawl Pass. No se lanzo la prueba de 60 minutos.
- **PICK: no resuelto en vivo.** El detector marco `pick_ready=True` una vez
  sobre una captura real (`captures/audit/test16-now.png`, accion 0.808/0.878),
  pero ninguna corrida logro un `pick_confirm` real: el ciclo llego a la
  pantalla, no la reconocio a tiempo y el `confirm_timeout` hizo BACK. Sigue
  como el bloqueo principal.
- **Copas OCR:** lobby `15757` validado en `back5`, `final-lobby3` y
  `lobby-now3`; panel `+0` validado en `after-match-wait` y `+10` en
  `farm-test2-2`. En vivo no se confirmo ningun panel, asi que el porcentaje de
  panel leido de esta tanda es **0 %**; las copas de lobby si se leyeron antes
  de cada intento de PLAY.
- **Capturas malas:** test11 conto **26+** frames negros y entro en un bucle de
  recarga cada 3 frames. Se corrigio con espera de 20 s y maximo 3 recargas;
  no se volvio a medir en una corrida limpia.
- **Renderer:** la recarga por `force-stop` no recuperaba la SurfaceView negra;
  **HOME + relanzar Brawl Stars** si la recupero. El guard ahora hace eso, con
  cooldown y limite de 3.
- **Tienda / Brawl Pass:** un tap de PLAY cayo sobre una pagina de Brawl Pass y
  abrio la hoja de compra. Se cerro con BACK/X y se pararon `com.android.vending`
  y `com.google.android.gms` cuando Google Play mostro "Transaction is pending".
  **No se confirmo ninguna compra; las gemas siguen en 190.** Incidente en
  `logs/purchase-incidents.jsonl`.
- **Tarea `VANTA Farm`: Disabled** (verificado con `schtasks /query`). No se
  reactivo porque los 60 minutos no pasaron.
- **Suite:** 1269 headless en verde, 3 skipped; ruff limpio. La suite completa
  con Tk no se abrio por la regla de cero ventanas.

### Que necesita el dueno

1. Una pantalla PICK limpia y estable (captura + coordenada del boton) para
   cerrar el unico culpable que sigue abierto.
2. Decidir si se acepta que el bot cierre ofertas automaticas (Starr Drop,
   Buffies, UNLOCK A RANDOM BRAWLER) con BACK/X; hoy solo las bloquea y se
   queda esperando.
3. Probar 10 minutos en una sesion sin ofertas pendientes y, solo si pasa,
   los 60 minutos.

### Nota honesta: 3/10

La seguridad mejoro: ya no se confunde una pagina de Brawl Pass con una
partida y el PLAY usa un punto medido dentro del boton. Pero el ciclo no
complete 10 minutos, PICK no se verifico en vivo y el panel no se leyo en
ninguna partida real de esta tanda. No es un farm autonomo todavia.
| 2026-12-09 03:59:28 | auto | hank | unknown | no | n/d | match_unknown |
| 2026-12-09 04:06:58 | auto | hank | unknown | no | +0 | result_timeout |
| 2026-12-09 04:11:02 | auto | hank | defeat | no | -6 | result_timeout |
| 2026-12-09 13:09:52 | brawl_ball | bull | defeat | no | n/d | result_timeout |
| 2026-12-09 13:20:00 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:21:15 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:23:34 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:29:50 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:30:32 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 13:31:42 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:39:19 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:45:04 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 14:47:30 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 14:49:15 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:50:27 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 14:51:27 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:52:05 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:57:14 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:00:50 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 15:01:17 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:03:55 | brawl_ball | bull | unknown | si | n/d | - |
| 2026-12-09 15:04:48 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:05:36 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:12:05 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:12:38 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 22:35:26 | auto | bull | unknown | no | n/d | match_unknown |
| 2026-12-09 23:25:44 | auto | bull | unknown | no | n/d | unknown |
| 2026-12-10 00:32:08 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:51:33 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:51:45 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:54:02 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 02:38:46 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 02:40:06 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 03:07:52 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 03:45:19 | auto | bull | unknown | no | n/d | panel |
| 2026-12-10 04:44:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 04:46:44 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 04:49:02 | auto | bull | unknown | si | n/d | - |
| 2026-12-10 04:51:18 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:01:22 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:03:26 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 06:07:26 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:21:00 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:37:25 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:41:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:43:00 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:52:31 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:53:39 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:55:02 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 06:56:31 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:58:28 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 06:59:38 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:16:56 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 07:17:57 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:20:13 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:23:05 | auto | bull | draw | si | n/d | - |
| 2026-12-10 07:27:00 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:29:58 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:51:00 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 07:52:11 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:54:15 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:59:21 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 08:01:36 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 08:02:31 | auto | bull | unknown | no | +0 | lobby_without_panel |
| 2026-12-10 08:08:58 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 08:39:46 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 08:41:40 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 08:44:25 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:11:46 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:14:05 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 09:16:56 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 09:25:18 | auto | bull | victory | si | n/d | - |
| 2026-12-10 09:26:41 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 09:29:29 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:50:05 | auto | bull | victory | si | +0 | - |
| 2026-12-10 09:53:52 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 10:43:12 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 10:48:39 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 11:11:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 11:24:56 | auto | bull | victory | no | n/d | panel |
| 2026-12-10 11:37:58 | auto | bull | victory | si | n/d | - |
| 2026-12-10 11:43:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:11:30 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:33:47 | auto | bull | unknown | no | n/d | lobby_without_panel |
| 2026-12-10 12:36:21 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:37:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:42:26 | auto | bull | victory | si | n/d | - |
| 2026-12-10 12:56:12 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 14:44:50 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 14:46:38 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 14:58:57 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 16:17:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 16:23:11 | auto | bull | victory | si | n/d | - |
| 2026-12-10 16:28:27 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 16:33:27 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:36:38 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:39:01 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:45:29 | auto | bull | defeat | si | n/d | - |
| 2026-12-10 16:47:25 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:52:28 | auto | bull | defeat | si | n/d | - |
