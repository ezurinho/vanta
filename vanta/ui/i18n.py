"""The words the shell says, in more than one language.

Only the shell is translated: the menu, the page headers, the Debug page's
headings and copied report, and the language strip follow the chosen language,
because those are what someone reads before they know what any of it means.
The command line stays in English, because its output is the product's
documentation.

A language is a code in LANGUAGES; an unknown code uses the default language,
a missing string falls back to English and then to the key, so a missing
string is a visible key, never a crash.
"""
from __future__ import annotations

import string

LANGUAGES = {
    "es": "Espa\u00f1ol",
    "en": "English",
    "pt": "Portugu\u00eas",
}

DEFAULT_LANGUAGE = "en"

STRINGS = {
    # ---- navigation
    "nav.home": {"es": "Inicio", "en": "Home", "pt": "In\u00edcio"},
    "nav.dashboard": {"es": "Dashboard", "en": "Dashboard", "pt": "Painel"},
    "nav.queue": {"es": "Modos", "en": "Queue", "pt": "Modos"},
    "nav.brawlers": {"es": "Brawlers", "en": "Brawlers", "pt": "Brawlers"},
    "nav.playstyles": {"es": "Playstyles", "en": "Playstyles", "pt": "Playstyles"},
    "nav.history": {"es": "Historial", "en": "History", "pt": "Hist\u00f3rico"},
    "nav.profile": {"es": "Perfil", "en": "Profile", "pt": "Perfil"},
    "nav.logs": {"es": "Registros", "en": "Logs", "pt": "Registros"},
    "nav.settings": {"es": "Ajustes", "en": "Settings", "pt": "Configura\u00e7\u00f5es"},
    "nav.debug": {"es": "Debug", "en": "Debug", "pt": "Debug"},
    "nav.updates": {"es": "Actualizaciones", "en": "Updates",
                     "pt": "Atualiza\u00e7\u00f5es"},

    # ---- page headers
    "page.home.title": {"es": "Inicio", "en": "Home", "pt": "In\u00edcio"},
    "page.home.sub": {
        "es": "Un bot\u00f3n. El resto est\u00e1 cuando lo necesitas.",
        "en": "One button. The rest is there when you need it.",
        "pt": "Um bot\u00e3o. O resto est\u00e1 l\u00e1 quando voc\u00ea precisa."},
    "page.dashboard.title": {"es": "Dashboard", "en": "Dashboard", "pt": "Painel"},
    "page.dashboard.sub": {
        "es": "La sesi\u00f3n, el campo en vivo y la cola en una pantalla.",
        "en": "The session, the live field and the queue in one screen.",
        "pt": "A sess\u00e3o, o campo ao vivo e a fila em uma tela."},
    "page.queue.title": {"es": "Modos", "en": "Queue", "pt": "Modos"},
    "page.queue.sub": {
        "es": "Los 20 modos, en el orden del cerebro. Elige el siguiente.",
        "en": "The 20 modes, in the brain's own order. Pick the next.",
        "pt": "Os 20 modos, na ordem do c\u00e9rebro. Escolha o pr\u00f3ximo."},
    "page.queue.count": {"es": "%d modos", "en": "%d modes", "pt": "%d modos"},
    "page.brawlers.title": {"es": "Brawlers", "en": "Brawlers", "pt": "Brawlers"},
    "page.brawlers.sub": {
        "es": "La elecci\u00f3n autom\u00e1tica, por qu\u00e9 encaja y los {n} brawlers.",
        "en": "The auto pick, why it fits and the {n}-brawler roster.",
        "pt": "A escolha autom\u00e1tica, por que encaixa e os {n} brawlers."},
    "page.playstyles.title": {"es": "Playstyles", "en": "Playstyles", "pt": "Playstyles"},
    "page.playstyles.sub": {
        "es": "El archivo activo se carga una vez, al empezar la sesi\u00f3n.",
        "en": "The active file is loaded once, at the start of a session.",
        "pt": "O arquivo ativo \u00e9 carregado uma vez, no in\u00edcio da sess\u00e3o."},
    "page.history.title": {"es": "Historial", "en": "History", "pt": "Hist\u00f3rico"},
    "page.history.sub": {
        "es": "Cada sesi\u00f3n, su resultado y sus n\u00fameros.",
        "en": "Every session, its result and its numbers.",
        "pt": "Cada sess\u00e3o, seu resultado e seus n\u00fameros."},
    "page.profile.title": {"es": "Perfil", "en": "Profile", "pt": "Perfil"},
    "page.profile.sub": {
        "es": "Cada sesi\u00f3n terminada deja un resultado que la elecci\u00f3n "
              "autom\u00e1tica usa.",
        "en": "Every finished session leaves a result the auto pick can use.",
        "pt": "Cada sess\u00e3o conclu\u00edda deixa um resultado que a escolha autom\u00e1tica usa."},
    "page.logs.title": {"es": "Registros", "en": "Logs", "pt": "Registros"},
    "page.logs.sub": {
        "es": "Escrito mientras el motor corre, lo m\u00e1s nuevo al final.",
        "en": "Written while the engine runs, newest at the bottom.",
        "pt": "Escrito enquanto o motor roda, o mais novo no fim."},
    "page.settings.title": {"es": "Ajustes", "en": "Settings", "pt": "Configura\u00e7\u00f5es"},
    "page.settings.sub": {
        "es": "La sesi\u00f3n, el motor y la carpeta de datos; el resto por defecto.",
        "en": "The session, the engine and the data folder; the rest are defaults.",
        "pt": "A sess\u00e3o, o motor e a pasta de dados; o resto \u00e9 padr\u00e3o."},
    # ---- the debug page: the sandbox's own report, with no credentials
    "page.debug.title": {"es": "Debug", "en": "Debug", "pt": "Debug"},
    "page.debug.sub": {
        "es": "Lo que el sandbox hace ahora: el motor, los archivos y el "
              "\u00faltimo cuadro.",
        "en": "What the sandbox is doing now: the engine, the files and the "
              "last frame.",
        "pt": "O que o sandbox faz agora: o motor, os arquivos e o \u00faltimo "
              "quadro."},
    "page.updates.title": {"es": "Actualizaciones", "en": "Updates",
                            "pt": "Atualiza\u00e7\u00f5es"},
    "page.updates.sub": {
        "es": "Qu\u00e9 versi\u00f3n tienes, qu\u00e9 publica el repositorio y qu\u00e9 "
              "se aplicar\u00e1 al reiniciar.",
        "en": "What you have, what the repository publishes and what will "
              "apply on restart.",
        "pt": "O que voc\u00ea tem, o que o reposit\u00f3rio publica e o que ser\u00e1 "
              "aplicado ao reiniciar."},

    # ---- updates: a state line, one row of facts and a policy
    "updates.current": {"es": "Instalada", "en": "Installed",
                         "pt": "Instalada"},
    "updates.latest": {"es": "\u00daltima", "en": "Latest", "pt": "\u00daltima"},
    "updates.published": {"es": "Publicada", "en": "Published",
                           "pt": "Publicada"},
    "updates.repo": {"es": "Repositorio", "en": "Repository",
                      "pt": "Reposit\u00f3rio"},
    "updates.status": {"es": "ESTADO", "en": "STATUS", "pt": "ESTADO"},
    "updates.changes": {"es": "CAMBIOS", "en": "CHANGELOG", "pt": "MUDAN\u00c7AS"},
    "updates.mode": {"es": "ACTUALIZACIONES", "en": "UPDATES",
                      "pt": "ATUALIZA\u00c7\u00d5ES"},
    "updates.mode.notify": {"es": "Solo avisar", "en": "Notify only",
                             "pt": "Apenas avisar"},
    "updates.mode.stage": {"es": "Descargar al reiniciar",
                            "en": "Download for restart",
                            "pt": "Baixar para reiniciar"},
    "updates.mode.hint": {
        "es": "Solo avisar comprueba. Descargar al reiniciar verifica el zip "
              "y lo guarda hasta el pr\u00f3ximo arranque; nada se aplica con una "
              "partida en curso o el bot armado.",
        "en": "Notify only checks. Download for restart verifies the zip and "
              "keeps it until the next start; nothing is applied during a "
              "session or while the bot is armed.",
        "pt": "Apenas avisar verifica. Baixar para reiniciar valida o zip e "
              "o guarda at\u00e9 a pr\u00f3xima abertura; nada \u00e9 aplicado com uma "
              "partida em curso ou o bot armado."},
    "updates.check": {"es": "Comprobar", "en": "Check now",
                       "pt": "Verificar"},
    "updates.check_again": {"es": "Comprobar de nuevo", "en": "Check again",
                             "pt": "Verificar de novo"},
    "updates.checking": {"es": "Consultando GitHub", "en": "Checking GitHub",
                          "pt": "Verificando GitHub"},
    "updates.download": {"es": "Descargar actualizaci\u00f3n",
                          "en": "Download update",
                          "pt": "Baixar atualiza\u00e7\u00e3o"},
    "updates.downloading": {"es": "Descargando", "en": "Downloading",
                             "pt": "Baixando"},
    "updates.restart": {"es": "Reiniciar VANTA", "en": "Restart VANTA",
                         "pt": "Reiniciar VANTA"},
    "updates.downloading_note": {
        "es": "Descargando y comprobando el SHA-256. Todav\u00eda no se aplica nada.",
        "en": "Downloading and checking the SHA-256. Nothing is applied yet.",
        "pt": "Baixando e conferindo o SHA-256. Nada foi aplicado ainda."},
    "updates.ready_note": {
        "es": "Descargada y verificada. Se aplica en el pr\u00f3ximo arranque.",
        "en": "Downloaded and verified. It is applied the next time VANTA "
              "starts.",
        "pt": "Baixada e verificada. Ser\u00e1 aplicada na pr\u00f3xima abertura."},
    "updates.error": {"es": "Error de actualizaci\u00f3n", "en": "Update error",
                       "pt": "Erro de atualiza\u00e7\u00e3o"},
    "updates.no_changelog": {
        "es": "La release no publica cambios.",
        "en": "The release does not publish a changelog.",
        "pt": "A release n\u00e3o publica mudan\u00e7as."},
    "updates.notice_available": {"es": "Actualizaci\u00f3n {version}",
                                 "en": "Update {version}",
                                 "pt": "Atualiza\u00e7\u00e3o {version}"},
    "updates.notice_downloading": {"es": "Descargando {percent}%",
                                    "en": "Downloading {percent}%",
                                    "pt": "Baixando {percent}%"},
    "updates.notice_ready": {"es": "Reinicia para actualizar",
                              "en": "Restart to update",
                              "pt": "Reinicie para atualizar"},
    "updates.state.idle": {"es": "Sin comprobar", "en": "Not checked yet",
                            "pt": "Ainda n\u00e3o verificado"},
    "updates.state.checking": {"es": "Consultando GitHub",
                                "en": "Checking GitHub",
                                "pt": "Verificando GitHub"},
    "updates.state.uptodate": {"es": "Al d\u00eda", "en": "Up to date",
                                "pt": "Atualizado"},
    "updates.state.available": {"es": "Hay una versi\u00f3n nueva",
                                 "en": "A new version is available",
                                 "pt": "H\u00e1 uma vers\u00e3o nova"},
    "updates.state.downloading": {"es": "Descargando", "en": "Downloading",
                                   "pt": "Baixando"},
    "updates.state.ready": {"es": "Lista para reiniciar",
                             "en": "Ready to restart",
                             "pt": "Pronta para reiniciar"},
    "updates.state.error": {"es": "Error", "en": "Error", "pt": "Erro"},

    # ---- start screen
    "home.tagline": {
        "es": "Brawl Stars \u00b7 granja de copas",
        "en": "Brawl Stars \u00b7 trophy farm",
        "pt": "Brawl Stars \u00b7 farm de trof\u00e9us"},
    # ---- the greeting: the part of the day, then the account if it has
    # one. Four names and not three: 22 h is night, not evening.
    "home.greeting.morning": {"es": "Buenos días", "en": "Good morning",
                              "pt": "Bom dia"},
    "home.greeting.afternoon": {"es": "Buenas tardes",
                                "en": "Good afternoon", "pt": "Boa tarde"},
    "home.greeting.evening": {"es": "Buenas noches", "en": "Good evening",
                              "pt": "Boa noite"},
    "home.greeting.night": {"es": "Buenas noches", "en": "Good night",
                            "pt": "Boa noite"},
    "home.greeting.named": {"es": "{greeting}, {name}",
                            "en": "{greeting}, {name}",
                            "pt": "{greeting}, {name}"},
    # ---- the band: what the next press will play, in four readings
    "home.mode": {"es": "MODO", "en": "MODE", "pt": "MODO"},
    "home.band.pick": {"es": "ELEGIDO", "en": "PICK", "pt": "ESCOLHIDO"},
    "home.band.queue": {"es": "COLA", "en": "QUEUE", "pt": "FILA"},
    "home.band.playstyle": {"es": "ESTILO", "en": "PLAYSTYLE",
                            "pt": "ESTILO"},
    "home.queued": {"es": "{count} modos", "en": "{count} modes",
                    "pt": "{count} modos"},
    # ---- the rail: the queue the band counts, one mode at a time
    "home.next": {"es": "SIGUIENTE", "en": "NEXT", "pt": "SEGUINTE"},
    "home.queue.position": {"es": "{i} de {n}", "en": "{i} of {n}",
                            "pt": "{i} de {n}"},
    "home.ready": {"es": "Listo", "en": "Ready", "pt": "Pronto"},
    "home.running": {"es": "En marcha", "en": "Running", "pt": "Em execu\u00e7\u00e3o"},
    "home.paused": {"es": "En pausa", "en": "Paused", "pt": "Em pausa"},
    "home.start": {"es": "Empezar", "en": "Start", "pt": "Iniciar"},
    "home.stop": {"es": "Parar", "en": "Stop", "pt": "Parar"},
    # ---- the dashboard's cards: the screen a user looks at most
    "card.session": {"es": "SESI\u00d3N", "en": "SESSION", "pt": "SESS\u00c3O"},
    "card.situation": {"es": "SITUACI\u00d3N", "en": "SITUATION",
                       "pt": "SITUA\u00c7\u00c3O"},
    "card.live": {"es": "CAMPO EN VIVO", "en": "LIVE FIELD",
                  "pt": "CAMPO AO VIVO"},
    "card.queue": {"es": "COLA", "en": "QUEUE", "pt": "FILA"},
    "session.clock": {"es": "reloj de la partida", "en": "match clock",
                      "pt": "rel\u00f3gio da partida"},
    "session.goals": {"es": "GOLES", "en": "GOALS", "pt": "GOLS"},
    "session.goal": {"es": "GOL", "en": "GOAL", "pt": "GOL"},
    "session.of_clock": {"es": "de {clock}", "en": "of {clock}", "pt": "de {clock}"},
    "session.open": {"es": "sesión", "en": "session", "pt": "sessão"},
    "session.note": {"es": "Sesi\u00f3n local \u00b7 sin telemetr\u00eda",
                     "en": "Local session \u00b7 no telemetry",
                     "pt": "Sess\u00e3o local \u00b7 sem telemetria"},
    "session.space": {"es": "espacio", "en": "space", "pt": "espa\u00e7o"},
    "session.space_hint": {"es": "empezar / parar", "en": "start / stop",
                           "pt": "iniciar / parar"},
    "session.close_hint": {
        "es": "Tab llega a Cerrar VANTA",
        "en": "Tab reaches Close VANTA",
        "pt": "Tab chega a Fechar VANTA"},
    "state.won": {"es": "Ganada", "en": "Won", "pt": "Vencida"},
    "state.lost": {"es": "Perdida", "en": "Lost", "pt": "Perdida"},
    "state.open": {"es": "Abierta", "en": "Open", "pt": "Aberta"},
    "state.retrying": {"es": "Reintentando", "en": "Retrying",
                       "pt": "Tentando de novo"},
    "state.failed": {"es": "Fallida", "en": "Failed", "pt": "Falhou"},
    "state.stalled": {"es": "Estancada", "en": "Stalled", "pt": "Parada"},
    "state.close_app": {"es": "Cerrar VANTA", "en": "Close VANTA",
                        "pt": "Fechar VANTA"},
    "state.stopping": {"es": "Deteniendo", "en": "Stopping",
                       "pt": "Parando"},
    "badge.stopping": {"es": "Parando", "en": "Stopping",
                       "pt": "Parando"},
    "state.retry": {"es": "Reintento", "en": "Retry", "pt": "Retentar"},
    "badge.idle": {"es": "INACTIVO", "en": "IDLE", "pt": "INATIVO"},
    "badge.live": {"es": "EN VIVO", "en": "LIVE", "pt": "AO VIVO"},
    "badge.paused": {"es": "EN PAUSA", "en": "PAUSED", "pt": "EM PAUSA"},
    "badge.retry": {"es": "REINTENTO", "en": "RETRY", "pt": "RETENTAR"},
    "badge.fail": {"es": "FALLA", "en": "FAIL", "pt": "FALHA"},
    "badge.stall": {"es": "PARADA", "en": "STALL", "pt": "PARADA"},
    "month.1": {"es": "ene", "en": "Jan", "pt": "jan"},
    "month.2": {"es": "feb", "en": "Feb", "pt": "fev"},
    "month.3": {"es": "mar", "en": "Mar", "pt": "mar"},
    "month.4": {"es": "abr", "en": "Apr", "pt": "abr"},
    "month.5": {"es": "may", "en": "May", "pt": "mai"},
    "month.6": {"es": "jun", "en": "Jun", "pt": "jun"},
    "month.7": {"es": "jul", "en": "Jul", "pt": "jul"},
    "month.8": {"es": "ago", "en": "Aug", "pt": "ago"},
    "month.9": {"es": "sep", "en": "Sep", "pt": "set"},
    "month.10": {"es": "oct", "en": "Oct", "pt": "out"},
    "month.11": {"es": "nov", "en": "Nov", "pt": "nov"},
    "month.12": {"es": "dic", "en": "Dec", "pt": "dez"},
    "badge.win": {"es": "VICTORIA", "en": "WIN", "pt": "VIT\u00d3RIA"},
    "badge.loss": {"es": "DERROTA", "en": "LOSS", "pt": "DERROTA"},
    "badge.open": {"es": "ABIERTA", "en": "OPEN", "pt": "ABERTA"},
    "stage.match": {"es": "Pensando", "en": "Thinking", "pt": "Pensando"},
    "stage.result": {"es": "Resultado", "en": "Result", "pt": "Resultado"},
    "stage.lobby": {"es": "Lobby", "en": "Lobby", "pt": "Lobby"},
    "stage.idle": {"es": "Inactivo", "en": "Idle", "pt": "Inativo"},
    "rail.source": {"es": "Código fuente", "en": "Source code",
                     "pt": "Código-fonte"},
    "rail.play": {"es": "JUGAR", "en": "PLAY", "pt": "JOGAR"},
    "rail.system": {"es": "SISTEMA", "en": "SYSTEM", "pt": "SISTEMA"},
    "rail.license": {"es": "Licencia MIT", "en": "MIT license",
                      "pt": "Licença MIT"},
    "rail.local": {"es": "Local", "en": "Local", "pt": "Local"},
    "situation.objective": {"es": "Objetivo", "en": "Objective",
                            "pt": "Objetivo"},
    "situation.threat": {"es": "Amenaza", "en": "Threat", "pt": "Amea\u00e7a"},
    "situation.health": {"es": "Salud", "en": "Health", "pt": "Vida"},
    "situation.super": {"es": "S\u00faper", "en": "Super", "pt": "Super"},
    "situation.waiting": {
        "es": "inicia una sesi\u00f3n para leer el campo",
        "en": "start a session to read the field",
        "pt": "inicie uma sess\u00e3o para ler o campo"},
    "situation.tiles": {"es": "%.1f casillas al objetivo",
                        "en": "%.1f tiles to the objective",
                        "pt": "%.1f casas at\u00e9 o objetivo"},
    "situation.held": {"es": "retenido: %s", "en": "held: %s",
                       "pt": "retido: %s"},
    "situation.meters": {"es": "Salud %s  \u00b7  Munici\u00f3n %s  \u00b7  Presi\u00f3n %s%s",
                         "en": "Health %s  \u00b7  Ammo %s  \u00b7  Pressure %s%s",
                         "pt": "Vida %s  \u00b7  Muni\u00e7\u00e3o %s  \u00b7  Press\u00e3o %s%s"},
    "queue.edit": {"es": "Editar", "en": "Edit", "pt": "Editar"},
    "objective.basket": {"es": "CANASTA", "en": "BASKET", "pt": "CESTA"},
    "objective.trophy": {"es": "TROFEO", "en": "TROPHY", "pt": "TROF\u00c9U"},
    "objective.wipeout": {"es": "LIMPIEZA", "en": "WIPEOUT", "pt": "LIMPEZA"},
    "objective.survive": {"es": "SOBREVIVE", "en": "SURVIVE", "pt": "SOBREVIVE"},
    "objective.boss": {"es": "JEFE", "en": "BOSS", "pt": "CHEFE"},
    "objective.stars": {"es": "ESTRELLAS", "en": "STARS", "pt": "ESTRELAS"},
    "objective.safe": {"es": "CAJA", "en": "SAFE", "pt": "COFRE"},
    "objective.zone": {"es": "ZONA", "en": "ZONE", "pt": "ZONA"},
    "objective.gems": {"es": "GEMAS", "en": "GEMS", "pt": "GEMAS"},
    "objective.ball": {"es": "BAL\u00d3N", "en": "BALL", "pt": "BOLA"},
    "live.goal": {"es": "GOL", "en": "GOAL", "pt": "GOL"},
    "key.space": {"es": "ESPACIO", "en": "SPACE", "pt": "ESPA\u00c7O"},
    "farm.cups": {"es": "Copas hoy", "en": "Cups today", "pt": "Copas hoje"},
    "farm.per_hour": {"es": "Copas por hora", "en": "Cups per hour",
                     "pt": "Copas por hora"},
    "farm.winrate": {"es": "Winrate", "en": "Win rate", "pt": "Winrate"},
    "farm.streak": {"es": "Racha", "en": "Streak", "pt": "Sequência"},
    "farm.brawler": {"es": "Brawler actual", "en": "Current brawler",
                     "pt": "Brawler atual"},
    "farm.waiting": {"es": "\u2014", "en": "\u2014", "pt": "\u2014"},
    "stat.fps": {"es": "Cuadros por segundo", "en": "Frame rate",
                    "pt": "Quadros por segundo"},
    "stat.frames": {"es": "Cuadros", "en": "Frames", "pt": "Quadros"},
    "stat.actions": {"es": "Acciones", "en": "Actions", "pt": "A\u00e7\u00f5es"},
    "stat.errors": {"es": "Errores", "en": "Errors", "pt": "Erros"},
    "weights.objective": {"es": "Objetivo", "en": "Objective", "pt": "Objetivo"},
    "weights.fight": {"es": "Pelea", "en": "Fight", "pt": "Luta"},
    "weights.defend": {"es": "Defiende", "en": "Defend", "pt": "Defende"},
    "weights.survive": {"es": "Sobrevive", "en": "Survive", "pt": "Sobrevive"},
    # ---- the playstyles, the history and the logs
    "playstyles.reload": {"es": "Recargar", "en": "Reload", "pt": "Recarregar"},
    "playstyles.open_folder": {"es": "Abrir carpeta", "en": "Open folder",
                               "pt": "Abrir pasta"},
    "playstyles.active": {"es": "ACTIVO", "en": "ACTIVE", "pt": "ATIVO"},
    "playstyles.use": {"es": "Usar", "en": "Use", "pt": "Usar"},
    "playstyles.no_description": {"es": "Sin descripci\u00f3n",
                                   "en": "No description",
                                   "pt": "Sem descri\u00e7\u00e3o"},
    "playstyles.note": {
        "es": "Sin importaciones, sin archivos, sin red: suelta un .pyla en "
              "%s y recarga. Los archivos incluidos viven en %s.",
        "en": "No imports, no files, no network. Drop a .pyla in "
              "%s and hit reload. Bundled files live in %s.",
        "pt": "Sem importa\u00e7\u00f5es, sem arquivos, sem rede: solta um .pyla "
              "em %s e recarrega. Os arquivos inclu\u00eddos vivem em %s."},
    "history.sessions": {"es": "Sesiones", "en": "Sessions", "pt": "Sess\u00f5es"},
    "history.recorded": {"es": "Grabado", "en": "Recorded", "pt": "Gravado"},
    "history.frames": {"es": "Cuadros", "en": "Frames", "pt": "Quadros"},
    "history.disk": {"es": "En disco", "en": "On disk", "pt": "No disco"},
    "history.open_folder": {"es": "Abrir carpeta", "en": "Open folder",
                             "pt": "Abrir pasta"},
    "history.row_meta": {"es": "%s  ·  %s", "en": "%s  ·  %s",
                         "pt": "%s  ·  %s"},
    "history.one_frame": {"es": "1 cuadro", "en": "1 frame",
                           "pt": "1 quadro"},
    "history.goals": {"es": "{count} gol{es}", "en": "{count} goal{s}",
                      "pt": "{count} gol{s}"},
    "history.kills": {"es": "{count} baja{s}", "en": "{count} kill{s}",
                      "pt": "{count} abate{s}"},
    "history.deaths": {"es": "{count} muerte{s}", "en": "{count} death{s}",
                       "pt": "{count} morte{s}"},
    "history.damage": {"es": "{count} de da\u00f1o", "en": "{count} damage",
                       "pt": "{count} de dano"},
    "history.n_frames": {"es": "{count} cuadros", "en": "{count} frames",
                          "pt": "{count} quadros"},
    "logs.clear": {"es": "Limpiar", "en": "Clear", "pt": "Limpar"},
    "logs.open_folder": {"es": "Abrir carpeta", "en": "Open folder",
                          "pt": "Abrir pasta"},
    # ---- the profile page
    "profile.sessions": {"es": "Sesiones", "en": "Sessions", "pt": "Sess\u00f5es"},
    "profile.won": {"es": "Ganadas", "en": "Won", "pt": "Vencidas"},
    "profile.goals": {"es": "Goles", "en": "Goals", "pt": "Gols"},
    "profile.win": {"es": "Tasa de victorias", "en": "Win rate",
                     "pt": "Taxa de vit\u00f3rias"},
    "profile.time": {"es": "Tiempo jugado", "en": "Time played",
                       "pt": "Tempo jogado"},
    "profile.no_matches": {
        "es": "Todav\u00eda no hay partidas terminadas  \u00b7  los paros "
              "tempranos est\u00e1n abiertos, no son derrotas",
        "en": "No finished matches yet  \u00b7 early stops are open, not losses",
        "pt": "Ainda n\u00e3o h\u00e1 partidas terminadas  \u00b7  as paradas "
              "cedo est\u00e3o abertas, n\u00e3o s\u00e3o derrotas"},
    "profile.form": {"es": "FORMA RECIENTE", "en": "RECENT FORM",
                       "pt": "FORMA RECENTE"},
    "profile.win_legend": {"es": "victoria", "en": "win", "pt": "vit\u00f3ria"},
    "profile.loss_legend": {"es": "derrota", "en": "loss", "pt": "derrota"},
    "profile.open_legend": {"es": "abierta", "en": "open", "pt": "aberta"},
    "profile.last": {"es": "\u00faltimas %d", "en": "last %d",
                      "pt": "\u00faltimas %d"},
    "profile.best": {"es": "MEJOR BRAWLER", "en": "BEST BRAWLER",
                      "pt": "MELHOR BRAWLER"},
    "profile.waiting": {"es": "esperando 2 sesiones", "en": "waiting for 2 sessions",
                         "pt": "esperando 2 sess\u00f5es"},
    "profile.edge": {"es": "LA VENTAJA", "en": "THE EDGE", "pt": "A VANTAGEM"},
    "profile.edge_copy": {
        "es": "Un brawler por encima de la tasa de victorias de su modo "
              "rompe los autopicks ajustados y afina el riesgo. Las sesiones "
              "abiertas usan goles.",
        "en": "A brawler above its mode's win rate breaks close auto-pick "
              "calls and tunes risk. Open sessions use goals instead.",
        "pt": "Um brawler acima da taxa de vit\u00f3rias do seu modo quebra "
              "os autopicks apertados e ajusta o risco. As sess\u00f5es abertas "
              "usam gols."},
    "profile.sample": {"es": "Muestra m\u00edn.", "en": "Min. sample",
                       "pt": "Amostra m\u00edn."},
    "profile.sample_value": {"es": "2 sesiones", "en": "2 sessions",
                              "pt": "2 sess\u00f5es"},
    "profile.ranking": {"es": "Tope de ventaja", "en": "Edge cap",
                        "pt": "Teto da vantagem"},
    "profile.ranking_value": {"es": "+6%", "en": "+6%", "pt": "+6%"},
    "profile.risk": {"es": "Tope de riesgo", "en": "Risk cap",
                     "pt": "Teto de risco"},
    "profile.risk_value": {"es": "\u00b18%", "en": "\u00b18%", "pt": "\u00b18%"},
        "profile.pinned": {"es": "Desempate", "en": "Tie-break",
                       "pt": "Desempate"},
    "profile.pinned_value": {"es": "el pin gana", "en": "pin wins",
                               "pt": "o pin vence"},

    "profile.learned": {"es": "LO QUE APRENDI\u00d3 CADA BRAWLER",
                         "en": "WHAT EACH BRAWLER HAS LEARNED",
                         "pt": "O QUE CADA BRAWLER APRENDEU"},
    "profile.coach_note": {
        "es": "Tasa de victorias cuando termina una partida; goles hasta "
              "entonces. La ventaja rompe los empates y afina el riesgo.",
        "en": "Win rate once a match finishes; goals until then. The edge "
              "breaks close calls and nudges risk.",
        "pt": "Taxa de vit\u00f3rias quando uma partida termina; gols at\u00e9 "
              "ent\u00e3o. A vantagem quebra os empates e ajusta o risco."},
    "profile.foot": {"es": "%d brawler%s con datos  \u00b7  top 6 por %s",
                      "en": "%d brawler%s with data  \u00b7  top 6 by %s",
                      "pt": "%d brawler%s com dados  \u00b7  top 6 por %s"},
    "profile.win_label": {"es": "tasa de victorias", "en": "win rate",
                           "pt": "taxa de vit\u00f3rias"},
    "profile.goals_label": {"es": "goles por sesi\u00f3n", "en": "goals per session",
                             "pt": "gols por sess\u00e3o"},
    "profile.no_sessions": {"es": "Todav\u00eda no hay sesiones",
                             "en": "No sessions yet", "pt": "Ainda n\u00e3o h\u00e1 sess\u00f5es"},
    "profile.form_note": {"es": "%d sesi\u00f3n%s%s  \u00b7  las m\u00e1s nuevas primero",
                           "en": "%d session%s%s  \u00b7  newest first",
                           "pt": "%d sess\u00e3o%s%s  \u00b7  as mais novas primeiro"},
    "profile.sandbox_note": {
        "es": "Historial local  \u00b7  W/L de partidas terminadas  \u00b7  el coach "
              "lee lo que ya pas\u00f3, no inventa n\u00fameros",
        "en": "Local history  \u00b7  W/L from finished matches  \u00b7  the coach "
              "reads what happened, it does not invent numbers",
        "pt": "Hist\u00f3rico local  \u00b7  W/L de partidas terminadas  \u00b7  o coach "
              "l\u00ea o que aconteceu, n\u00e3o inventa n\u00fameros"},
    # ---- the settings page
    "settings.session": {"es": "SESI\u00d3N", "en": "SESSION", "pt": "SESS\u00c3O"},
    "settings.play_file": {"es": "ARCHIVO DE JUEGO", "en": "PLAY FILE",
                            "pt": "ARQUIVO DE JOGO"},
    "settings.shortcuts": {"es": "ATAJOS", "en": "SHORTCUTS", "pt": "ATALHOS"},
    "settings.engine": {"es": "MOTOR", "en": "ENGINE", "pt": "MOTOR"},
    "settings.data": {"es": "DATOS", "en": "DATA", "pt": "DADOS"},
    "settings.about": {"es": "ACERCA DE", "en": "ABOUT", "pt": "SOBRE"},
    "settings.record": {"es": "Grabar cada sesi\u00f3n", "en": "Record every session",
                          "pt": "Gravar cada sess\u00e3o"},
    "settings.record_hint": {"es": "JSONL en la carpeta de datos",
                              "en": "JSONL in the data folder",
                              "pt": "JSONL na pasta de dados"},
    "settings.auto_next": {"es": "Siguiente partida autom\u00e1tica",
                            "en": "Auto next match",
                            "pt": "Pr\u00f3xima partida autom\u00e1tica"},
    "settings.auto_next_hint": {"es": "La siguiente partida empieza tras el "
                                        "resultado",
                                  "en": "The next match starts after the result",
                                  "pt": "A pr\u00f3xima partida come\u00e7a ap\u00f3s o "
                                        "resultado"},
    "settings.brawler": {"es": "Brawler", "en": "Brawler", "pt": "Brawler"},
    "settings.auto_pick": {"es": "Elecci\u00f3n autom\u00e1tica", "en": "Auto pick",
                            "pt": "Escolha autom\u00e1tica"},
    "settings.change": {"es": "Cambiar", "en": "Change", "pt": "Mudar"},
    "settings.mode": {"es": "Modo por defecto", "en": "Default mode",
                       "pt": "Modo padr\u00e3o"},
    "settings.playstyle": {"es": "Playstyle activo", "en": "Active playstyle",
                            "pt": "Playstyle ativo"},
    "settings.sandbox": {
        "es": "Sin importaciones, sin archivos, sin red. Se carga una vez al "
              "empezar la sesi\u00f3n.",
        "en": "No imports, no files, no network. Loaded once at "
              "session start.",
        "pt": "Sem importa\u00e7\u00f5es, sem arquivos, sem rede. Carregado uma vez "
              "ao iniciar a sess\u00e3o."},
    "settings.open_folder": {"es": "Abrir carpeta", "en": "Open folder",
                              "pt": "Abrir pasta"},
    "settings.shortcut_start": {"es": "Espacio / P", "en": "Space / P",
                                 "pt": "Espa\u00e7o / P"},
    "settings.shortcut_start_action": {
        "es": "empezar-parar / pausar-seguir",
        "en": "start-stop / pause-resume",
        "pt": "iniciar-parar / pausar-retomar"},
    "settings.shortcut_palette": {"es": "Ctrl K", "en": "Ctrl K", "pt": "Ctrl K"},
    "settings.shortcut_palette_action": {
        "es": "comandos, p\u00e1ginas y cada modo",
        "en": "commands, pages and every mode",
        "pt": "comandos, p\u00e1ginas e cada modo"},
    "settings.shortcut_close": {"es": "Esc", "en": "Esc", "pt": "Esc"},
    "settings.shortcut_close_action": {
        "es": "cerrar la paleta de comandos", "en": "close the command palette",
        "pt": "fechar a paleta de comandos"},
    "settings.shortcut_pages": {"es": "Ctrl 1\u20139 \u00b7 0",
                                 "en": "Ctrl 1\u20139 \u00b7 0",
                                 "pt": "Ctrl 1\u20139 \u00b7 0"},
    "settings.shortcut_pages_action": {
        "es": "ir directo a una p\u00e1gina", "en": "jump straight to a page",
        "pt": "ir direto a uma p\u00e1gina"},
    "settings.simulator": {"es": "Simulador", "en": "Simulator", "pt": "Simulador"},
    "settings.capture": {"es": "Captura", "en": "Screen capture",
                          "pt": "Captura"},
    "settings.detector": {"es": "Modelo detector", "en": "Detector model",
                            "pt": "Modelo detector"},
    "settings.device": {"es": "Dispositivo", "en": "Device", "pt": "Dispositivo"},
    "settings.safety": {
        "es": "Automatizar Brawl Stars rompe los t\u00e9rminos de Supercell y "
              "puede hacer que baneen la cuenta. Usa una cuenta que puedas "
              "perder.",
        "en": "Automating Brawl Stars breaks Supercell's terms and can get "
              "the account banned. Use an account you can lose.",
        "pt": "Automatizar o Brawl Stars quebra os termos da Supercell e "
              "pode causar o ban da conta. Use uma conta que voc\u00ea possa "
              "perder."},
    "settings.not_saved": {"es": "No guardado: %s", "en": "Not saved: %s",
                            "pt": "N\u00e3o salvo: %s"},
    "pick.match": {"es": "%d%% encaje", "en": "%d%% match",
                    "pt": "%d%% encaixe"},
    "engine.active": {"es": "Activo", "en": "Active", "pt": "Ativo"},
    "engine.asking": {
        "es": "Preguntando al gestor de MuMu\u2026",
        "en": "Asking the MuMu manager\u2026",
        "pt": "Perguntando ao gerenciador do MuMu\u2026"},
    "engine.failed": {
        "es": "La consulta al gestor falló; el motor no contestó.",
        "en": "The manager query failed; the engine did not answer.",
        "pt": "A consulta ao gerenciador falhou; o motor não respondeu."},
    "engine.window": {"es": "Ventana lista", "en": "Window ready",
                        "pt": "Janela pronta"},
    "engine.window_adb": {"es": "Ventana + adb listos", "en": "Window + adb ready",
                            "pt": "Janela + adb prontos"},
    "engine.no_capture": {"es": "mss no instalado", "en": "mss not installed",
                            "pt": "mss n\u00e3o instalado"},
    "engine.health": {"es": "Barras de salud en vivo", "en": "Live health bars",
                        "pt": "Barras de vida ao vivo"},
    "engine.models": {"es": "Barras de salud en vivo  \u00b7  %d modelo(s) en disco",
                        "en": "Live health bars  \u00b7  %d model(s) on disk",
                        "pt": "Barras de vida ao vivo  \u00b7  %d modelo(s) em disco"},
    "engine.sim": {"es": "Simulador integrado", "en": "Built-in sim",
                     "pt": "Simulador integrado"},
    "device.offline": {"es": "Emulador offline (%s)",
                        "en": "Emulator offline (%s)",
                        "pt": "Emulador offline (%s)"},
    "device.live": {"es": "En vivo  \u00b7  %s  \u00b7  Brawl Stars en marcha",
                     "en": "Live  \u00b7  %s  \u00b7  Brawl Stars running",
                     "pt": "Ao vivo  \u00b7  %s  \u00b7  Brawl Stars em execu\u00e7\u00e3o"},
    "device.closed": {"es": "Dispositivo listo  \u00b7  Brawl Stars cerrado",
                       "en": "Device up  \u00b7  Brawl Stars closed",
                       "pt": "Dispositivo pronto  \u00b7  Brawl Stars fechado"},
    "device.none": {"es": "Ninguno", "en": "None", "pt": "Nenhum"},
    "device.checking": {"es": "Comprobando dispositivo\u2026",
                         "en": "Checking device\u2026",
                         "pt": "Verificando dispositivo\u2026"},
    "device.failed": {"es": "Comprobaci\u00f3n en vivo fallida: %s",
                       "en": "Live check failed: %s",
                       "pt": "Verifica\u00e7\u00e3o ao vivo falhou: %s"},
    "settings.saved": {"es": "Ajustes y datos de aprendizaje guardados",
                        "en": "Settings and learning data saved",
                        "pt": "Ajustes e dados de aprendizado salvos"},
    "settings.open_logs": {"es": "Abrir registros", "en": "Open logs",
                          "pt": "Abrir registros"},
    "settings.open_data": {"es": "Abrir datos", "en": "Open data", "pt": "Abrir dados"},
    "settings.about_note": {
        "es": "Licencia MIT  \u00b7  solo pantalla  \u00b7  ning\u00fan archivo del "
              "juego modificado",
        "en": "MIT licensed  \u00b7  screen only  \u00b7  no game files modified",
        "pt": "Licen\u00e7a MIT  \u00b7  s\u00f3 tela  \u00b7  nenhum arquivo do jogo "
              "modificado"},
    # ---- modes: the objective is data, so its copy lives here. A mode is
    # a key ("mode.brawl_ball.win"), never an English literal in the tuple.
    "mode.gem_grab.win": {
        "es": "Sostén 10 gemas durante la cuenta atrás; morir las suelta",
        "en": "Hold 10 gems through the countdown; dying drops them",
        "pt": "Segure 10 gemas durante a contagem; morrer as solta"},
    "mode.gem_grab_5v5.win": {
        "es": "Dos minas, sostén 20 gemas",
        "en": "Two mines, hold 20 gems",
        "pt": "Duas minas, segure 20 gemas"},
    "mode.brawl_ball.win": {
        "es": "Marca dos goles; la prórroga derriba las paredes",
        "en": "Score two goals; overtime breaks walls",
        "pt": "Marque dois gols; a prorrogação derruba as paredes"},
    "mode.heist.win": {
        "es": "Destruye la caja del rival o supera su daño antes del tiempo",
        "en": "Destroy the enemy safe, or out-damage it before time",
        "pt": "Destrua o cofre inimigo ou supere o dano antes do tempo"},
    "mode.basket_brawl.win": {
        "es": "Mete el balón en la canasta: 2 puntos cerca, 3 desde detrás de la línea",
        "en": "Shoot the ball into the basket: 2 close, 3 from behind the line",
        "pt": "Coloque a bola na cesta: 2 perto, 3 de trás da linha"},
    "mode.volley_brawl.win": {
        "es": "Pasa el balón por encima de la red; no se cruza al otro campo",
        "en": "Put the ball over the net; no walking into the other half",
        "pt": "Passe a bola por cima da rede; não se atravessa para o outro lado"},
    "mode.hold_the_trophy.win": {
        "es": "Lleva el trofeo más tiempo que el rival",
        "en": "Carry the trophy longer than the enemy",
        "pt": "Carregue o troféu por mais tempo que o inimigo"},
    "mode.spirit_wars.win": {
        "es": "Destruye la base enemiga",
        "en": "Destroy the enemy base",
        "pt": "Destrua a base inimiga"},
    "mode.robo_rumble.win": {
        "es": "Sobrevive a las oleadas y defiende la caja",
        "en": "Survive the waves and defend the safe",
        "pt": "Sobreviva às ondas e defenda o cofre"},
    "mode.boss_fight.win": {
        "es": "Mata al jefe antes de que acabe el tiempo",
        "en": "Kill the boss before the timer",
        "pt": "Mate o chefe antes do tempo"},
    "mode.big_game.win": {
        "es": "Cinco jugadores cazan a un jefe",
        "en": "Five players hunt one boss",
        "pt": "Cinco jogadores caçam um chefe"},
    "mode.takedown.win": {
        "es": "Hazle al jefe más daño que nadie",
        "en": "Deal the most damage to the boss",
        "pt": "Cause o maior dano ao chefe"},
    "log.sandbox": {
        "es": "sesi\u00f3n local \u00b7 sin dispositivo conectado",
        "en": "local session \u00b7 no device attached",
        "pt": "sess\u00e3o local \u00b7 sem dispositivo conectado"},
    "log.starting": {
        "es": "arrancando la sesi\u00f3n \u00b7 {mode}",
        "en": "starting the session \u00b7 {mode}",
        "pt": "iniciando a sess\u00e3o \u00b7 {mode}"},
    "log.pick": {
        "es": "{kind} \u00b7 {brawler} \u00b7 {match}% de encaje",
        "en": "{kind} \u00b7 {brawler} \u00b7 {match}% match",
        "pt": "{kind} \u00b7 {brawler} \u00b7 {match}% de encaixe"},
    "log.pinned": {"es": "elegido con pin", "en": "pinned pick", "pt": "escolhido com pin"},
    "log.manual": {"es": "elegido a mano", "en": "manual pick",
                   "pt": "escolhido \u00e0 m\u00e3o"},
    "log.auto": {"es": "elecci\u00f3n autom\u00e1tica", "en": "auto pick",
                 "pt": "escolha auto"},
    "log.pin_clear": {"es": "pin liberado \u00b7 el auto vuelve a elegir",
                      "en": "pin cleared \u00b7 auto picks again",
                      "pt": "pin liberado \u00b7 a auto volta a escolher"},
    "log.pinned_match": {"es": "pin fijado \u00b7 {match}% de encaje",
                         "en": "pinned \u00b7 {match}% match",
                         "pt": "pin fixado \u00b7 {match}% de encaixe"},
    "log.mode": {
        "es": "modo {mode} \u00b7 {brawler} \u00b7 {file}",
        "en": "mode {mode} \u00b7 {brawler} \u00b7 {file}",
        "pt": "modo {mode} \u00b7 {brawler} \u00b7 {file}"},
    "log.playstyle": {"es": "playstyle fijado a {file}",
                      "en": "playstyle set to {file}",
                      "pt": "playstyle fixado em {file}"},
    "log.playstyles": {"es": "playstyles recargados",
                       "en": "playstyles reloaded",
                       "pt": "playstyles recarregados"},
    "log.recording_on": {"es": "grabaci\u00f3n activada",
                         "en": "recording on", "pt": "grava\u00e7\u00e3o ativada"},
    "log.recording_off": {"es": "grabaci\u00f3n desactivada",
                          "en": "recording off", "pt": "grava\u00e7\u00e3o desativada"},
    "log.next_on": {"es": "auto siguiente activado", "en": "auto next on",
                    "pt": "auto seguinte ativado"},
    "log.next_off": {"es": "auto siguiente desactivado", "en": "auto next off",
                     "pt": "auto seguinte desativado"},
    "log.autopick_on": {"es": "elecci\u00f3n autom\u00e1tica activada",
                        "en": "auto pick on", "pt": "escolha autom\u00e1tica ativada"},
    "log.autopick_off": {"es": "elecci\u00f3n autom\u00e1tica desactivada \u00b7 elige Bull",
                         "en": "auto pick off \u00b7 Bull plays",
                         "pt": "escolha autom\u00e1tica desativada \u00b7 Bull escolhe"},
    "log.language": {"es": "idioma {code} \u00b7 reinicia para aplicarlo",
                     "en": "language {code} \u00b7 restart to apply",
                     "pt": "idioma {code} \u00b7 reinicie para aplicar"},
    "log.restart_blocked": {
        "es": "no se reinicia: el motor sigue bloqueado; cierra la app para soltarlo",
        "en": "not restarting: the engine is still stuck; close the app to release it",
        "pt": "não reiniciando: o motor continua travado; feche o app para liberá-lo",
    },
    "log.update_failed": {"es": "no se pudo aplicar la actualización: {error}",
                         "en": "could not apply the update: {error}",
                         "pt": "n\u00e3o foi poss\u00edvel aplicar a atualiza\u00e7\u00e3o: {error}"},
    "log.update_applied": {"es": "actualización {version} aplicada",
                           "en": "update {version} applied",
                           "pt": "atualiza\u00e7\u00e3o {version} aplicada"},
    "log.restart_failed": {"es": "no se pudo reiniciar: {error}",
                           "en": "could not restart: {error}",
                           "pt": "n\u00e3o foi poss\u00edvel reiniciar: {error}"},
    "log.save_failed": {"es": "no se guard\u00f3: {error}",
                        "en": "not saved: {error}",
                        "pt": "n\u00e3o foi salvo: {error}"},
    "log.session_gone": {"es": "ese archivo de sesi\u00f3n ya no est\u00e1",
                         "en": "that session file is gone",
                         "pt": "esse arquivo de sess\u00e3o n\u00e3o est\u00e1 mais"},
    "log.ui_error": {"es": "error de la interfaz: {error}",
                     "en": "ui error: {error}",
                     "pt": "erro da interface: {error}"},
    "log.goal": {"es": "gol \u00b7 {count}", "en": "goal \u00b7 {count}",
                 "pt": "gol \u00b7 {count}"},
    "log.ended": {"es": "sesi\u00f3n terminada", "en": "session ended",
                  "pt": "sess\u00e3o encerrada"},
    "log.coach_risk": {"es": "riesgo del coach \u00d7{risk} para {brawler}",
                       "en": "coach risk \u00d7{risk} for {brawler}",
                       "pt": "risco do coach \u00d7{risk} para {brawler}"},
    "log.tempo": {"es": "ritmo del rival de partidas previas \u00b7 {seconds} s",
                  "en": "enemy tempo from earlier matches \u00b7 {seconds} s",
                  "pt": "tempo inimigo de partidas anteriores \u00b7 {seconds} s"},
    "log.map": {"es": "mapa: {map}", "en": "map: {map}",
                "pt": "mapa: {map}"},
    "log.map_after": {"es": "para cambiar de mapa, det\u00e9n la sesi\u00f3n",
                      "en": "stop the session to change the map",
                      "pt": "pare a sess\u00e3o para mudar o mapa"},
    "log.start_failed": {"es": "no se pudo arrancar: {error}",
                         "en": "could not start: {error}",
                         "pt": "n\u00e3o foi poss\u00edvel iniciar: {error}"},
    "log.stop_stuck": {"es": "el motor no se detuvo; cierra la app para soltarlo",
                       "en": "engine did not stop; close the app to release it",
                       "pt": "o motor n\u00e3o parou; feche o app para liber\u00e1-lo"},
    "log.paused": {"es": "sesi\u00f3n en pausa \u00b7 el reloj se queda quieto",
                   "en": "session paused \u00b7 clock holds",
                   "pt": "sess\u00e3o em pausa \u00b7 o rel\u00f3gio para"},
    "log.resumed": {"es": "sesión reanudada", "en": "session resumed",
                    "pt": "sessão retomada"},
    "log.retry": {
        "es": "reintento del motor {count}/{total} en {seconds} s",
        "en": "engine retry {count}/{total} in {seconds} s",
        "pt": "nova tentativa do motor {count}/{total} em {seconds} s"},
    "log.next_cancelled": {"es": "auto siguiente cancelado",
                            "en": "auto next cancelled",
                            "pt": "auto seguinte cancelado"},
    "log.next_in": {"es": "siguiente partida en {seconds} s \u00b7 auto siguiente",
                    "en": "next match in {seconds} s \u00b7 auto next",
                    "pt": "pr\u00f3xima partida em {seconds} s \u00b7 auto seguinte"},
    "log.run_playstyle": {"es": "el playstyle: {error}", "en": "playstyle: {error}",
                          "pt": "o playstyle: {error}"},
    "log.run_playstyle_error": {"es": "error del playstyle: {error}",
                                "en": "playstyle error: {error}",
                                "pt": "erro do playstyle: {error}"},
    "log.run_recording": {"es": "grabando en {path}", "en": "recording to {path}",
                          "pt": "gravando em {path}"},
    "log.run_logfile": {"es": "archivo de registro: {error}",
                        "en": "log file: {error}",
                        "pt": "arquivo de registro: {error}"},
    "log.run_started": {"es": "partida iniciada · {mode} · {song}",
                        "en": "session started · {mode} · {song}",
                        "pt": "partida iniciada · {mode} · {song}"},
    "log.run_coach_risk": {"es": "riesgo del coach ×{ratio} para {brawler}",
                           "en": "coach risk ×{ratio} for {brawler}",
                           "pt": "risco do coach ×{ratio} para {brawler}"},
    "log.run_hud": {"es": "hud: {error}", "en": "hud: {error}",
                    "pt": "hud: {error}"},
    "log.run_engine_stopped": {"es": "motor detenido: {error}",
                               "en": "engine stopped: {error}",
                               "pt": "motor parado: {error}"},
    "log.run_over": {"es": "partida terminada · {frames} cuadros · {actions} acciones",
                     "en": "match over · {frames} frames · {actions} actions",
                     "pt": "partida terminada · {frames} quadros · {actions} ações"},
    "log.run_stopped": {"es": "sesión detenida · {frames} cuadros · {actions} acciones",
                        "en": "session stopped · {frames} frames · {actions} actions",
                        "pt": "sessão encerrada · {frames} quadros · {actions} ações"},
    "log.result_won": {"es": "partida ganada", "en": "match won",
                       "pt": "partida ganha"},
    "log.result_lost": {"es": "partida perdida", "en": "match lost",
                        "pt": "partida perdida"},
    "log.result_open": {"es": "partida abierta", "en": "match open",
                        "pt": "partida aberta"},
    "log.result_session": {"es": "sesi\u00f3n abierta", "en": "session open",
                           "pt": "sess\u00e3o aberta"},
    "log.one_goal": {"es": "1 gol", "en": "1 goal", "pt": "1 gol"},
    "log.n_goals": {"es": "{count} gol{es}", "en": "{count} goal{s}",
                    "pt": "{count} gol{s}"},
    "log.summary": {
        "es": "resumen \u00b7 {result} \u00b7 {goals} \u00b7 cuadros {frames} \u00b7 acciones {actions} \u00b7 {avg} cuadros/s de media",
        "en": "summary \u00b7 {result} \u00b7 {goals} \u00b7 {frames} frames \u00b7 {actions} actions \u00b7 {avg} frames/s",
        "pt": "resumo \u00b7 {result} \u00b7 {goals} \u00b7 quadros {frames} \u00b7 a\u00e7\u00f5es {actions} \u00b7 {avg} quadros/s de m\u00e9dia"},
    "log.auto_stopped": {
        "es": "el auto siguiente par\u00f3 tras {count} fallos del motor",
        "en": "auto next stopped after {count} engine failures",
        "pt": "a auto seguinte parou ap\u00f3s {count} falhas do motor"},
    "log.learned": {
        "es": "coach \u00b7 aprendi\u00f3 de {goals} \u00b7 {brawler}",
        "en": "coach \u00b7 learned from {goals} \u00b7 {brawler}",
        "pt": "coach \u00b7 aprendeu com {goals} \u00b7 {brawler}"},
    "log.watchdog": {
        "es": "vig\u00eda \u00b7 sin un cuadro en {seconds} s; sesi\u00f3n estancada \u00b7 cierra VANTA para soltarla",
        "en": "watchdog \u00b7 no frame for {seconds} s; session stalled \u00b7 close VANTA to release it",
        "pt": "vigia \u00b7 sem um quadro em {seconds} s; sess\u00e3o parada \u00b7 feche VANTA para liber\u00e1-la"},
    "pyla.ball_hawk.desc": {
        "es": "Brawl Ball de Pyla 1.1: se queda el bal\u00f3n en los pies, solo chuta al gol dentro de 8 casillas o bajo presi\u00f3n, y prefiere pasar o resetear antes que chutar.",
        "en": "Native Brawl Ball for Pyla 1.1: keeps the ball at its feet, only kicks at the goal within 8 tiles or under pressure, and prefers a pass or a reset before kicking.",
        "pt": "Brawl Ball nativo para Pyla 1.1: mant\u00e9m a bola nos p\u00e9s, s\u00f3 chuta ao gol dentro de 8 casas ou sob press\u00e3o, e prefere passar ou recuar antes de chutar."},
    "pyla.universal.desc": {
        "es": "Un cerebro, todos los modos: lee la capa de modo y juega Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball y lo que el motor describa.",
        "en": "One brain, every mode: reads the mode layer and plays Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball and anything else the engine describes.",
        "pt": "Um c\u00e9rebro, todos os modos: l\u00ea a camada de modo e joga Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball e o que o motor descrever."},
    "pyla.trio_showdown_v4.desc": {
        "es": "Showdown en tr\u00edo para Pyla 1.1: distancias en casillas, navegaci\u00f3n nativa, escape del gas y reagrupaci\u00f3n con el equipo.",
        "en": "Trio Showdown for Pyla 1.1: tile distances, native pathfinding, gas escape and regrouping with the team.",
        "pt": "Showdown em trio para Pyla 1.1: dist\u00e2ncias em casas, navega\u00e7\u00e3o nativa, fuga do g\u00e1s e reagrupamento com a equipa."},
    "mode.bounty.win": {
        "es": "Más estrellas al final; las rachas valen más, así que morir pesa",
        "en": "Most stars at the end; streaks are worth more, so not dying matters",
        "pt": "Mais estrelas no final; sequências valem mais, então não morrer importa"},
    "mode.knockout.win": {
        "es": "Borra al equipo rival, sin reapariciones; una sola muerte pierde la ronda",
        "en": "Wipe the enemy team, no respawns; a single death loses the round",
        "pt": "Elimine o time inimigo, sem renascer; uma única morte perde a rodada"},
    "mode.hot_zone.win": {
        "es": "Sostén la zona hasta que el porcentaje se llene",
        "en": "Hold the zone until the percentage fills",
        "pt": "Segure a zona até o percentual encher"},
    "mode.wipeout.win": {
        "es": "Llega primero al objetivo de kills, sin reaparecer",
        "en": "Reach the kill target first",
        "pt": "Chegue primeiro à meta de kills"},
    "mode.showdown_solo.win": {
        "es": "Sé el último en pie; los cubos y el veneno deciden",
        "en": "Be the last one alive; cubes and poison decide it",
        "pt": "Seja o último de pé; cubos e veneno decidem"},
    "mode.showdown_duo.win": {
        "es": "El último equipo en pie",
        "en": "Last team alive",
        "pt": "O último time de pé"},
    "mode.showdown_trio.win": {
        "es": "El último equipo en pie",
        "en": "Last team alive",
        "pt": "O último time de pé"},
    "mode.duels.win": {
        "es": "El mejor de tres 1v1",
        "en": "Best of three 1v1s",
        "pt": "O melhor de três 1v1s"},
    "queue.more": {"es": "+%d modos m\u00e1s  \u2192", "en": "+%d more modes  \u2192",
                   "pt": "+%d modos a mais  \u2192"},
    "palette.cat.session": {"es": "SESI\u00d3N", "en": "SESSION",
                           "pt": "SESS\u00c3O"},
    "palette.cat.brawler": {"es": "BRAWLER", "en": "BRAWLER", "pt": "BRAWLER"},
    "palette.cat.action": {"es": "ACCI\u00d3N", "en": "ACTION", "pt": "A\u00c7\u00c3O"},
    "palette.cat.page": {"es": "P\u00c1GINA", "en": "PAGE", "pt": "P\u00c1GINA"},
    "palette.cat.mode": {"es": "MODO", "en": "MODE", "pt": "MODO"},
    "home.commands": {"es": "Comandos", "en": "Commands",
                      "pt": "Comandos"},
    "home.advanced": {
        "es": "Ajustes avanzados \u203a",
        "en": "Advanced settings \u203a",
        "pt": "Configura\u00e7\u00f5es avan\u00e7adas \u203a"},
    "home.space": {
        "es": "empezar / parar \u00b7 P para pausar",
        "en": "start / stop \u00b7 P to pause",
        "pt": "iniciar / parar \u00b7 P para pausar"},
    "home.sandbox": {
        "es": "LOCAL \u00b7 la sesi\u00f3n corre en esta PC",
        "en": "LOCAL \u00b7 the session runs on this PC",
        "pt": "LOCAL \u00b7 a sess\u00e3o roda neste PC"},

    # ---- brawlers hero
    # ---- brawler roles, reach and reasons
    "role.tank": {"es": "Tanque", "en": "Tank", "pt": "Tanque"},
    "role.damage": {"es": "Da\u00f1o", "en": "Damage", "pt": "Dano"},
    "role.sniper": {"es": "Francotirador", "en": "Sniper", "pt": "Franco-atirador"},
    "role.thrower": {"es": "Lanzador", "en": "Thrower", "pt": "Arremessador"},
    "role.assassin": {"es": "Asesino", "en": "Assassin", "pt": "Assassino"},
    "role.support": {"es": "Soporte", "en": "Support", "pt": "Suporte"},
    "reach.short": {"es": "corto alcance", "en": "close range", "pt": "curto alcance"},
    "reach.mid": {"es": "medio alcance", "en": "mid range", "pt": "m\u00e9dio alcance"},
    "reach.long": {"es": "largo alcance", "en": "long range", "pt": "longo alcance"},
    "trait.tank": {"es": "primera l\u00ednea", "en": "front line", "pt": "linha de frente"},
    "trait.dps": {"es": "da\u00f1o", "en": "damage", "pt": "dano"},
    "trait.burst": {"es": "r\u00e1faga", "en": "burst", "pt": "rajada"},
    "trait.range": {"es": "alcance", "en": "range", "pt": "alcance"},
    "trait.mobility": {"es": "movilidad", "en": "mobility", "pt": "mobilidade"},
    "trait.control": {"es": "control", "en": "control", "pt": "controle"},
    "trait.sustain": {"es": "aguante", "en": "sustain", "pt": "sustento"},
    "trait.heal": {"es": "curaci\u00f3n", "en": "heals", "pt": "cura"},
    "trait.splash": {"es": "\u00e1rea", "en": "splash", "pt": "\u00e1rea"},
    "trait.wall_break": {"es": "rompe muros", "en": "breaks walls", "pt": "quebra muros"},
    "trait.summon": {"es": "invoca", "en": "summons", "pt": "invoca"},
    "trait.stealth": {"es": "sigilo", "en": "stealth", "pt": "furtividade"},
    "brawlers.in_form": {"es": "en forma +{n}", "en": "in form +{n}", "pt": "em forma +{n}"},
    "brawlers.coach": {"es": "coach {n}", "en": "coach {n}", "pt": "coach {n}"},

    "brawlers.auto": {"es": "ELECCI\u00d3N AUTOM\u00c1TICA", "en": "AUTO PICK",
                      "pt": "ESCOLHA AUTOM\u00c1TICA"},
    "brawlers.pinned": {"es": "FIJADO", "en": "PINNED", "pt": "FIXADO"},
    "brawlers.manual": {"es": "MANUAL", "en": "MANUAL", "pt": "MANUAL"},
    "brawlers.best_fit": {"es": "MEJOR ENCAJE", "en": "BEST FIT", "pt": "MELHOR ENCAIXE"},
    "brawlers.best_available": {"es": "MEJOR DISPONIBLE", "en": "BEST AVAILABLE",
                                "pt": "MELHOR DISPON\u00cdVEL"},
    "brawlers.unpin": {"es": "Soltar", "en": "Unpin", "pt": "Soltar"},
    "brawlers.why": {"es": "Por qu\u00e9: {why}", "en": "Why: {why}",
                      "pt": "Por qu\u00ea: {why}"},
    "brawlers.match": {"es": "encaje para {mode}", "en": "match for {mode}",
                       "pt": "encaixe para {mode}"},
    "brawlers.closest": {"es": "lo m\u00e1s cerca para {mode}",
                         "en": "closest match for {mode}",
                         "pt": "mais pr\u00f3ximo para {mode}"},
    "brawlers.next": {"es": "Siguiente", "en": "Next", "pt": "Pr\u00f3ximos"},
    "brawlers.reco": {
        "es": "Recomendado para {mode}: {playstyle}",
        "en": "Recommended for {mode}: {playstyle}",
        "pt": "Recomendado para {mode}: {playstyle}"},
    "brawlers.hint_auto_off": {
        "es": "La elecci\u00f3n auto est\u00e1 apagada  \u00b7  juega Bull  \u00b7  toca un brawler para volver a encenderla",
        "en": "Auto pick is off  \u00b7  Bull plays  \u00b7  tap a brawler to turn it back on",
        "pt": "A escolha auto est\u00e1 desligada  \u00b7  Bull joga  \u00b7  toque um brawler para religar"},
    "brawlers.hint_pinned": {
        "es": "Fijado  \u00b7  al cambiar de modo vuelve a elegir el recomendado",
        "en": "Pinned  \u00b7  changing mode returns to the recommended pick",
        "pt": "Fixado  \u00b7  ao trocar de modo volta \u00e0 escolha recomendada"},
    "brawlers.hint_auto": {
        "es": "Toca un brawler para fijarlo  \u00b7  al cambiar de modo vuelve al recomendado",
        "en": "Tap a brawler to pin it  \u00b7  changing mode returns to the recommended pick",
        "pt": "Toque um brawler para fixar  \u00b7  ao trocar de modo volta ao recomendado"},
    "brawlers.note": {
        "es": "Cobertura, coach, forma y sandbox: el lobby no se toca.",
        "en": "Coverage, coach, form and sandbox: the lobby is untouched.",
        "pt": "Cobertura, coach, forma e sandbox: o lobby n\u00e3o \u00e9 tocado."},

    # ---- settings
    "settings.language": {"es": "IDIOMA", "en": "LANGUAGE", "pt": "IDIOMA"},
    "settings.language_hint": {
        "es": "Se aplica al reiniciar VANTA",
        "en": "Applies when VANTA restarts",
        "pt": "Aplica ao reiniciar o VANTA"},
    "settings.restart": {"es": "Reiniciar", "en": "Restart",
                         "pt": "Reiniciar"},
    "settings.restart_dev": {
        "es": "Idioma guardado. Cierra y abre VANTA para verlo.",
        "en": "Language saved. Close and reopen VANTA to see it.",
        "pt": "Idioma salvo. Feche e reabra o VANTA para ver."},

    # ---- empty states: a page that has nothing yet says what starts it
    "empty.start": {"es": "Empezar una sesi\u00f3n", "en": "Start a session",
                     "pt": "Iniciar uma sess\u00e3o"},
    "empty.folder": {"es": "Abrir carpeta", "en": "Open folder",
                      "pt": "Abrir pasta"},
    "empty.history.title": {"es": "Todav\u00eda no hay sesiones",
                             "en": "No sessions yet",
                             "pt": "Ainda n\u00e3o h\u00e1 sess\u00f5es"},
    "empty.history.reading.title": {"es": "Leyendo sesiones",
                                     "en": "Reading sessions",
                                     "pt": "Lendo sess\u00f5es"},
    "empty.history.reading.hint": {
        "es": "El escaneo corre fuera de la ventana; los totales aparecen "
              "en cuanto termina.",
        "en": "The scan runs off the window; its totals land when it is "
              "done.",
        "pt": "A leitura roda fora da janela; os totais aparecem quando "
              "ela termina."},
    "empty.history.hint": {
        "es": "Cada sesi\u00f3n escribe un JSONL en la carpeta de datos; aqu\u00ed "
              "aparecen su resultado y sus n\u00fameros.",
        "en": "Every session writes one JSONL to the data folder; its result "
              "and numbers land here.",
        "pt": "Cada sess\u00e3o escreve um JSONL na pasta de dados; o resultado "
              "e os n\u00fameros aparecem aqui."},
    "empty.logs.title": {"es": "A\u00fan no hay registro", "en": "No log yet",
                          "pt": "Ainda sem registro"},
    "empty.logs.hint": {
        "es": "Cada l\u00ednea que el motor escribe aparece aqu\u00ed, la m\u00e1s "
              "nueva abajo.",
        "en": "Every line the engine writes lands here, the newest at the "
              "bottom.",
        "pt": "Cada linha que o motor escreve aparece aqui, a mais nova "
              "embaixo."},
    "empty.playstyles.title": {"es": "No hay ning\u00fan archivo .pyla",
                                "en": "No .pyla file found",
                                "pt": "Nenhum arquivo .pyla"},
    "empty.playstyles.hint": {
        "es": "Deja un .pyla en la carpeta, o vuelve a traer los archivos "
              "incluidos, y pulsa Recargar.",
        "en": "Drop a .pyla in the folder, or bring the bundled files back, "
              "then press Reload.",
        "pt": "Deixe um .pyla na pasta, ou traga os arquivos inclu\u00eddos "
              "de volta, e pressione Recarregar."},
    "empty.coach.title": {"es": "El coach no ha visto ning\u00fan partido",
                           "en": "The coach has not seen a match",
                           "pt": "O coach n\u00e3o viu nenhuma partida"},
    "empty.coach.hint": {
        "es": "Una sesi\u00f3n de 3 segundos ya cuenta: despu\u00e9s de dos, "
              "cada brawler tiene su l\u00ednea.",
        "en": "A 3-second session already counts: after two, every brawler "
              "has its line.",
        "pt": "Uma sess\u00e3o de 3 segundos j\u00e1 conta: depois de duas, "
              "cada brawler tem a sua linha."},

    # ---- dashboard and profile copy
    "live.sandbox": {"es": "vista previa", "en": "preview",
                     "pt": "pr\u00e9via"},
    "live.field": {"es": "campo", "en": "field", "pt": "campo"},
    "live.idle.title": {"es": "Sin sesi\u00f3n", "en": "No session yet",
                        "pt": "Sem sess\u00e3o"},
    "live.idle.hint": {"es": "Pulsa Start y el campo se mueve aqu\u00ed",
                       "en": "Press Start and the field moves here",
                       "pt": "Pressione Start e o campo se move aqui"},
    "live.legend": {
        "es": "anillo vida  \u00b7  pips munición  \u00b7  arco super  "
              "\u00b7  % enemigo  \u00b7  discontinuo/atenuado = retenido",
        "en": "ring health  \u00b7  pips ammo  \u00b7  arc super  "
              "\u00b7  % enemy  \u00b7  dashed/dimmed = held",
        "pt": "anel vida  \u00b7  pips muni\u00e7\u00e3o  \u00b7  arco super  "
              "\u00b7  % inimigo  \u00b7  tracejado/esmaecido = retido"},
    "palette.hint": {
        "es": "Filtrar  \u00b7  \u2191\u2193 / PgUp PgDn mover  \u00b7  "
              "Ctrl 1\u20139 ir a p\u00e1gina  \u00b7  Enter ejecutar  \u00b7  Esc cerrar",
        "en": "Filter  \u00b7  \u2191\u2193 / PgUp PgDn move  \u00b7  "
              "Ctrl 1\u20139 jump to a page  \u00b7  Enter run  \u00b7  Esc close",
        "pt": "Filtrar  \u00b7  \u2191\u2193 / PgUp PgDn mover  \u00b7  "
              "Ctrl 1\u20139 ir a p\u00e1gina  \u00b7  Enter executar  \u00b7  Esc fechar"},
    "palette.range": {
        "es": "{first}–{last} de {total}",
        "en": "{first}–{last} of {total}",
        "pt": "{first}–{last} de {total}"},
    "palette.empty": {"es": "Ning\u00fan comando coincide",
                      "en": "No command matches that",
                      "pt": "Nenhum comando corresponde"},
    "palette.open": {"es": "Abrir", "en": "Open", "pt": "Abrir"},
    "palette.start": {"es": "Iniciar sesi\u00f3n", "en": "Start session",
                      "pt": "Iniciar sess\u00e3o"},
    "palette.stop": {"es": "Detener sesi\u00f3n", "en": "Stop session",
                     "pt": "Parar sess\u00e3o"},
    "palette.autopick_on": {"es": "Autoelecci\u00f3n on", "en": "Auto pick on",
                            "pt": "Escolha autom\u00e1tica on"},
    "palette.autopick_off": {"es": "Autoelecci\u00f3n off",
                             "en": "Auto pick off",
                             "pt": "Escolha autom\u00e1tica off"},
    "palette.logs_folder": {"es": "Abrir la carpeta de logs",
                            "en": "Open the logs folder",
                            "pt": "Abrir a pasta de logs"},
    "palette.data_folder": {"es": "Abrir la carpeta de datos",
                            "en": "Open the data folder",
                            "pt": "Abrir a pasta de dados"},
    "palette.reload": {"es": "Recargar playstyles", "en": "Reload playstyles",
                       "pt": "Recarregar playstyles"},
    "palette.repo": {"es": "Abrir la p\u00e1gina de GitHub",
                     "en": "Open the GitHub page",
                     "pt": "Abrir a p\u00e1gina do GitHub"},
    "palette.play": {"es": "Jugar", "en": "Play", "pt": "Jogar"},
    "debug.copy": {"es": "Copiar", "en": "Copy", "pt": "Copiar"},
    "debug.copied": {"es": "Copiado", "en": "Copied", "pt": "Copiado"},
    "debug.runtime": {"es": "ENTORNO", "en": "RUNTIME", "pt": "AMBIENTE"},
    "debug.files": {"es": "ARCHIVOS", "en": "FILES", "pt": "ARQUIVOS"},
    "debug.engine": {"es": "MOTOR", "en": "ENGINE", "pt": "MOTOR"},
    "debug.field": {"es": "\u00daLTIMO CUADRO", "en": "LAST FRAME",
                     "pt": "\u00daLTIMO QUADRO"},
    "debug.version": {"es": "Versión", "en": "Version", "pt": "Versão"},
    "debug.python": {"es": "Python", "en": "Python", "pt": "Python"},
    "debug.tk": {"es": "Tk", "en": "Tk", "pt": "Tk"},
    "debug.platform": {"es": "Sistema", "en": "System", "pt": "Sistema"},
    "debug.language": {"es": "Idioma", "en": "Language", "pt": "Idioma"},
    "debug.unreadable": {"es": "no se pudo leer", "en": "could not be read",
                         "pt": "n\u00e3o foi poss\u00edvel ler"},
    "debug.files_unreadable": {
        "es": "Una carpeta no se pudo leer ({error}).",
        "en": "A folder could not be read ({error}).",
        "pt": "N\u00e3o foi poss\u00edvel ler uma pasta ({error})."},
    "debug.data": {"es": "Datos", "en": "Data", "pt": "Dados"},
    "debug.logs": {"es": "Registros", "en": "Logs", "pt": "Registros"},
    "debug.playstyles": {"es": "Estilos", "en": "Playstyles",
                          "pt": "Estilos"},
    "debug.stage": {"es": "Etapa", "en": "Stage", "pt": "Etapa"},
    "debug.mode": {"es": "Modo", "en": "Mode", "pt": "Modo"},
    "debug.clock": {"es": "Reloj", "en": "Clock", "pt": "Rel\u00f3gio"},
    "debug.health": {"es": "Salud", "en": "Health", "pt": "Vida"},
    "debug.ammo": {"es": "Munici\u00f3n", "en": "Ammo", "pt": "Muni\u00e7\u00e3o"},
    "debug.ball": {"es": "Bal\u00f3n", "en": "Ball", "pt": "Bola"},
    "debug.enemies": {"es": "Enemigos", "en": "Enemies", "pt": "Inimigos"},
    "debug.yes": {"es": "S\u00ed", "en": "Yes", "pt": "Sim"},
    "debug.no": {"es": "No", "en": "No", "pt": "N\u00e3o"},
    "debug.no_frame": {
        "es": "Empieza una sesi\u00f3n para leer el campo.",
        "en": "Start a session to read the field.",
        "pt": "Inicie uma sess\u00e3o para ler o campo."},
    "debug.waiting": {
        "es": "Esperando el primer cuadro de esta sesi\u00f3n\u2026",
        "en": "Waiting for this session's first frame\u2026",
        "pt": "Aguardando o primeiro quadro desta sess\u00e3o\u2026"},
    "debug.field_note": {
        "es": "El \u00faltimo cuadro que el cerebro ley\u00f3.",
        "en": "The last frame the brain read.",
        "pt": "O \u00faltimo quadro que o c\u00e9rebro leu."},
    "action.pause": {"es": "Pausar", "en": "Pause", "pt": "Pausar"},
    "action.resume": {"es": "Seguir", "en": "Resume", "pt": "Retomar"},
    "action.cancel": {"es": "Cancelar", "en": "Cancel", "pt": "Cancelar"},
    "profile.badge": {"es": "APRENDIZAJE AUTOM\u00c1TICO", "en": "AUTO-LEARNING",
                       "pt": "APRENDIZAGEM AUTOM\u00c1TICA"},
    "profile.open": {
        "es": "Ning\u00fan partido terminado  \u00b7  una parada temprana es "
              "abierta, no una derrota",
        "en": "No finished match yet  \u00b7  an early stop is open, not a loss",
        "pt": "Nenhuma partida terminada  \u00b7  uma parada cedo \u00e9 "
              "aberta, n\u00e3o uma derrota"},
    "profile.record": {
        "es": "{finished} terminado{es}  \u00b7  {wins}-{losses}",
        "en": "{finished} finished  \u00b7  {wins}-{losses}",
        "pt": "{finished} terminado{es}  \u00b7  {wins}-{losses}"},
    "profile.streak": {"es": "racha de {n}", "en": "{n} win streak",
                        "pt": "sequ\u00eancia de {n}"},
    "profile.best_record": {
        "es": "{role} \u00b7 {wins}-{losses} en {n} terminado{es}",
        "en": "{role} \u00b7 {wins}-{losses} over {n} finished",
        "pt": "{role} \u00b7 {wins}-{losses} em {n} terminado{es}"},
    "coach.sessions_record": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  {wins}-{losses}",
        "en": "{sessions} session{s}  \u00b7  {wins}-{losses}",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  {wins}-{losses}"},
    "coach.sessions_open": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  abiertas",
        "en": "{sessions} session{s}  \u00b7  open",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  abertas"},
    "coach.sessions_goals": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  {goals} gol{es_g}",
        "en": "{sessions} session{s}  \u00b7  {goals} goal{s_g}",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  {goals} gol{es_g}"},
    "coach.rate": {"es": "{rate} /sesi\u00f3n", "en": "{rate} /session",
                    "pt": "{rate} /sess\u00e3o"},
    "profile.best_goals": {
        "es": "{role} \u00b7 {goals} gol{es_g} en {n} sesi\u00f3n{es}",
        "en": "{role} \u00b7 {goals} goal{s_g} over {n} session{s}",
        "pt": "{role} \u00b7 {goals} gol{es_g} em {n} sess\u00e3o{es}"},

}


def tr(language: str, key: str, **fmt) -> str:
    """One key, one language, English as the fallback and the key as the last."""
    language = normalise(language)
    table = STRINGS.get(key)
    if table is None:
        return key
    text = table.get(language) or table.get("en") or key
    if fmt:
        _fill_plurals(text, fmt)
        try:
            text = text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            pass
    return text


# The noun suffix a string asks for when the caller only passed the count:
# `{s}` is "goal" + "s", `{es}` is "gol" + "es". Filling them here means
# no string can print its own braces, whatever a call site forgets.
PLURAL_SUFFIX = {"s": "s", "s_g": "s", "es": "es", "es_g": "es"}


def _fill_plurals(text: str, fmt: dict) -> None:
    """Name the plural suffixes a string asks for and the caller did not."""
    count = _count_of(fmt.get("count", fmt.get("n")))
    if count is None:
        return
    for _literal, field, _spec, _conv in string.Formatter().parse(text):
        if field in PLURAL_SUFFIX and field not in fmt:
            fmt[field] = "" if count == 1 else PLURAL_SUFFIX[field]


def _count_of(value) -> float | None:
    """The number a count argument means, even when it is already formatted.

    The pages pass `count=fmt_count(n)`, so the value arrives as "1,234"; the
    suffix depends on the number, not on the string, and a value with no
    digits at all reads as plural (a suffix is better than a brace).
    """
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        digits = "".join(ch for ch in value if ch.isdigit())
        return float(digits) if digits else 2.0
    return None


def normalise(language: str | None) -> str:
    code = str(language or "").lower()
    return code if code in LANGUAGES else DEFAULT_LANGUAGE
