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
    "nav.home": {"es": "inicio", "en": "home", "pt": "in\u00edcio"},
    "nav.dashboard": {"es": "dashboard", "en": "dashboard", "pt": "painel"},
    "nav.queue": {"es": "modos", "en": "queue", "pt": "modos"},
    "nav.brawlers": {"es": "brawlers", "en": "brawlers", "pt": "brawlers"},
    "nav.playstyles": {"es": "playstyles", "en": "playstyles", "pt": "playstyles"},
    "nav.history": {"es": "historial", "en": "history", "pt": "hist\u00f3rico"},
    "nav.profile": {"es": "perfil", "en": "profile", "pt": "perfil"},
    "nav.logs": {"es": "registros", "en": "logs", "pt": "registros"},
    "nav.settings": {"es": "ajustes", "en": "settings", "pt": "configura\u00e7\u00f5es"},
    "nav.debug": {"es": "debug", "en": "debug", "pt": "debug"},
    "nav.updates": {"es": "actualizaciones", "en": "updates", "pt": "atualiza\u00e7\u00f5es"},
    # ---- page headers
    "page.home.title": {"es": "inicio", "en": "home", "pt": "in\u00edcio"},
    "page.home.sub": {
        "es": "Un bot\u00f3n. El resto est\u00e1 cuando lo necesitas.",
        "en": "One button. The rest is there when you need it.",
        "pt": "Um bot\u00e3o. O resto est\u00e1 l\u00e1 quando voc\u00ea precisa.",
    },
    "page.dashboard.title": {"es": "dashboard", "en": "dashboard", "pt": "painel"},
    "page.dashboard.sub": {
        "es": "La sesi\u00f3n, el campo en vivo y la cola en una pantalla.",
        "en": "The session, the live field and the queue in one screen.",
        "pt": "A sess\u00e3o, o campo ao vivo e a fila em uma tela.",
    },
    "page.queue.title": {"es": "modos", "en": "queue", "pt": "modos"},
    "page.queue.sub": {
        "es": "Los 20 modos, en el orden del cerebro. Elige el siguiente.",
        "en": "The 20 modes, in the brain's own order. Pick the next.",
        "pt": "Os 20 modos, na ordem do c\u00e9rebro. Escolha o pr\u00f3ximo.",
    },
    "page.queue.count": {"es": "%d modos", "en": "%d modes", "pt": "%d modos"},
    "page.brawlers.title": {"es": "brawlers", "en": "brawlers", "pt": "brawlers"},
    "page.brawlers.sub": {
        "es": "La elecci\u00f3n autom\u00e1tica, por qu\u00e9 encaja y los {n} brawlers.",
        "en": "The auto pick, why it fits and the {n}-brawler roster.",
        "pt": "A escolha autom\u00e1tica, por que encaixa e os {n} brawlers.",
    },
    "page.playstyles.title": {"es": "playstyles", "en": "playstyles", "pt": "playstyles"},
    "page.playstyles.sub": {
        "es": "El archivo activo se carga una vez, al empezar la sesi\u00f3n.",
        "en": "The active file is loaded once, at the start of a session.",
        "pt": "O arquivo ativo \u00e9 carregado uma vez, no in\u00edcio da sess\u00e3o.",
    },
    "page.history.title": {"es": "historial", "en": "history", "pt": "hist\u00f3rico"},
    "page.history.sub": {
        "es": "Cada sesi\u00f3n, su resultado y sus n\u00fameros.",
        "en": "Every session, its result and its numbers.",
        "pt": "Cada sess\u00e3o, seu resultado e seus n\u00fameros.",
    },
    "page.profile.title": {"es": "perfil", "en": "profile", "pt": "perfil"},
    "page.profile.sub": {
        "es": "Cada sesi\u00f3n terminada deja un resultado que la elecci\u00f3n "
        "autom\u00e1tica usa.",
        "en": "Every finished session leaves a result the auto pick can use.",
        "pt": "Cada sess\u00e3o conclu\u00edda deixa um resultado que a escolha autom\u00e1tica usa.",
    },
    "page.logs.title": {"es": "registros", "en": "logs", "pt": "registros"},
    "page.logs.sub": {
        "es": "Escrito mientras el motor corre, lo m\u00e1s nuevo al final.",
        "en": "Written while the engine runs, newest at the bottom.",
        "pt": "Escrito enquanto o motor roda, o mais novo no fim.",
    },
    "page.settings.title": {"es": "ajustes", "en": "settings", "pt": "configura\u00e7\u00f5es"},
    "page.settings.sub": {
        "es": "La sesi\u00f3n, el motor y la carpeta de datos; el resto por defecto.",
        "en": "The session, the engine and the data folder; the rest are defaults.",
        "pt": "A sess\u00e3o, o motor e a pasta de dados; o resto \u00e9 padr\u00e3o.",
    },
    # ---- the debug page: the sandbox's own report, with no credentials
    "page.debug.title": {"es": "debug", "en": "debug", "pt": "debug"},
    "page.debug.sub": {
        "es": "Lo que el sandbox hace ahora: el motor, los archivos y el \u00faltimo cuadro.",
        "en": "What the sandbox is doing now: the engine, the files and the last frame.",
        "pt": "O que o sandbox faz agora: o motor, os arquivos e o \u00faltimo quadro.",
    },
    "page.updates.title": {
        "es": "actualizaciones",
        "en": "updates",
        "pt": "atualiza\u00e7\u00f5es",
    },
    "page.updates.sub": {
        "es": "Qu\u00e9 versi\u00f3n tienes, qu\u00e9 publica el repositorio y qu\u00e9 "
        "se aplicar\u00e1 al reiniciar.",
        "en": "What you have, what the repository publishes and what will apply on restart.",
        "pt": "O que voc\u00ea tem, o que o reposit\u00f3rio publica e o que ser\u00e1 "
        "aplicado ao reiniciar.",
    },
    # ---- updates: a state line, one row of facts and a policy
    "updates.current": {"es": "instalada", "en": "installed", "pt": "instalada"},
    "updates.latest": {"es": "\u00faltima", "en": "latest", "pt": "\u00faltima"},
    "updates.published": {"es": "publicada", "en": "published", "pt": "publicada"},
    "updates.repo": {"es": "repositorio", "en": "repository", "pt": "reposit\u00f3rio"},
    "updates.status": {"es": "estado", "en": "status", "pt": "estado"},
    "updates.changes": {"es": "cambios", "en": "changelog", "pt": "mudan\u00e7as"},
    "updates.mode": {"es": "pol\u00edtica", "en": "policy", "pt": "pol\u00edtica"},
    "updates.mode.notify": {"es": "solo avisar", "en": "notify only", "pt": "apenas avisar"},
    "updates.mode.stage": {
        "es": "descargar al reiniciar",
        "en": "download for restart",
        "pt": "baixar para reiniciar",
    },
    "updates.mode.hint": {
        "es": "solo avisar comprueba; descargar al reiniciar verifica la "
        "actualizaci\u00f3n y la guarda para el pr\u00f3ximo arranque.",
        "en": "notify only checks the release; download for restart verifies "
        "it and keeps it for the next start.",
        "pt": "apenas avisar verifica a vers\u00e3o; baixar para reiniciar "
        "valida a atualiza\u00e7\u00e3o e a guarda para a pr\u00f3xima abertura.",
    },
    "updates.button": {"es": "actualizaciones", "en": "updates",
                      "pt": "atualizações"},
    "updates.button_checking": {"es": "consultando", "en": "checking",
                               "pt": "verificando"},
    "updates.button_error": {"es": "reintentar", "en": "retry update",
                            "pt": "tentar de novo"},
    "updates.check": {"es": "comprobar", "en": "check now", "pt": "verificar"},
    "updates.check_again": {
        "es": "comprobar de nuevo",
        "en": "check again",
        "pt": "verificar de novo",
    },
    "updates.checking": {
        "es": "consultando GitHub",
        "en": "checking GitHub",
        "pt": "verificando GitHub",
    },
    "updates.download": {
        "es": "descargar actualizaci\u00f3n",
        "en": "download update",
        "pt": "baixar atualiza\u00e7\u00e3o",
    },
    "updates.downloading": {"es": "descargando", "en": "downloading", "pt": "baixando"},
    "updates.restart": {"es": "reiniciar VANTA", "en": "restart VANTA", "pt": "reiniciar VANTA"},
    "updates.downloading_note": {
        "es": "descargando y comprobando el SHA-256. todav\u00eda no se aplica nada.",
        "en": "downloading and checking the SHA-256. nothing is applied yet.",
        "pt": "baixando e conferindo o SHA-256. nada foi aplicado ainda.",
    },
    "updates.ready_note": {
        "es": "descargada y verificada. se aplica en el pr\u00f3ximo arranque.",
        "en": "downloaded and verified. it is applied the next time VANTA starts.",
        "pt": "baixada e verificada. ser\u00e1 aplicada na pr\u00f3xima abertura.",
    },
    "updates.error": {
        "es": "error de actualizaci\u00f3n",
        "en": "update error",
        "pt": "erro de atualiza\u00e7\u00e3o",
    },
    "updates.no_changelog": {
        "es": "la release no publica cambios.",
        "en": "the release does not publish a changelog.",
        "pt": "a release n\u00e3o publica mudan\u00e7as.",
    },
    "updates.notes": {
        "es": "p\u00e1gina de la release",
        "en": "release page",
        "pt": "p\u00e1gina da release",
    },
    "updates.empty.title": {
        "es": "a\u00fan no hay notas",
        "en": "no release notes yet",
        "pt": "ainda sem notas",
    },
    "updates.empty.hint": {
        "es": "pulsa comprobar para leer aqu\u00ed las notas de la \u00faltima versi\u00f3n.",
        "en": "check now to read the latest release notes here.",
        "pt": "clique em verificar para ler aqui as notas da \u00faltima vers\u00e3o.",
    },
    "updates.notice_available": {
        "es": "actualizaci\u00f3n {version}",
        "en": "update {version}",
        "pt": "atualiza\u00e7\u00e3o {version}",
    },
    "updates.notice_downloading": {
        "es": "descargando {percent}%",
        "en": "downloading {percent}%",
        "pt": "baixando {percent}%",
    },
    "updates.notice_ready": {
        "es": "reinicia para actualizar",
        "en": "restart to update",
        "pt": "reinicie para atualizar",
    },
    "updates.state.idle": {
        "es": "sin comprobar",
        "en": "not checked yet",
        "pt": "ainda n\u00e3o verificado",
    },
    "updates.state.checking": {
        "es": "consultando GitHub",
        "en": "checking GitHub",
        "pt": "verificando GitHub",
    },
    "updates.state.uptodate": {"es": "al d\u00eda", "en": "up to date", "pt": "atualizado"},
    "updates.state.available": {
        "es": "hay una versi\u00f3n nueva",
        "en": "a new version is available",
        "pt": "h\u00e1 uma vers\u00e3o nova",
    },
    "updates.state.downloading": {"es": "descargando", "en": "downloading", "pt": "baixando"},
    "updates.state.ready": {
        "es": "lista para reiniciar",
        "en": "ready to restart",
        "pt": "pronta para reiniciar",
    },
    "updates.state.error": {"es": "error", "en": "error", "pt": "erro"},
    # ---- start screen
    "home.tagline": {
        "es": "Brawl Stars \u00b7 granja de copas",
        "en": "Brawl Stars \u00b7 trophy farm",
        "pt": "Brawl Stars \u00b7 farm de trof\u00e9us",
    },
    # ---- the greeting: the part of the day, with no account name. Four
    # parts and not three: 22 h is night, not evening.
    "home.greeting.morning": {"es": "Buenos días", "en": "Good morning", "pt": "Bom dia"},
    "home.greeting.afternoon": {"es": "Buenas tardes", "en": "Good afternoon", "pt": "Boa tarde"},
    "home.greeting.evening": {"es": "Buenas noches", "en": "Good evening", "pt": "Boa noite"},
    "home.greeting.night": {"es": "Buenas noches", "en": "Good night", "pt": "Boa noite"},
    # ---- the band: what the next press will play, in four readings
    "home.mode": {"es": "modo", "en": "mode", "pt": "modo"},
    "home.band.pick": {"es": "elegido", "en": "pick", "pt": "escolhido"},
    "home.band.queue": {"es": "cola", "en": "queue", "pt": "fila"},
    "home.band.playstyle": {"es": "estilo", "en": "playstyle", "pt": "estilo"},
    "home.queued": {"es": "{count} modos", "en": "{count} modes", "pt": "{count} modos"},
    # ---- the rail: the queue the band counts, one mode at a time
    "home.next": {"es": "siguiente", "en": "next", "pt": "seguinte"},
    "home.queue.position": {"es": "{i} de {n}", "en": "{i} of {n}", "pt": "{i} de {n}"},
    "home.ready": {"es": "listo", "en": "ready", "pt": "pronto"},
    # ---- the week brief: seven days on the first screen, no extra click
    "home.brief.label": {
        "es": "\u00faltimos 7 d\u00edas",
        "en": "last 7 days",
        "pt": "\u00faltimos 7 dias",
    },
    "home.brief.loading": {
        "es": "leyendo esta semana\u2026",
        "en": "reading this week\u2026",
        "pt": "lendo esta semana\u2026",
    },
    "home.brief.empty": {
        "es": "Sin partidas decididas en los \u00faltimos 7 d\u00edas.",
        "en": "No decided matches in the last 7 days.",
        "pt": "Nenhuma partida decidida nos \u00faltimos 7 dias.",
    },
    "home.brief.error": {
        "es": "No se puede leer el historial.",
        "en": "History is not readable.",
        "pt": "N\u00e3o \u00e9 poss\u00edvel ler o hist\u00f3rico.",
    },
    "home.brief.retry": {"es": "reintentar", "en": "retry", "pt": "tentar de novo"},
    "home.brief.history": {"es": "historial", "en": "history", "pt": "hist\u00f3rico"},
    "home.brief.record": {
        "es": "{wins}G \u00b7 {losses}P",
        "en": "{wins}W \u00b7 {losses}L",
        "pt": "{wins}V \u00b7 {losses}D",
    },
    "home.brief.net": {"es": "{value} copas", "en": "{value} cups", "pt": "{value} trof\u00e9us"},
    "home.brief.today": {
        "es": "hoy \u00b7 {wins}G {losses}P \u00b7 {rate}% \u00b7 {minutes} min",
        "en": "today \u00b7 {wins}W {losses}L \u00b7 {rate}% \u00b7 {minutes} min",
        "pt": "hoje \u00b7 {wins}V {losses}D \u00b7 {rate}% \u00b7 {minutes} min",
    },
    "home.brief.goal": {
        "es": "meta {value} de {goal}",
        "en": "goal {value} of {goal}",
        "pt": "meta {value} de {goal}",
    },
    "home.brief.goal_reached": {
        "es": "meta {goal} lista",
        "en": "goal {goal} reached",
        "pt": "meta {goal} atingida",
    },
    "home.brief.goal_unknown": {
        "es": "meta: sin copas le\u00eddas",
        "en": "goal: no trophies read yet",
        "pt": "meta: sem trof\u00e9us lidos",
    },
    "home.brief.goal_streak": {
        "es": "{days}d en meta",
        "en": "{days}d at goal",
        "pt": "{days}d na meta",
    },
    # ---- the daily goal: a visible target for today, saved with settings
    "home.goal.label": {"es": "meta diaria", "en": "daily goal", "pt": "meta di\u00e1ria"},
    "home.goal.off": {"es": "meta apagada", "en": "goal off", "pt": "meta desligada"},
    "home.goal.set": {"es": "meta {goal}", "en": "goal {goal}", "pt": "meta {goal}"},
    "home.goal.value": {"es": "{done} / {goal}", "en": "{done} / {goal}", "pt": "{done} / {goal}"},
    "home.goal.left": {"es": "faltan {count}", "en": "{count} to go", "pt": "faltam {count}"},
    "home.goal.reached": {"es": "meta cumplida", "en": "goal reached", "pt": "meta alcan\u00e7ada"},
    "home.goal.none": {
        "es": "sin partidas hoy",
        "en": "no matches today",
        "pt": "nenhuma partida hoje",
    },
    "home.goal.week": {
        "es": "{met} de {total} en meta",
        "en": "{met} of {total} at goal",
        "pt": "{met} de {total} na meta",
    },
    "home.goal.streak": {"es": "{days}d en meta", "en": "{days}d at goal", "pt": "{days}d na meta"},
    "home.goal.streak.none": {"es": "sin racha", "en": "no streak", "pt": "sem sequ\u00eancia"},
    "home.goal.waiting": {
        "es": "leyendo el historial\u2026",
        "en": "reading history\u2026",
        "pt": "lendo o hist\u00f3rico\u2026",
    },
    "home.goal.unknown": {
        "es": "historial no disponible",
        "en": "history is not readable",
        "pt": "hist\u00f3rico indispon\u00edvel",
    },
    "home.goal.today": {"es": "partidas hoy", "en": "matches today", "pt": "partidas hoje"},
    "home.goal.pace.need": {
        "es": "{rate}/h para la meta",
        "en": "{rate}/h to goal",
        "pt": "{rate}/h para a meta",
    },
    "home.goal.pace.late": {
        "es": "el d\u00eda termin\u00f3",
        "en": "the day is closed",
        "pt": "o dia terminou",
    },
    "home.goal.eta": {
        "es": "~{time} para la meta",
        "en": "~{time} to goal",
        "pt": "~{time} para a meta",
    },
    "home.tilt.line": {
        "es": "{losses} p\u00e9rdidas seguidas \u00b7 pausa a las {limit}",
        "en": "{losses} losses in a row \u00b7 break at {limit}",
        "pt": "{losses} derrotas seguidas \u00b7 pausa em {limit}",
    },
    "home.tilt.line_one": {
        "es": "1 p\u00e9rdida seguida \u00b7 pausa a las {limit}",
        "en": "1 loss in a row \u00b7 break at {limit}",
        "pt": "1 derrota seguida \u00b7 pausa em {limit}",
    },
    "home.tilt.break": {
        "es": "pausa sugerida \u00b7 {minutes} min",
        "en": "break suggested \u00b7 {minutes} min",
        "pt": "pausa sugerida \u00b7 {minutes} min",
    },
    "home.limit.off": {
        "es": "l\u00edmite apagado",
        "en": "limit off",
        "pt": "limite desligado",
    },
    "home.limit.set": {
        "es": "l\u00edmite {minutes} min",
        "en": "limit {minutes} min",
        "pt": "limite {minutes} min",
    },
    "home.panic.hint": {"es": "parar", "en": "stop", "pt": "parar"},
    "home.running": {"es": "en marcha", "en": "running", "pt": "em execu\u00e7\u00e3o"},
    "home.paused": {"es": "en pausa", "en": "paused", "pt": "em pausa"},
    "home.start": {"es": "empezar", "en": "start", "pt": "iniciar"},
    "home.stop": {"es": "parar", "en": "stop", "pt": "parar"},
    # ---- the dashboard's cards: the screen a user looks at most
    "card.session": {"es": "sesi\u00f3n", "en": "session", "pt": "sess\u00e3o"},
    "card.situation": {"es": "situaci\u00f3n", "en": "situation", "pt": "situa\u00e7\u00e3o"},
    "card.live": {"es": "campo en vivo", "en": "live field", "pt": "campo ao vivo"},
    "card.queue": {"es": "cola", "en": "queue", "pt": "fila"},
    "session.clock": {
        "es": "reloj de la partida",
        "en": "match clock",
        "pt": "rel\u00f3gio da partida",
    },
    "session.goals": {"es": "goles", "en": "goals", "pt": "gols"},
    "session.goal": {"es": "gol", "en": "goal", "pt": "gol"},
    "session.of_clock": {"es": "de {clock}", "en": "of {clock}", "pt": "de {clock}"},
    "session.open": {"es": "sesión", "en": "session", "pt": "sessão"},
    "session.note": {
        "es": "Sesi\u00f3n local \u00b7 sin telemetr\u00eda",
        "en": "Local session \u00b7 no telemetry",
        "pt": "Sess\u00e3o local \u00b7 sem telemetria",
    },
    "session.space": {"es": "espacio", "en": "space", "pt": "espa\u00e7o"},
    "session.space_hint": {"es": "empezar / parar", "en": "start / stop", "pt": "iniciar / parar"},
    "session.close_hint": {
        "es": "Tab llega a Cerrar VANTA",
        "en": "Tab reaches Close VANTA",
        "pt": "Tab chega a Fechar VANTA",
    },
    "state.won": {"es": "ganada", "en": "won", "pt": "vencida"},
    "state.lost": {"es": "perdida", "en": "lost", "pt": "perdida"},
    "state.open": {"es": "abierta", "en": "open", "pt": "aberta"},
    "state.retrying": {"es": "reintentando", "en": "retrying", "pt": "tentando de novo"},
    "state.failed": {"es": "fallida", "en": "failed", "pt": "falhou"},
    "state.stalled": {"es": "estancada", "en": "stalled", "pt": "parada"},
    "state.close_app": {"es": "cerrar VANTA", "en": "close VANTA", "pt": "fechar VANTA"},
    "state.stopping": {"es": "deteniendo", "en": "stopping", "pt": "parando"},
    "state.break": {"es": "en descanso", "en": "on break", "pt": "em descanso"},
    "badge.stopping": {"es": "parando", "en": "stopping", "pt": "parando"},
    "state.retry": {"es": "reintento", "en": "retry", "pt": "retentar"},
    "badge.idle": {"es": "inactivo", "en": "idle", "pt": "inativo"},
    "badge.live": {"es": "en vivo", "en": "live", "pt": "ao vivo"},
    "badge.paused": {"es": "en pausa", "en": "paused", "pt": "em pausa"},
    "badge.retry": {"es": "reintento", "en": "retry", "pt": "retentar"},
    "badge.fail": {"es": "falla", "en": "fail", "pt": "falha"},
    "badge.stall": {"es": "parada", "en": "stall", "pt": "parada"},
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
    "badge.win": {"es": "victoria", "en": "win", "pt": "vit\u00f3ria"},
    "badge.loss": {"es": "derrota", "en": "loss", "pt": "derrota"},
    "badge.open": {"es": "abierta", "en": "open", "pt": "aberta"},
    "stage.match": {"es": "pensando", "en": "thinking", "pt": "pensando"},
    "stage.result": {"es": "resultado", "en": "result", "pt": "resultado"},
    "stage.lobby": {"es": "lobby", "en": "lobby", "pt": "lobby"},
    "stage.idle": {"es": "inactivo", "en": "idle", "pt": "inativo"},
    "rail.source": {"es": "c\u00f3digo fuente", "en": "source code", "pt": "c\u00f3digo-fonte"},
    "rail.play": {"es": "jugar", "en": "play", "pt": "jogar"},
    "rail.system": {"es": "sistema", "en": "system", "pt": "sistema"},
    "rail.license": {"es": "licencia MIT", "en": "MIT license", "pt": "licen\u00e7a MIT"},
    "rail.local": {"es": "local", "en": "local", "pt": "local"},
    "mode.simple": {"es": "simple", "en": "simple", "pt": "simples"},
    "mode.advanced": {"es": "avanzado", "en": "advanced", "pt": "avan\u00e7ado"},
    "situation.objective": {"es": "objetivo", "en": "objective", "pt": "objetivo"},
    "situation.threat": {"es": "amenaza", "en": "threat", "pt": "amea\u00e7a"},
    "situation.health": {"es": "salud", "en": "health", "pt": "vida"},
    "situation.super": {"es": "s\u00faper", "en": "super", "pt": "super"},
    "situation.waiting": {
        "es": "inicia una sesi\u00f3n para leer el campo",
        "en": "start a session to read the field",
        "pt": "inicie uma sess\u00e3o para ler o campo",
    },
    "situation.tiles": {
        "es": "%.1f casillas al objetivo",
        "en": "%.1f tiles to the objective",
        "pt": "%.1f casas at\u00e9 o objetivo",
    },
    "situation.held": {"es": "retenido: %s", "en": "held: %s", "pt": "retido: %s"},
    "situation.meters": {
        "es": "salud %s  \u00b7  munici\u00f3n %s  \u00b7  presi\u00f3n %s%s",
        "en": "health %s  \u00b7  ammo %s  \u00b7  pressure %s%s",
        "pt": "vida %s  \u00b7  muni\u00e7\u00e3o %s  \u00b7  press\u00e3o %s%s",
    },
    "queue.edit": {"es": "editar", "en": "edit", "pt": "editar"},
    "objective.basket": {"es": "canasta", "en": "basket", "pt": "cesta"},
    "objective.trophy": {"es": "trofeo", "en": "trophy", "pt": "trof\u00e9u"},
    "objective.wipeout": {"es": "limpieza", "en": "wipeout", "pt": "limpeza"},
    "objective.survive": {"es": "sobrevive", "en": "survive", "pt": "sobrevive"},
    "objective.boss": {"es": "jefe", "en": "boss", "pt": "chefe"},
    "objective.stars": {"es": "estrellas", "en": "stars", "pt": "estrelas"},
    "objective.safe": {"es": "caja", "en": "safe", "pt": "cofre"},
    "objective.zone": {"es": "zona", "en": "zone", "pt": "zona"},
    "objective.gems": {"es": "gemas", "en": "gems", "pt": "gemas"},
    "objective.ball": {"es": "bal\u00f3n", "en": "ball", "pt": "bola"},
    "live.goal": {"es": "gol", "en": "goal", "pt": "gol"},
    "key.space": {"es": "espacio", "en": "space", "pt": "espa\u00e7o"},
    "farm.cups": {"es": "copas hoy", "en": "cups today", "pt": "copas hoje"},
    "farm.per_hour": {"es": "copas por hora", "en": "cups per hour", "pt": "copas por hora"},
    "farm.winrate": {"es": "winrate", "en": "win rate", "pt": "winrate"},
    "farm.streak": {"es": "racha", "en": "streak", "pt": "sequ\u00eancia"},
    "farm.brawler": {"es": "brawler actual", "en": "current brawler", "pt": "brawler atual"},
    "farm.waiting": {"es": "\u2014", "en": "\u2014", "pt": "\u2014"},
    "stat.fps": {"es": "cuadros por segundo", "en": "frame rate", "pt": "quadros por segundo"},
    "stat.frames": {"es": "cuadros", "en": "frames", "pt": "quadros"},
    "stat.actions": {"es": "acciones", "en": "actions", "pt": "a\u00e7\u00f5es"},
    "stat.errors": {"es": "errores", "en": "errors", "pt": "erros"},
    "weights.objective": {"es": "objetivo", "en": "objective", "pt": "objetivo"},
    "weights.fight": {"es": "pelea", "en": "fight", "pt": "luta"},
    "weights.defend": {"es": "defiende", "en": "defend", "pt": "defende"},
    "weights.survive": {"es": "sobrevive", "en": "survive", "pt": "sobrevive"},
    # ---- the playstyles, the history and the logs
    "playstyles.reload": {"es": "recargar", "en": "reload", "pt": "recarregar"},
    "playstyles.open_folder": {"es": "abrir carpeta", "en": "open folder", "pt": "abrir pasta"},
    "playstyles.import": {"es": "importar", "en": "import", "pt": "importar"},
    "playstyles.import.title": {
        "es": "Importar un archivo de playstyle",
        "en": "Import a playstyle file",
        "pt": "Importar um arquivo de playstyle",
    },
    "playstyles.import.filter": {
        "es": "archivo de playstyle",
        "en": "playstyle file",
        "pt": "arquivo de playstyle",
    },
    "playstyles.active": {"es": "activo", "en": "active", "pt": "ativo"},
    "playstyles.use": {"es": "usar", "en": "use", "pt": "usar"},
    "playstyles.coach.title": {"es": "coach de playstyle", "en": "playstyle coach", "pt": "coach de playstyle"},
    "playstyles.coach.badge": {"es": "tus partidas", "en": "own data", "pt": "suas partidas"},
    "playstyles.coach.use": {"es": "usar mejor", "en": "use best", "pt": "usar melhor"},
    "playstyles.coach.none": {
        "es": "sin partidas decididas en {mode} con un playstyle; juega 2 partidas terminadas para ver una recomendacion",
        "en": "no decided playstyle matches in {mode} yet; play 2 finished matches for a recommendation",
        "pt": "sem partidas decididas em {mode} com um playstyle; joga 2 partidas terminadas para ver uma recomendacao",
    },
    "playstyles.coach.pick": {
        "es": "{mode} · el coach sugiere {style}: {record} ({rate}) en {finished} partidas terminadas",
        "en": "{mode} · coach suggests {style}: {record} ({rate}) over {finished} finished matches",
        "pt": "{mode} · o coach sugere {style}: {record} ({rate}) em {finished} partidas terminadas",
    },
    "playstyles.coach.pick.small": {
        "es": "{mode} · muestra corta: {style} va {record} ({rate}) en {finished} partidas terminadas",
        "en": "{mode} · small sample: {style} is {record} ({rate}) over {finished} finished matches",
        "pt": "{mode} · amostra curta: {style} esta {record} ({rate}) em {finished} partidas terminadas",
    },
    "playstyles.coach.row": {
        "es": "{style} — {record} · {rate} · {finished} terminadas",
        "en": "{style} — {record} · {rate} · {finished} finished",
        "pt": "{style} — {record} · {rate} · {finished} terminadas",
    },
    "playstyles.coach.row.open": {
        "es": "{style} — {n} sesiones · sin partidas decididas",
        "en": "{style} — {n} sessions · no decided matches",
        "pt": "{style} — {n} sessoes · sem partidas decididas",
    },
    "playstyles.coach.best": {"es": "mejor", "en": "best", "pt": "melhor"},
    "playstyles.coach.active": {"es": "activo", "en": "active", "pt": "ativo"},
    "playstyles.coach.ok": {"es": "ok", "en": "ok", "pt": "ok"},
    "playstyles.coach.changed": {
        "es": "el coach cambi\u00f3 a {new} (antes {old}) \u00b7 {record} \u00b7 {rate}",
        "en": "coach changed to {new} (was {old}) \u00b7 {record} \u00b7 {rate}",
        "pt": "o coach mudou para {new} (antes {old}) \u00b7 {record} \u00b7 {rate}",
    },
    "playstyles.options.title": {
        "es": "opciones del playstyle",
        "en": "playstyle options",
        "pt": "op\u00e7\u00f5es do playstyle",
    },
    "playstyles.options.reset": {
        "es": "restablecer",
        "en": "reset",
        "pt": "redefinir",
    },
    "playstyles.no_description": {
        "es": "sin descripci\u00f3n",
        "en": "no description",
        "pt": "sem descri\u00e7\u00e3o",
    },
    "playstyles.note": {
        "es": "Sin importaciones, sin archivos, sin red: suelta un .pyla en "
        "%s y recarga. Los archivos incluidos viven en %s.",
        "en": "No imports, no files, no network. Drop a .pyla in "
        "%s and hit reload. Bundled files live in %s.",
        "pt": "Sem importa\u00e7\u00f5es, sem arquivos, sem rede: solta um .pyla "
        "em %s e recarrega. Os arquivos inclu\u00eddos vivem em %s.",
    },
    "history.sessions": {"es": "sesiones", "en": "sessions", "pt": "sess\u00f5es"},
    "history.recorded": {"es": "grabado", "en": "recorded", "pt": "gravado"},
    "history.frames": {"es": "cuadros", "en": "frames", "pt": "quadros"},
    "history.disk": {"es": "en disco", "en": "on disk", "pt": "no disco"},
    "history.open_folder": {"es": "abrir carpeta", "en": "open folder", "pt": "abrir pasta"},
    "history.row_meta": {"es": "%s  ·  %s", "en": "%s  ·  %s", "pt": "%s  ·  %s"},
    "history.one_frame": {"es": "1 cuadro", "en": "1 frame", "pt": "1 quadro"},
    "history.goals": {"es": "{count} gol{es}", "en": "{count} goal{s}", "pt": "{count} gol{s}"},
    "history.kills": {"es": "{count} baja{s}", "en": "{count} kill{s}", "pt": "{count} abate{s}"},
    "history.deaths": {
        "es": "{count} muerte{s}",
        "en": "{count} death{s}",
        "pt": "{count} morte{s}",
    },
    "history.damage": {
        "es": "{count} de da\u00f1o",
        "en": "{count} damage",
        "pt": "{count} de dano",
    },
    "history.n_frames": {"es": "{count} cuadros", "en": "{count} frames", "pt": "{count} quadros"},
    "history.session.compare": {
        "es": "hoy %s \u00b7 media 7 d\u00edas %s",
        "en": "today %s \u00b7 7-day avg %s",
        "pt": "hoje %s \u00b7 m\u00e9dia 7 dias %s",
    },
    "history.session.none": {
        "es": "sin sesiones esta semana",
        "en": "no sessions this week",
        "pt": "sem sess\u00f5es esta semana",
    },
    "history.live.title": {
        "es": "sesiones en vivo",
        "en": "live sessions",
        "pt": "sess\u00f5es ao vivo",
    },
    "history.live.avg": {
        "es": "lobby medio %ds",
        "en": "avg lobby %ds",
        "pt": "lobby m\u00e9dio %ds",
    },
    "history.live.none": {"es": "sin lobbies", "en": "no lobbies", "pt": "sem lobbies"},
    "history.live.empty": {
        "es": "A\u00fan no hay sesiones en vivo en esta ventana.",
        "en": "No live sessions in this window yet.",
        "pt": "Ainda n\u00e3o h\u00e1 sess\u00f5es ao vivo nesta janela.",
    },
    "history.live.week": {
        "es": "media de lobby %s (7 sesiones)",
        "en": "lobby avg %s (last 7)",
        "pt": "m\u00e9dia de lobby %s (7 sess\u00f5es)",
    },
    "history.live.week.none": {
        "es": "sin esperas de lobby grabadas",
        "en": "no recorded lobby waits",
        "pt": "sem sess\u00f5es esta semana",
    },
    "history.live.score": {
        "es": "victorias {wins} \u00b7 derrotas {losses} \u00b7 {rate}% \u00e9xito",
        "en": "wins {wins} \u00b7 losses {losses} \u00b7 {rate}% win rate",
        "pt": "vit\u00f3rias {wins} \u00b7 derrotas {losses} \u00b7 {rate}% sucesso",
    },
    "history.live.score.none": {
        "es": "sin resultados cerrados",
        "en": "no closed results",
        "pt": "sem resultados fechados",
    },
    "history.trophies.title": {
        "es": "trofeos por d\u00eda",
        "en": "trophies by day",
        "pt": "trofeus por dia",
    },
    "history.trophies.sub": {
        "es": "neto \u00b7 historial del farm \u00b7 7 d\u00edas",
        "en": "net \u00b7 farm ledger \u00b7 7 days",
        "pt": "l\u00edquido \u00b7 hist\u00f3rico do farm \u00b7 7 dias",
    },
    "history.trophies.none": {
        "es": "Sin cambios de trofeos en el historial del farm.",
        "en": "No trophy changes in the farm ledger.",
        "pt": "Sem mudan\u00e7as de trof\u00e9us no hist\u00f3rico do farm.",
    },
    "history.trophies.peak": {"es": "pico {count}", "en": "peak {count}", "pt": "pico {count}"},
    "history.drawdown.title": {
        "es": "ca\u00edda de trofeos",
        "en": "trophy drawdown",
        "pt": "queda de trof\u00e9us",
    },
    "history.drawdown.sub": {
        "es": "neto acumulado \u00b7 historial del farm \u00b7 28 d\u00edas",
        "en": "cumulative net \u00b7 farm ledger \u00b7 28 days",
        "pt": "l\u00edquido acumulado \u00b7 hist\u00f3rico do farm \u00b7 28 dias",
    },
    "history.drawdown.none": {
        "es": "Sin cambios de trofeos en el historial del farm.",
        "en": "No trophy changes in the farm ledger.",
        "pt": "Sem mudan\u00e7as de trof\u00e9us no hist\u00f3rico do farm.",
    },
    "history.drawdown.peak": {"es": "pico {value}", "en": "peak {value}", "pt": "pico {value}"},
    "history.drawdown.max": {
        "es": "m\u00e1x {value}",
        "en": "max {value}",
        "pt": "m\u00e1x {value}",
    },
    "history.underwater.title": {
        "es": "bajo el pico",
        "en": "trophy underwater",
        "pt": "sob o pico",
    },
    "history.underwater.sub": {
        "es": "historial del farm \u00b7 28 d\u00edas",
        "en": "farm ledger \u00b7 28 days",
        "pt": "hist\u00f3rico do farm \u00b7 28 dias",
    },
    "history.underwater.summary": {
        "es": "bajo el pico {days}/{known} d\u00edas \u00b7 m\u00e1s largo {longest} d \u00b7 ahora {current} d",
        "en": "underwater {days}/{known} recorded \u00b7 longest {longest}d \u00b7 now {current}d",
        "pt": "sob o pico {days}/{known} dias \u00b7 maior {longest} d \u00b7 agora {current} d",
    },
    "history.underwater.none": {
        "es": "Sin d\u00edas de trofeos registrados bajo el pico.",
        "en": "No recorded trophy days below the peak.",
        "pt": "Sem dias de trof\u00e9us registrados sob o pico.",
    },
    "history.underwater.peak": {"es": "pico 0", "en": "peak 0", "pt": "pico 0"},
    "history.underwater.deep": {"es": "fondo {value}", "en": "deep {value}", "pt": "fundo {value}"},
    "history.weekday.title": {
        "es": "trofeos por d\u00eda de la semana",
        "en": "trophies by weekday",
        "pt": "trofeus por dia da semana",
    },
    "history.weekday.sub": {
        "es": "neto por partida \u00b7 historial del farm \u00b7 28 d\u00edas",
        "en": "net per match \u00b7 farm ledger \u00b7 28 days",
        "pt": "l\u00edquido por partida \u00b7 hist\u00f3rico do farm \u00b7 28 dias",
    },
    "history.weekday.best": {
        "es": "mejor {day} {net}",
        "en": "best {day} {net}",
        "pt": "melhor {day} {net}",
    },
    "history.trophyhours.title": {
        "es": "trofeos por hora",
        "en": "trophies by hour",
        "pt": "trofeus por hora",
    },
    "history.trophyhours.sub": {
        "es": "neto \u00b7 historial del farm \u00b7 7 d\u00edas",
        "en": "net \u00b7 farm ledger \u00b7 7 days",
        "pt": "l\u00edquido \u00b7 hist\u00f3rico do farm \u00b7 7 dias",
    },
    "history.trophyhours.none": {
        "es": "Sin horarios de trofeos en el historial del farm.",
        "en": "No trophy hours in the farm ledger.",
        "pt": "Sem hor\u00e1rios de trof\u00e9us no hist\u00f3rico do farm.",
    },
    "history.brawlers.title": {
        "es": "brawlers de la semana",
        "en": "brawler week",
        "pt": "brawlers da semana",
    },
    "history.brawlers.sub": {
        "es": "tasa de victoria \u00b7 7 d\u00edas",
        "en": "win rate \u00b7 last 7 days",
        "pt": "taxa de vit\u00f3ria \u00b7 7 dias",
    },
    "history.brawlers.best": {
        "es": "mejor {brawler} {rate}%",
        "en": "best {brawler} {rate}%",
        "pt": "melhor {brawler} {rate}%",
    },
    "history.brawlers.none": {
        "es": "Sin partidas decididas en los \u00faltimos 7 d\u00edas.",
        "en": "No decided matches in the last 7 days.",
        "pt": "Sem partidas decididas nos \u00faltimos 7 dias.",
    },
    "history.trophy_brawlers.title": {
        "es": "copas por brawler",
        "en": "trophies by brawler",
        "pt": "copas por brawler",
    },
    "history.trophy_brawlers.sub": {
        "es": "copas netas · 7 días",
        "en": "net trophies · last 7 days",
        "pt": "copas líquidas · 7 dias",
    },
    "history.trophy_brawlers.top": {
        "es": "mejor {brawler} {value}",
        "en": "top {brawler} {value}",
        "pt": "melhor {brawler} {value}",
    },
    "history.trophy_brawlers.matches": {
        "es": "{n} partida{s}",
        "en": "{n} match{es}",
        "pt": "{n} partida{s}",
    },
    "history.trophy_brawlers.none": {
        "es": "Sin copas registradas en los últimos 7 días.",
        "en": "No trophy rows in the last 7 days.",
        "pt": "Sem copas registradas nos últimos 7 dias.",
    },
    "history.trophy_goal.title": {
        "es": "meta de copas",
        "en": "trophy goal",
        "pt": "meta de trof\u00e9us",
    },
    "history.trophy_goal.sub": {
        "es": "neto por d\u00eda vs la meta \u00b7 7 d\u00edas",
        "en": "net per day vs the goal \u00b7 7 days",
        "pt": "l\u00edquido por dia vs a meta \u00b7 7 dias",
    },
    "history.trophy_goal.off": {
        "es": "meta de copas apagada",
        "en": "trophy goal off",
        "pt": "meta de trof\u00e9us desligada",
    },
    "history.trophy_goal.none": {
        "es": "Sin copas registradas en los \u00faltimos 7 d\u00edas.",
        "en": "No trophy rows in the last 7 days.",
        "pt": "Sem copas registradas nos \u00faltimos 7 dias.",
    },
    "history.trophy_goal.met": {
        "es": "{met}/{total} d\u00edas en meta",
        "en": "{met}/{total} days at goal",
        "pt": "{met}/{total} dias na meta",
    },
    "history.trophy_goal.streak": {
        "es": "{days}d seguidos",
        "en": "{days}d in a row",
        "pt": "{days}d seguidos",
    },
    "history.trophy_goal.goal": {
        "es": "meta {goal}",
        "en": "goal {goal}",
        "pt": "meta {goal}",
    },
    "history.trend.title": {
        "es": "tendencia de victorias",
        "en": "win rate trend",
        "pt": "tend\u00eancia de vit\u00f3rias",
    },
    "history.trend.none": {
        "es": "Sin partidas decididas en los \u00faltimos 14 d\u00edas.",
        "en": "No decided matches in the last 14 days.",
        "pt": "Sem partidas decididas nos \u00faltimos 14 dias.",
    },
    "history.trend.none_this": {
        "es": "sin partidas esta semana \u00b7 antes {last}%",
        "en": "no decided matches this week \u00b7 prior {last}%",
        "pt": "sem partidas nesta semana \u00b7 antes {last}%",
    },
    "history.trend.single": {
        "es": "esta semana {this}% \u00b7 {matches} decididas \u00b7 sin muestra anterior",
        "en": "this week {this}% \u00b7 {matches} decided \u00b7 no prior sample",
        "pt": "esta semana {this}% \u00b7 {matches} decididas \u00b7 sem amostra anterior",
    },
    "history.trend.same": {"es": "igual", "en": "same", "pt": "igual"},
    "history.trend.points": {"es": "{value} pts", "en": "{value} pts", "pt": "{value} pts"},
    "history.trend.compare": {
        "es": "esta semana {this}% \u00b7 antes {last}% \u00b7 {change}",
        "en": "this week {this}% \u00b7 prior {last}% \u00b7 {change}",
        "pt": "esta semana {this}% \u00b7 antes {last}% \u00b7 {change}",
    },
    "history.trend.day": {"es": "d\u00eda", "en": "day", "pt": "dia"},
    "history.modes.title": {
        "es": "tasa de victoria por modo",
        "en": "win rate by mode",
        "pt": "taxa de vit\u00f3ria por modo",
    },
    "history.modes.sub": {
        "es": "partidas decididas \u00b7 \u00faltimos 7 d\u00edas",
        "en": "decided matches \u00b7 last 7 days",
        "pt": "partidas decididas \u00b7 \u00faltimos 7 dias",
    },
    "history.modes.best": {
        "es": "mejor {mode} {rate}% \u00b7 {matches} decididas",
        "en": "best {mode} {rate}% \u00b7 {matches} decided",
        "pt": "melhor {mode} {rate}% \u00b7 {matches} decididas",
    },
    "history.modes.count": {
        "es": "{modes} modos \u00b7 {matches} decididas",
        "en": "{modes} modes \u00b7 {matches} decided",
        "pt": "{modes} modos \u00b7 {matches} decididas",
    },
    "history.modes.none": {
        "es": "Sin partidas decididas en los \u00faltimos 7 d\u00edas.",
        "en": "No decided matches in the last 7 days.",
        "pt": "Sem partidas decididas nos \u00faltimos 7 dias.",
    },
    "history.modes.table": {"es": "tabla", "en": "table", "pt": "tabela"},
    "history.modes.hide": {"es": "ocultar", "en": "hide", "pt": "ocultar"},
    "history.modes.mode": {"es": "modo", "en": "mode", "pt": "modo"},
    "history.modes.matches": {"es": "partidas", "en": "matches", "pt": "partidas"},
    "history.modes.wins": {"es": "ganadas", "en": "wins", "pt": "vit\u00f3rias"},
    "history.modes.rate": {"es": "victorias", "en": "rate", "pt": "taxa"},
    "history.hours.title": {"es": "hora del d\u00eda", "en": "time of day", "pt": "hora do dia"},
    "history.hours.sub": {
        "es": "tasa de victoria \u00b7 7 d\u00edas",
        "en": "win rate \u00b7 last 7 days",
        "pt": "taxa de vit\u00f3ria \u00b7 7 dias",
    },
    "history.hours.none": {
        "es": "Sin partidas decididas en los \u00faltimos 7 d\u00edas.",
        "en": "No decided matches in the last 7 days.",
        "pt": "Sem partidas decididas nos \u00faltimos 7 dias.",
    },
    "history.recent.title": {"es": "forma reciente", "en": "recent form", "pt": "forma recente"},
    "history.recent.sub": {
        "es": "\u00faltimas 10 decididas \u00b7 de viejo a nuevo",
        "en": "last 10 decided \u00b7 oldest to newest",
        "pt": "\u00faltimas 10 decididas \u00b7 de antigo a novo",
    },
    "history.recent.none": {
        "es": "A\u00fan no hay partidas decididas.",
        "en": "No decided matches yet.",
        "pt": "Ainda n\u00e3o h\u00e1 partidas decididas.",
    },
    "history.recent.score": {
        "es": "{wins}V \u00b7 {losses}D \u00b7 {rate}%",
        "en": "{wins}W \u00b7 {losses}L \u00b7 {rate}%",
        "pt": "{wins}V \u00b7 {losses}D \u00b7 {rate}%",
    },
    "history.recent.streak": {
        "es": "racha {streak}",
        "en": "streak {streak}",
        "pt": "sequ\u00eancia {streak}",
    },
    "history.recent.old": {"es": "viejo", "en": "oldest", "pt": "antigo"},
    "history.recent.new": {"es": "nuevo", "en": "newest", "pt": "novo"},
    "history.streaks.title": {"es": "rachas", "en": "streaks", "pt": "sequ\u00eancias"},
    "history.streaks.best_win": {
        "es": "mejor racha ganada",
        "en": "best win streak",
        "pt": "melhor sequ\u00eancia de vit\u00f3rias",
    },
    "history.streaks.worst_loss": {
        "es": "peor racha perdida",
        "en": "worst loss streak",
        "pt": "pior sequ\u00eancia de derrotas",
    },
    "history.streaks.current": {
        "es": "racha actual",
        "en": "current run",
        "pt": "sequ\u00eancia atual",
    },
    "history.streaks.none": {
        "es": "A\u00fan no hay partidas decididas.",
        "en": "No decided matches yet.",
        "pt": "Ainda n\u00e3o h\u00e1 partidas decididas.",
    },
    "history.streaks.sub": {
        "es": "decididas: {n}",
        "en": "decided: {n}",
        "pt": "decididas: {n}",
    },
    "history.records.title": {
        "es": "récords",
        "en": "records",
        "pt": "recordes",
    },
    "history.records.none": {
        "es": "Aún no hay partidas decididas.",
        "en": "No decided matches yet.",
        "pt": "Ainda não há partidas decididas.",
    },
    "history.records.sub": {
        "es": "historial completo · decididas: {n}",
        "en": "all-time · decided: {n}",
        "pt": "histórico completo · decididas: {n}",
    },
    "history.records.longest": {
        "es": "sesión más larga",
        "en": "longest session",
        "pt": "sessão mais longa",
    },
    "history.records.fastest_win": {
        "es": "victoria más rápida",
        "en": "fastest win",
        "pt": "vitória mais rápida",
    },
    "history.records.biggest_day": {
        "es": "más partidas en un día",
        "en": "most matches in a day",
        "pt": "mais partidas num dia",
    },
    "history.records.best_day": {
        "es": "mejor día por % de victorias",
        "en": "best win rate day",
        "pt": "melhor dia por % de vitórias",
    },
    "history.records.most_kills": {
        "es": "más bajas",
        "en": "most kills",
        "pt": "mais abates",
    },
    "history.records.most_damage": {
        "es": "más daño",
        "en": "most damage",
        "pt": "mais dano",
    },
    "history.records.day": {
        "es": "{date} · {wins}V {losses}D",
        "en": "{date} · {wins}W {losses}L",
        "pt": "{date} · {wins}V {losses}D",
    },
    "history.recap": {"es": "copiar resumen", "en": "copy recap", "pt": "copiar resumo"},
    "history.summary": {"es": "resumen md", "en": "md summary", "pt": "resumo md"},
    "history.live.stuck": {
        "es": "lobby lento \u00b7 %ds",
        "en": "slow lobby \u00b7 %ds",
        "pt": "lobby lento \u00b7 %ds",
    },
    "history.live.row": {
        "es": "%s  ·  %s  ·  %d fps  ·  lobby %s",
        "en": "%s  ·  %s  ·  %d fps  ·  lobby %s",
        "pt": "%s  ·  %s  ·  %d fps  ·  lobby %s",
    },
    "history.live.win": {"es": "victoria", "en": "win", "pt": "vit\u00f3ria"},
    "history.live.loss": {"es": "derrota", "en": "loss", "pt": "derrota"},
    "history.live.failed": {"es": "fallo", "en": "failed", "pt": "falha"},
    "history.live.stopped": {"es": "detenida", "en": "stopped", "pt": "parada"},
    "history.live.ended": {"es": "terminada", "en": "ended", "pt": "terminada"},
    "logs.clear": {"es": "limpiar", "en": "clear", "pt": "limpar"},
    "logs.open_folder": {"es": "abrir carpeta", "en": "open folder", "pt": "abrir pasta"},
    "logs.copy": {"es": "copiar", "en": "copy", "pt": "copiar"},
    "logs.save": {"es": "guardar", "en": "save log", "pt": "salvar"},
    # ---- the console filter (0.7.9)
    "logs.filter.label": {"es": "filtrar", "en": "filter", "pt": "filtrar"},
    "logs.filter.clear": {"es": "limpiar", "en": "clear", "pt": "limpar"},
    "logs.filter.none": {
        "es": "ninguna l\u00ednea coincide",
        "en": "no lines match",
        "pt": "nenhuma linha coincide",
    },
    "logs.filter.count": {
        "es": "{matched} de {total} l\u00edneas",
        "en": "{matched} of {total} lines",
        "pt": "{matched} de {total} linhas",
    },
    # ---- the draft co-pilot card
    "draft.title": {
        "es": "copiloto de draft", "en": "draft co-pilot", "pt": "copiloto de draft",
    },
    "draft.map": {"es": "mapa", "en": "map", "pt": "mapa"},
    "draft.plan": {"es": "plan", "en": "plan", "pt": "plano"},
    "draft.ban": {"es": "vetar", "en": "ban", "pt": "vetar"},
    "draft.tag_ban": {"es": "veto", "en": "ban", "pt": "veto"},
    "log.draft_bans": {
        "es": "vista de vetos: 3 amenazas", "en": "ban view: top 3 threats",
        "pt": "vista de vetos: 3 ameaças",
    },
    "draft.side_ally": {"es": "aliado", "en": "ally", "pt": "aliado"},
    "draft.side_foe": {"es": "rival", "en": "foe", "pt": "rival"},
    "draft.none": {"es": "sin pick", "en": "no pick", "pt": "sem pick"},
    "draft.bans": {
        "es": "vetados: {n}", "en": "banned: {n}", "pt": "vetados: {n}",
    },
    "draft.export": {"es": "meta", "en": "meta", "pt": "meta"},
    "draft.load": {"es": "cargar", "en": "load", "pt": "carregar"},
    "draft.no_snapshot": {
        "es": "solo ajuste local · sin snapshot meta",
        "en": "local fit only · no meta snapshot",
        "pt": "apenas ajuste local · sem snapshot meta",
    },
    "draft.meta_line": {
        "es": "meta local: {source} · {brawlers} brawlers · {maps} mapas",
        "en": "local meta: {source} · {brawlers} brawlers · {maps} maps",
        "pt": "meta local: {source} · {brawlers} brawlers · {maps} mapas",
    },
    "draft.owned": {
        "es": "grupo propio: {n}", "en": "owned pool: {n}", "pt": "grupo próprio: {n}",
    },
    "draft.loaded": {
        "es": "meta cargada: {brawlers} brawlers · {maps} mapas",
        "en": "meta loaded: {brawlers} brawlers · {maps} maps",
        "pt": "meta carregada: {brawlers} brawlers · {maps} mapas",
    },
    "draft.saved": {
        "es": "meta guardada: {name}", "en": "meta saved: {name}",
        "pt": "meta salva: {name}",
    },
    "draft.save_failed": {
        "es": "no se pudo guardar la meta: {error}",
        "en": "could not save the meta: {error}",
        "pt": "não foi possível salvar a meta: {error}",
    },
    "draft.missing": {
        "es": "no hay draft-meta.json en la carpeta de registros · pulsa meta para crear la plantilla",
        "en": "no draft-meta.json in the logs folder · press meta to write a template",
        "pt": "não há draft-meta.json na pasta de registros · aperte meta para criar o modelo",
    },
    "draft.invalid": {
        "es": "meta inválida: {error}", "en": "invalid meta: {error}",
        "pt": "meta inválida: {error}",
    },
    "draft.fit_only": {
        "es": "solo ajuste local", "en": "local fit only", "pt": "apenas ajuste local",
    },
    "draft.own": {
        "es": "propio {wins}-{losses} en {mode}",
        "en": "own {wins}-{losses} in {mode}",
        "pt": "próprio {wins}-{losses} em {mode}",
    },
    "draft.own_need": {
        "es": "propio {finished}/{need} decididas",
        "en": "own {finished}/{need} decided",
        "pt": "próprio {finished}/{need} decididas",
    },
    "draft.meta_tier": {
        "es": "meta {tier}", "en": "meta {tier}", "pt": "meta {tier}",
    },
    "draft.meta_score": {
        "es": "meta {score}%", "en": "meta {score}%", "pt": "meta {score}%",
    },
    "draft.map_pick": {
        "es": "pick de mapa #{rank}", "en": "map pick #{rank}",
        "pt": "pick de mapa #{rank}",
    },
    "draft.counters": {
        "es": "contra: {names}", "en": "counters: {names}", "pt": "contra: {names}",
    },
    "draft.synergy": {
        "es": "sinergia: {names}", "en": "synergy: {names}", "pt": "sinergia: {names}",
    },
    "draft.tag_meta": {
        "es": "meta {tier}", "en": "meta {tier}", "pt": "meta {tier}",
    },
    "draft.tag_map": {
        "es": "mapa #{rank}", "en": "map #{rank}", "pt": "mapa #{rank}",
    },
    "draft.fit": {
        "es": "{match}% ajuste", "en": "{match}% fit", "pt": "{match}% ajuste",
    },
    "draft.score": {
        "es": "{score}%", "en": "{score}%", "pt": "{score}%",
    },
    "draft.no_map": {
        "es": "sin mapa para este modo", "en": "no map for this mode",
        "pt": "sem mapa para este modo",
    },
    "draft.brief": {
        "es": "resumen: {line}", "en": "brief: {line}", "pt": "resumo: {line}",
    },
    "draft.history": {
        "es": "historial: {line}", "en": "history: {line}",
        "pt": "hist\u00f3rico: {line}",
    },
    "draft.no_pick": {
        "es": "sin pick en el grupo", "en": "no pick in the pool",
        "pt": "sem pick no grupo",
    },
    "draft.why": {
        "es": "por qu\u00e9: {line}", "en": "why: {line}", "pt": "por qu\u00ea: {line}",
    },
    "draft.why_none": {
        "es": "sin datos para explicar", "en": "no data to explain",
        "pt": "sem dados para explicar",
    },
    "draft.live": {
        "es": "en vivo: {line}", "en": "live: {line}", "pt": "ao vivo: {line}",
    },
    "draft.live_none": {
        "es": "a\u00f1ade rivales para ver la respuesta a cada uno",
        "en": "add enemies to see the answer for each one",
        "pt": "adicione rivais para ver a resposta de cada um",
    },
    "draft.winrate": {
        "es": "victorias: {line}", "en": "winrate: {line}", "pt": "vit\u00f3rias: {line}",
    },
    "draft.foe_add": {
        "es": "rival", "en": "enemy", "pt": "rival",
    },
    "draft.foe_clear": {
        "es": "limpiar", "en": "clear", "pt": "limpar",
    },
    "draft.foe_hint": {
        "es": "nombre o id del rival y Enter", "en": "enemy name or id, then Enter",
        "pt": "nome ou id do rival e Enter",
    },
    "log.draft_plan": {
        "es": "plan de draft: 6 turnos", "en": "draft plan: 6 slots",
        "pt": "plano de draft: 6 turnos",
    },
    "log.draft_picks": {
        "es": "vista de picks: 3 mejores", "en": "picks view: top 3",
        "pt": "vista de picks: 3 melhores",
    },
    # ---- the profile page
    "profile.sessions": {"es": "sesiones", "en": "sessions", "pt": "sess\u00f5es"},
    "profile.won": {"es": "ganadas", "en": "won", "pt": "vencidas"},
    "profile.goals": {"es": "goles", "en": "goals", "pt": "gols"},
    "profile.win": {"es": "tasa de victorias", "en": "win rate", "pt": "taxa de vit\u00f3rias"},
    "profile.time": {"es": "tiempo jugado", "en": "time played", "pt": "tempo jogado"},
    "profile.no_matches": {
        "es": "Todav\u00eda no hay partidas terminadas  \u00b7  los paros "
        "tempranos est\u00e1n abiertos, no son derrotas",
        "en": "No finished matches yet  \u00b7 early stops are open, not losses",
        "pt": "Ainda n\u00e3o h\u00e1 partidas terminadas  \u00b7  as paradas "
        "cedo est\u00e3o abertas, n\u00e3o s\u00e3o derrotas",
    },
    "profile.form": {"es": "forma reciente", "en": "recent form", "pt": "forma recente"},
    "profile.win_legend": {"es": "victoria", "en": "win", "pt": "vit\u00f3ria"},
    "profile.loss_legend": {"es": "derrota", "en": "loss", "pt": "derrota"},
    "profile.open_legend": {"es": "abierta", "en": "open", "pt": "aberta"},
    "profile.last": {"es": "\u00faltimas %d", "en": "last %d", "pt": "\u00faltimas %d"},
    "profile.best": {"es": "mejor brawler", "en": "best brawler", "pt": "melhor brawler"},
    "profile.waiting": {
        "es": "esperando 2 sesiones",
        "en": "waiting for 2 sessions",
        "pt": "esperando 2 sess\u00f5es",
    },
    "profile.edge": {"es": "la ventaja", "en": "the edge", "pt": "a vantagem"},
    "profile.edge_copy": {
        "es": "Un brawler por encima de la tasa de victorias de su modo "
        "rompe los autopicks ajustados y afina el riesgo. Las sesiones "
        "abiertas usan goles.",
        "en": "A brawler above its mode's win rate breaks close auto-pick "
        "calls and tunes risk. Open sessions use goals instead.",
        "pt": "Um brawler acima da taxa de vit\u00f3rias do seu modo quebra "
        "os autopicks apertados e ajusta o risco. As sess\u00f5es abertas "
        "usam gols.",
    },
    "profile.sample": {"es": "Muestra m\u00edn.", "en": "min. sample", "pt": "Amostra m\u00edn."},
    "profile.sample_value": {"es": "2 sesiones", "en": "2 sessions", "pt": "2 sess\u00f5es"},
    "profile.ranking": {"es": "tope de ventaja", "en": "edge cap", "pt": "teto da vantagem"},
    "profile.ranking_value": {"es": "+6%", "en": "+6%", "pt": "+6%"},
    "profile.risk": {"es": "tope de riesgo", "en": "risk cap", "pt": "teto de risco"},
    "profile.risk_value": {"es": "\u00b18%", "en": "\u00b18%", "pt": "\u00b18%"},
    "profile.pinned": {"es": "desempate", "en": "tie-break", "pt": "desempate"},
    "profile.pinned_value": {"es": "el pin gana", "en": "pin wins", "pt": "o pin vence"},
    "profile.learned": {
        "es": "lo que aprendi\u00f3 cada brawler",
        "en": "what each brawler has learned",
        "pt": "o que cada brawler aprendeu",
    },
    "profile.coach_note": {
        "es": "Tasa de victorias cuando termina una partida; goles hasta "
        "entonces. La ventaja rompe los empates y afina el riesgo.",
        "en": "Win rate once a match finishes; goals until then. The edge "
        "breaks close calls and nudges risk.",
        "pt": "Taxa de vit\u00f3rias quando uma partida termina; gols at\u00e9 "
        "ent\u00e3o. A vantagem quebra os empates e ajusta o risco.",
    },
    "profile.foot": {
        "es": "%d brawler%s con datos  \u00b7  top 6 por %s",
        "en": "%d brawler%s with data  \u00b7  top 6 by %s",
        "pt": "%d brawler%s com dados  \u00b7  top 6 por %s",
    },
    "profile.win_label": {
        "es": "tasa de victorias",
        "en": "win rate",
        "pt": "taxa de vit\u00f3rias",
    },
    "profile.goals_label": {
        "es": "goles por sesi\u00f3n",
        "en": "goals per session",
        "pt": "gols por sess\u00e3o",
    },
    "profile.no_sessions": {
        "es": "todav\u00eda no hay sesiones",
        "en": "no sessions yet",
        "pt": "ainda n\u00e3o h\u00e1 sess\u00f5es",
    },
    "profile.trend": {
        "es": "tendencia {old}% \u2192 {new}%",
        "en": "trend {old}% \u2192 {new}%",
        "pt": "tend\u00eancia {old}% \u2192 {new}%",
    },
    "profile.trend_need": {
        "es": "tendencia: faltan {n}",
        "en": "trend: {n} more",
        "pt": "tend\u00eancia: faltam {n}",
    },
    "profile.last_session": {
        "es": "\u00faltima sesi\u00f3n: {matches} partidas \u00b7 {rate} \u00b7 {goals} goles \u00b7 {brawlers}",
        "en": "last session: {matches} matches \u00b7 {rate} \u00b7 {goals} goals \u00b7 {brawlers}",
        "pt": "\u00faltima sess\u00e3o: {matches} partidas \u00b7 {rate} \u00b7 {goals} gols \u00b7 {brawlers}",
    },
    "profile.focus": {
        "es": "foco: {brawler} {wins}-{losses} ({rate}) · practica {style}",
        "en": "focus: {brawler} {wins}-{losses} ({rate}) · practice {style}",
        "pt": "foco: {brawler} {wins}-{losses} ({rate}) · pratique {style}",
    },
    "profile.focus_plain": {
        "es": "foco: {brawler} {wins}-{losses} ({rate}) · sin muestra de playstyle",
        "en": "focus: {brawler} {wins}-{losses} ({rate}) · no playstyle sample yet",
        "pt": "foco: {brawler} {wins}-{losses} ({rate}) · sem amostra de playstyle",
    },
    "profile.mode_pick": {
        "es": "mejor en {mode}: {brawler} {wins}-{losses} ({rate})",
        "en": "best in {mode}: {brawler} {wins}-{losses} ({rate})",
        "pt": "melhor em {mode}: {brawler} {wins}-{losses} ({rate})",
    },
    "profile.form_compare": {
        "es": "forma: últimas {n} {new}% vs anteriores {old}% · {delta}",
        "en": "form: last {n} {new}% vs previous {old}% · {delta}",
        "pt": "forma: últimas {n} {new}% vs anteriores {old}% · {delta}",
    },
    "profile.week": {
        "es": "semana: {matches} partidas · {wins}-{losses} ({rate}) · {goals} goles · anterior {old}% · {delta}",
        "en": "week: {matches} matches · {wins}-{losses} ({rate}) · {goals} goals · prev {old}% · {delta}",
        "pt": "semana: {matches} partidas · {wins}-{losses} ({rate}) · {goals} gols · anterior {old}% · {delta}",
    },
    "profile.week_plain": {
        "es": "semana: {matches} partidas · {wins}-{losses} ({rate}) · {goals} goles · sin muestra previa",
        "en": "week: {matches} matches · {wins}-{losses} ({rate}) · {goals} goals · no previous week sample",
        "pt": "semana: {matches} partidas · {wins}-{losses} ({rate}) · {goals} gols · sem amostra anterior",
    },
    "profile.modes": {
        "es": "modos: {modes}",
        "en": "modes: {modes}",
        "pt": "modos: {modes}",
    },
    "profile.tilt": {
        "es": "pausa: {n} derrotas seguidas \u00b7 descansa un poco",
        "en": "break: {n} losses in a row \u00b7 take a breather",
        "pt": "pausa: {n} derrotas seguidas \u00b7 descanse um pouco",
    },
    "profile.best_time": {
        "es": "mejor horario: {band} ({rate}, {wins}-{losses})",
        "en": "best time: {band} ({rate}, {wins}-{losses})",
        "pt": "melhor hor\u00e1rio: {band} ({rate}, {wins}-{losses})",
    },
    "profile.streak_top": {
        "es": "racha: {brawler} {n} victorias seguidas \u00b7 {decided} partidas",
        "en": "streak: {brawler} {n} wins in a row \u00b7 {decided} decided",
        "pt": "sequ\u00eancia: {brawler} {n} vit\u00f3rias seguidas \u00b7 {decided} partidas",
    },
    "profile.export_html": {"es": "html", "en": "html", "pt": "html"},
    "profile.form_note": {
        "es": "%d sesi\u00f3n%s%s  \u00b7  las m\u00e1s nuevas primero",
        "en": "%d session%s%s  \u00b7  newest first",
        "pt": "%d sess\u00e3o%s%s  \u00b7  as mais novas primeiro",
    },
    "profile.sandbox_note": {
        "es": "Historial local  \u00b7  W/L de partidas terminadas  \u00b7  el coach "
        "lee lo que ya pas\u00f3, no inventa n\u00fameros",
        "en": "Local history  \u00b7  W/L from finished matches  \u00b7  the coach "
        "reads what happened, it does not invent numbers",
        "pt": "Hist\u00f3rico local  \u00b7  W/L de partidas terminadas  \u00b7  o coach "
        "l\u00ea o que aconteceu, n\u00e3o inventa n\u00fameros",
    },
    # ---- the settings page
    "settings.session": {"es": "sesi\u00f3n", "en": "session", "pt": "sess\u00e3o"},
    "settings.play_file": {"es": "archivo de juego", "en": "play file", "pt": "arquivo de jogo"},
    "settings.shortcuts": {"es": "atajos", "en": "shortcuts", "pt": "atalhos"},
    "settings.engine": {"es": "motor", "en": "engine", "pt": "motor"},
    "settings.data": {"es": "datos", "en": "data", "pt": "dados"},
    "settings.about": {"es": "acerca de", "en": "about", "pt": "sobre"},
    "settings.simple_title": {
        "es": "más ajustes",
        "en": "more settings",
        "pt": "mais ajustes",
    },
    "settings.simple_note": {
        "es": "motor, aviso de racha, descansos y carpetas de datos están en avanzado",
        "en": "engine, tilt guard, breaks and data folders are in advanced",
        "pt": "motor, aviso de sequência, descansos e pastas de dados estão em avançado",
    },
    "settings.simple_open": {
        "es": "cambiar a avanzado",
        "en": "switch to advanced",
        "pt": "mudar para avançado",
    },
    "settings.record": {
        "es": "grabar cada sesi\u00f3n",
        "en": "record every session",
        "pt": "gravar cada sess\u00e3o",
    },
    "settings.record_hint": {
        "es": "JSONL en la carpeta de datos",
        "en": "JSONL in the data folder",
        "pt": "JSONL na pasta de dados",
    },
    "settings.dark": {
        "es": "tema",
        "en": "theme",
        "pt": "tema",
    },
    "settings.dark_hint": {
        "es": "oscuro, claro o rgb · reinicia para aplicarlo",
        "en": "dark, light or rgb · restart to apply",
        "pt": "escuro, claro ou rgb · reinicie para aplicar",
    },
    "settings.theme_dark": {
        "es": "oscuro",
        "en": "dark",
        "pt": "escuro",
    },
    "settings.theme_light": {
        "es": "claro",
        "en": "light",
        "pt": "claro",
    },
    "settings.theme_rgb": {
        "es": "rgb",
        "en": "rgb",
        "pt": "rgb",
    },
    "settings.rgb": {
        "es": "tema rgb",
        "en": "rgb theme",
        "pt": "tema rgb",
    },
    "settings.rgb_hint": {
        "es": "Acento animado en todo el espectro; reinicia para aplicarlo",
        "en": "Accent walks the whole hue wheel; restart to apply",
        "pt": "Acento animado em todo o espectro; reinicie para aplicar",
    },
    "settings.auto_next": {
        "es": "siguiente partida autom\u00e1tica",
        "en": "auto next match",
        "pt": "pr\u00f3xima partida autom\u00e1tica",
    },
    "settings.auto_next_hint": {
        "es": "La siguiente partida empieza tras el resultado",
        "en": "The next match starts after the result",
        "pt": "A pr\u00f3xima partida come\u00e7a ap\u00f3s o resultado",
    },
    "settings.next.off": {"es": "apagado", "en": "off", "pt": "desligado"},
    "settings.next.next": {"es": "siguiente", "en": "next match", "pt": "pr\u00f3xima"},
    "settings.next.rematch": {"es": "revancha", "en": "rematch", "pt": "revanche"},
    "settings.next_hint.off": {
        "es": "Una sola partida; no se encola otra al terminar",
        "en": "One match; nothing queues after the result",
        "pt": "Uma partida; nada entra na fila ap\u00f3s o resultado",
    },
    "settings.next_hint.next": {
        "es": "Vuelve al lobby y pulsa jugar para la siguiente partida",
        "en": "Returns to the lobby and plays again for the next match",
        "pt": "Volta ao lobby e joga de novo para a pr\u00f3xima partida",
    },
    "settings.next_hint.rematch": {
        "es": "Pulsa revancha en el resultado y juega la partida siguiente",
        "en": "Presses PLAY AGAIN on the result and plays the next match",
        "pt": "Pressiona JOGAR DE NOVO no resultado e joga a pr\u00f3xima partida",
    },
    "settings.tilt": {
        "es": "aviso de racha",
        "en": "tilt guard",
        "pt": "aviso de sequ\u00eancia",
    },
    "settings.tilt_hint": {
        "es": "Sugiere una pausa tras perder en una misma sesi\u00f3n",
        "en": "Suggests a break after losses in one sitting",
        "pt": "Sugere uma pausa ap\u00f3s derrotas na mesma sess\u00e3o",
    },
    "settings.tilt.off": {"es": "aviso apagado", "en": "guard off", "pt": "aviso desligado"},
    "settings.tilt.set": {
        "es": "pausa a las {n}",
        "en": "break at {n}",
        "pt": "pausa em {n}",
    },
    "settings.break": {
        "es": "descansos",
        "en": "session breaks",
        "pt": "descansos",
    },
    "settings.break_hint": {
        "es": "Descansa 10 min tras ese tiempo de juego y sigue solo",
        "en": "Rest 10 min after that much play, then start again",
        "pt": "Descanse 10 min depois desse tempo de jogo e siga sozinho",
    },
    "settings.break.off": {
        "es": "descanso apagado",
        "en": "breaks off",
        "pt": "descanso desligado",
    },
    "settings.break.set": {
        "es": "descanso cada {n} min",
        "en": "break every {n} min",
        "pt": "descanso a cada {n} min",
    },
    "settings.trophy": {
        "es": "límite de trofeos",
        "en": "trophy stop",
        "pt": "limite de troféus",
    },
    "settings.trophy_hint": {
        "es": "Para la sesión tras perder estos trofeos",
        "en": "Stop the sitting after losing this many trophies",
        "pt": "Para a sessão após perder estes troféus",
    },
    "settings.trophy.off": {
        "es": "límite apagado",
        "en": "trophy stop off",
        "pt": "limite desligado",
    },
    "settings.trophy.set": {
        "es": "parar en -{n}",
        "en": "stop at -{n}",
        "pt": "parar em -{n}",
    },
    "settings.trophy_goal": {
        "es": "meta de copas",
        "en": "trophy goal",
        "pt": "meta de trof\u00e9us",
    },
    "settings.trophy_goal_hint": {
        "es": "Copas netas para ganar hoy; Home muestra el avance",
        "en": "Net trophies to gain today; Home shows the progress",
        "pt": "Troféus l\u00edquidos para ganhar hoje; o Home mostra o progresso",
    },
    "settings.trophy_goal.off": {
        "es": "meta apagada",
        "en": "trophy goal off",
        "pt": "meta desligada",
    },
    "settings.trophy_goal.set": {
        "es": "meta +{n}",
        "en": "goal +{n}",
        "pt": "meta +{n}",
    },
    "settings.farm_hours": {
        "es": "horas de farmeo",
        "en": "farm hours",
        "pt": "horas de farm",
    },
    "settings.farm_hours_hint": {
        "es": "El daemon de noche solo juega dentro de esta hora local",
        "en": "The night daemon only plays inside this local-time window",
        "pt": "O daemon da noite s\u00f3 joga dentro desta janela local",
    },
    "settings.farm_hours.off": {
        "es": "siempre activo",
        "en": "always on",
        "pt": "sempre ligado",
    },
    "settings.farm_hours.set": {
        "es": "{start}-{end}",
        "en": "{start}-{end}",
        "pt": "{start}-{end}",
    },
    "settings.performance": {
        "es": "perfil de captura",
        "en": "capture profile",
        "pt": "perfil de captura",
    },
    "settings.performance_hint": {
        "es": "Tama\u00f1o, fps y bitrate del stream de la ventana",
        "en": "Stream size, fps and bit-rate for the window route",
        "pt": "Tamanho, fps e bitrate do stream da janela",
    },
    "settings.performance.balanced": {
        "es": "equilibrado",
        "en": "balanced",
        "pt": "equilibrado",
    },
    "settings.performance.low-end": {
        "es": "bajo consumo",
        "en": "low-end",
        "pt": "baixo consumo",
    },
    "settings.performance.quality": {
        "es": "calidad",
        "en": "quality",
        "pt": "qualidade",
    },
    "settings.performance.high-ips": {
        "es": "m\u00e1s fps",
        "en": "high-ips",
        "pt": "mais fps",
    },
    "settings.goal_stop": {
        "es": "parar al cumplir la meta",
        "en": "stop at daily goal",
        "pt": "parar ao cumprir a meta",
    },
    "settings.goal_stop_hint": {
        "es": "La sesión termina sola cuando hoy llega a la meta diaria",
        "en": "The session ends on its own once today reaches the daily goal",
        "pt": "A sessão termina sozinha quando hoje atinge a meta diária",
    },
    "settings.start_with_windows": {
        "es": "iniciar con Windows",
        "en": "start with Windows",
        "pt": "iniciar com o Windows",
    },
    "settings.start_with_windows_hint": {
        "es": "VANTA abre minimizado al encender el PC, sin pedir administrador",
        "en": "VANTA opens minimized at sign-in, with no admin prompt",
        "pt": "VANTA abre minimizado ao entrar no PC, sem pedir administrador",
    },
    "log.startup_on": {
        "es": "inicio con Windows activado",
        "en": "start with Windows on",
        "pt": "iniciar com o Windows ligado",
    },
    "log.startup_off": {
        "es": "inicio con Windows desactivado",
        "en": "start with Windows off",
        "pt": "iniciar com o Windows desligado",
    },
    "log.startup_failed": {
        "es": "no se pudo cambiar el inicio con Windows",
        "en": "could not change start with Windows",
        "pt": "n\u00e3o foi poss\u00edvel mudar o in\u00edcio com o Windows",
    },
    "settings.brawler": {"es": "brawler", "en": "brawler", "pt": "brawler"},
    "settings.auto_pick": {
        "es": "elecci\u00f3n autom\u00e1tica",
        "en": "auto pick",
        "pt": "escolha autom\u00e1tica",
    },
    "settings.change": {"es": "cambiar", "en": "change", "pt": "mudar"},
    "settings.mode": {"es": "modo por defecto", "en": "default mode", "pt": "modo padr\u00e3o"},
    "settings.playstyle": {
        "es": "playstyle activo",
        "en": "active playstyle",
        "pt": "playstyle ativo",
    },
    "settings.sandbox": {
        "es": "Sin importaciones, sin archivos, sin red. Se carga una vez al "
        "empezar la sesi\u00f3n.",
        "en": "No imports, no files, no network. Loaded once at session start.",
        "pt": "Sem importa\u00e7\u00f5es, sem arquivos, sem rede. Carregado uma vez "
        "ao iniciar a sess\u00e3o.",
    },
    "settings.open_folder": {"es": "abrir carpeta", "en": "open folder", "pt": "abrir pasta"},
    "settings.shortcut_start": {"es": "Espacio / P", "en": "Space / P", "pt": "Espa\u00e7o / P"},
    "settings.shortcut_start_action": {
        "es": "empezar-parar / pausar-seguir",
        "en": "start-stop / pause-resume",
        "pt": "iniciar-parar / pausar-retomar",
    },
    "settings.shortcut_palette": {"es": "Ctrl K", "en": "Ctrl K", "pt": "Ctrl K"},
    "settings.shortcut_palette_action": {
        "es": "comandos, p\u00e1ginas y cada modo",
        "en": "commands, pages and every mode",
        "pt": "comandos, p\u00e1ginas e cada modo",
    },
    "settings.shortcut_close": {"es": "Esc", "en": "Esc", "pt": "Esc"},
    "settings.shortcut_close_action": {
        "es": "cerrar la paleta de comandos",
        "en": "close the command palette",
        "pt": "fechar a paleta de comandos",
    },
    "settings.shortcut_pages": {
        "es": "Ctrl 1\u20139 \u00b7 0",
        "en": "Ctrl 1\u20139 \u00b7 0",
        "pt": "Ctrl 1\u20139 \u00b7 0",
    },
    "settings.shortcut_pages_action": {
        "es": "ir directo a una p\u00e1gina",
        "en": "jump straight to a page",
        "pt": "ir direto a uma p\u00e1gina",
    },
    "settings.simulator": {"es": "pr\u00e1ctica", "en": "practice", "pt": "pr\u00e1tica"},
    "settings.capture": {"es": "captura", "en": "screen capture", "pt": "captura"},
    "settings.detector": {"es": "modelo detector", "en": "detector model", "pt": "modelo detector"},
    "settings.device": {"es": "dispositivo", "en": "device", "pt": "dispositivo"},
    "settings.safety": {
        "es": "Automatizar Brawl Stars rompe los t\u00e9rminos de Supercell y "
        "puede hacer que baneen la cuenta. Usa una cuenta que puedas "
        "perder.",
        "en": "Automating Brawl Stars breaks Supercell's terms and can get "
        "the account banned. Use an account you can lose.",
        "pt": "Automatizar o Brawl Stars quebra os termos da Supercell e "
        "pode causar o ban da conta. Use uma conta que voc\u00ea possa "
        "perder.",
    },
    "settings.not_saved": {
        "es": "no guardado: %s",
        "en": "not saved: %s",
        "pt": "n\u00e3o salvo: %s",
    },
    "settings.load_recovered": {
        "es": "recuperado: %s",
        "en": "recovered: %s",
        "pt": "recuperado: %s",
    },
    "settings.load_problem": {
        "es": "aviso al cargar: %s",
        "en": "load warning: %s",
        "pt": "aviso ao carregar: %s",
    },
    "pick.match": {"es": "%d%% encaje", "en": "%d%% match", "pt": "%d%% encaixe"},
    "engine.active": {"es": "activo", "en": "active", "pt": "ativo"},
    "engine.asking": {
        "es": "Preguntando al gestor de MuMu\u2026",
        "en": "Asking the MuMu manager\u2026",
        "pt": "Perguntando ao gerenciador do MuMu\u2026",
    },
    "engine.failed": {
        "es": "La consulta al gestor falló; el motor no contestó.",
        "en": "The manager query failed; the engine did not answer.",
        "pt": "A consulta ao gerenciador falhou; o motor não respondeu.",
    },
    "engine.window": {"es": "ventana lista", "en": "window ready", "pt": "janela pronta"},
    "engine.window_adb": {
        "es": "ventana + adb listos",
        "en": "window + adb ready",
        "pt": "janela + adb prontos",
    },
    "engine.no_capture": {
        "es": "sin captura: instala mss o conecta adb",
        "en": "no capture backend: install mss or connect adb",
        "pt": "sem captura: instale mss ou conecte adb",
    },
    "engine.adb_capture": {
        "es": "captura por adb lista",
        "en": "adb screencap ready",
        "pt": "captura via adb pronta",
    },
    "resolution.guide": {
        "es": "guía de resolución: en MuMu usa 1280x720 (DPI 240) o 1920x1080; VANTA se adapta a la resolución real que lea de wm size",
        "en": "resolution guide: in MuMu use 1280x720 (DPI 240) or 1920x1080; VANTA adapts to the real size read from wm size",
        "pt": "guia de resolução: no MuMu use 1280x720 (DPI 240) ou 1920x1080; o VANTA se adapta ao tamanho real lido de wm size",
    },
    "engine.health": {
        "es": "Barras de salud en vivo",
        "en": "live health bars",
        "pt": "Barras de vida ao vivo",
    },
    "engine.models": {
        "es": "Barras de salud en vivo  \u00b7  %d modelo(s) en disco",
        "en": "Live health bars  \u00b7  %d model(s) on disk",
        "pt": "Barras de vida ao vivo  \u00b7  %d modelo(s) em disco",
    },
    "engine.sim": {"es": "simulador integrado", "en": "built-in sim", "pt": "simulador integrado"},
    "device.offline": {
        "es": "emulador offline (%s)",
        "en": "emulator offline (%s)",
        "pt": "emulador offline (%s)",
    },
    "device.live": {
        "es": "En vivo  \u00b7  %s  \u00b7  Brawl Stars en marcha",
        "en": "Live  \u00b7  %s  \u00b7  Brawl Stars running",
        "pt": "Ao vivo  \u00b7  %s  \u00b7  Brawl Stars em execu\u00e7\u00e3o",
    },
    "device.closed": {
        "es": "Dispositivo listo  \u00b7  %s  \u00b7  Brawl Stars cerrado",
        "en": "Device up  \u00b7  %s  \u00b7  Brawl Stars closed",
        "pt": "Dispositivo pronto  \u00b7  %s  \u00b7  Brawl Stars fechado",
    },
    "device.waiting": {
        "es": "%s en marcha  \u00b7  esperando el dispositivo (activa ADB)",
        "en": "%s running  \u00b7  waiting for device (enable ADB)",
        "pt": "%s em execu\u00e7\u00e3o  \u00b7  aguardando dispositivo (ative o ADB)",
    },
    "device.none": {"es": "ninguno", "en": "none", "pt": "nenhum"},
    "resolution.read": {
        "es": "dispositivo %dx%d  \u00b7  usa 1280x720 (DPI 240) o 1920x1080 en MuMu",
        "en": "device reads %dx%d  \u00b7  use 1280x720 (DPI 240) or 1920x1080 in MuMu",
        "pt": "dispositivo %dx%d  \u00b7  use 1280x720 (DPI 240) ou 1920x1080 no MuMu",
    },
    "device.checking": {
        "es": "comprobando dispositivo\u2026",
        "en": "checking device\u2026",
        "pt": "verificando dispositivo\u2026",
    },
    "device.failed": {
        "es": "Comprobaci\u00f3n en vivo fallida: %s",
        "en": "live check failed: %s",
        "pt": "Verifica\u00e7\u00e3o ao vivo falhou: %s",
    },
    "settings.saved": {
        "es": "Ajustes y datos de aprendizaje guardados",
        "en": "Settings and learning data saved",
        "pt": "Ajustes e dados de aprendizado salvos",
    },
    "settings.open_logs": {"es": "abrir registros", "en": "open logs", "pt": "abrir registros"},
    "settings.open_data": {"es": "abrir datos", "en": "open data", "pt": "abrir dados"},
    "settings.backup_export": {
        "es": "exportar copia",
        "en": "export backup",
        "pt": "exportar cópia",
    },
    "settings.backup_import": {
        "es": "importar copia",
        "en": "import backup",
        "pt": "importar cópia",
    },
    "settings.backup_files": {
        "es": "copia de VANTA",
        "en": "backup file",
        "pt": "cópia do VANTA",
    },
    "settings.about_note": {
        "es": "Licencia MIT  \u00b7  solo pantalla  \u00b7  ning\u00fan archivo del "
        "juego modificado",
        "en": "MIT licensed  \u00b7  screen only  \u00b7  no game files modified",
        "pt": "Licen\u00e7a MIT  \u00b7  s\u00f3 tela  \u00b7  nenhum arquivo do jogo modificado",
    },
    # ---- modes: the objective is data, so its copy lives here. A mode is
    # a key ("mode.brawl_ball.win"), never an English literal in the tuple.
    "mode.gem_grab.win": {
        "es": "Sostén 10 gemas durante la cuenta atrás; morir las suelta",
        "en": "Hold 10 gems through the countdown; dying drops them",
        "pt": "Segure 10 gemas durante a contagem; morrer as solta",
    },
    "mode.gem_grab_5v5.win": {
        "es": "Dos minas, sostén 20 gemas",
        "en": "Two mines, hold 20 gems",
        "pt": "Duas minas, segure 20 gemas",
    },
    "mode.brawl_ball.win": {
        "es": "Marca dos goles; la prórroga derriba las paredes",
        "en": "Score two goals; overtime breaks walls",
        "pt": "Marque dois gols; a prorrogação derruba as paredes",
    },
    "mode.heist.win": {
        "es": "Destruye la caja del rival o supera su daño antes del tiempo",
        "en": "Destroy the enemy safe, or out-damage it before time",
        "pt": "Destrua o cofre inimigo ou supere o dano antes do tempo",
    },
    "mode.basket_brawl.win": {
        "es": "Mete el balón en la canasta: 2 puntos cerca, 3 desde detrás de la línea",
        "en": "Shoot the ball into the basket: 2 close, 3 from behind the line",
        "pt": "Coloque a bola na cesta: 2 perto, 3 de trás da linha",
    },
    "mode.volley_brawl.win": {
        "es": "Pasa el balón por encima de la red; no se cruza al otro campo",
        "en": "Put the ball over the net; no walking into the other half",
        "pt": "Passe a bola por cima da rede; não se atravessa para o outro lado",
    },
    "mode.hold_the_trophy.win": {
        "es": "Lleva el trofeo más tiempo que el rival",
        "en": "Carry the trophy longer than the enemy",
        "pt": "Carregue o troféu por mais tempo que o inimigo",
    },
    "mode.spirit_wars.win": {
        "es": "Destruye la base enemiga",
        "en": "Destroy the enemy base",
        "pt": "Destrua a base inimiga",
    },
    "mode.robo_rumble.win": {
        "es": "Sobrevive a las oleadas y defiende la caja",
        "en": "Survive the waves and defend the safe",
        "pt": "Sobreviva às ondas e defenda o cofre",
    },
    "mode.boss_fight.win": {
        "es": "Mata al jefe antes de que acabe el tiempo",
        "en": "Kill the boss before the timer",
        "pt": "Mate o chefe antes do tempo",
    },
    "mode.big_game.win": {
        "es": "Cinco jugadores cazan a un jefe",
        "en": "Five players hunt one boss",
        "pt": "Cinco jogadores caçam um chefe",
    },
    "mode.takedown.win": {
        "es": "Hazle al jefe más daño que nadie",
        "en": "Deal the most damage to the boss",
        "pt": "Cause o maior dano ao chefe",
    },
    "log.sandbox": {
        "es": "sesi\u00f3n local \u00b7 sin dispositivo conectado",
        "en": "local session \u00b7 no device attached",
        "pt": "sess\u00e3o local \u00b7 sem dispositivo conectado",
    },
    "log.starting": {
        "es": "arrancando la sesi\u00f3n \u00b7 {mode}",
        "en": "starting the session \u00b7 {mode}",
        "pt": "iniciando a sess\u00e3o \u00b7 {mode}",
    },
    "log.pick": {
        "es": "{kind} \u00b7 {brawler} \u00b7 {match}% de encaje",
        "en": "{kind} \u00b7 {brawler} \u00b7 {match}% match",
        "pt": "{kind} \u00b7 {brawler} \u00b7 {match}% de encaixe",
    },
    "log.pinned": {"es": "elegido con pin", "en": "pinned pick", "pt": "escolhido com pin"},
    "log.manual": {"es": "elegido a mano", "en": "manual pick", "pt": "escolhido \u00e0 m\u00e3o"},
    "log.auto": {"es": "elecci\u00f3n autom\u00e1tica", "en": "auto pick", "pt": "escolha auto"},
    "log.pin_clear": {
        "es": "pin liberado \u00b7 el auto vuelve a elegir",
        "en": "pin cleared \u00b7 auto picks again",
        "pt": "pin liberado \u00b7 a auto volta a escolher",
    },
    "log.pinned_match": {
        "es": "pin fijado \u00b7 {match}% de encaje",
        "en": "pinned \u00b7 {match}% match",
        "pt": "pin fixado \u00b7 {match}% de encaixe",
    },
    "log.mode": {
        "es": "modo {mode} \u00b7 {brawler} \u00b7 {file}",
        "en": "mode {mode} \u00b7 {brawler} \u00b7 {file}",
        "pt": "modo {mode} \u00b7 {brawler} \u00b7 {file}",
    },
    "log.playstyle": {
        "es": "playstyle fijado a {file}",
        "en": "playstyle set to {file}",
        "pt": "playstyle fixado em {file}",
    },
    "log.playstyles": {
        "es": "playstyles recargados",
        "en": "playstyles reloaded",
        "pt": "playstyles recarregados",
    },
    "log.option_set": {
        "es": "opci\u00f3n {name} = {value}",
        "en": "option {name} = {value}",
        "pt": "op\u00e7\u00e3o {name} = {value}",
    },
    "log.option_reset": {
        "es": "opciones restablecidas",
        "en": "options reset",
        "pt": "op\u00e7\u00f5es redefinidas",
    },
    "log.option_failed": {
        "es": "no se pudo guardar la opci\u00f3n {name}",
        "en": "could not save the option {name}",
        "pt": "n\u00e3o foi poss\u00edvel salvar a op\u00e7\u00e3o {name}",
    },
    "log.brawler_style": {
        "es": "estilo de {brawler}: {file}",
        "en": "style for {brawler}: {file}",
        "pt": "estilo de {brawler}: {file}",
    },
    "log.brawler_style_global": {
        "es": "estilo de {brawler}: usar global",
        "en": "style for {brawler}: use global",
        "pt": "estilo de {brawler}: usar global",
    },
    "log.style_override": {
        "es": "estilo de {brawler}: {file}",
        "en": "style for {brawler}: {file}",
        "pt": "estilo de {brawler}: {file}",
    },
    "log.recording_on": {
        "es": "grabaci\u00f3n activada",
        "en": "recording on",
        "pt": "grava\u00e7\u00e3o ativada",
    },
    "log.recording_off": {
        "es": "grabaci\u00f3n desactivada",
        "en": "recording off",
        "pt": "grava\u00e7\u00e3o desativada",
    },
    "log.next_on": {
        "es": "auto siguiente activado",
        "en": "auto next on",
        "pt": "auto seguinte ativado",
    },
    "log.next_off": {
        "es": "auto siguiente desactivado",
        "en": "auto next off",
        "pt": "auto seguinte desativado",
    },
    "log.next_mode": {
        "es": "auto siguiente: {mode}",
        "en": "auto next: {mode}",
        "pt": "auto seguinte: {mode}",
    },
    "log.rematch_in": {
        "es": "revancha en {seconds} s \u00b7 auto siguiente",
        "en": "rematch in {seconds} s \u00b7 auto next",
        "pt": "revanche em {seconds} s \u00b7 auto seguinte",
    },
    "log.autopick_on": {
        "es": "elecci\u00f3n autom\u00e1tica activada",
        "en": "auto pick on",
        "pt": "escolha autom\u00e1tica ativada",
    },
    "log.autopick_off": {
        "es": "elecci\u00f3n autom\u00e1tica desactivada \u00b7 elige Bull",
        "en": "auto pick off \u00b7 Bull plays",
        "pt": "escolha autom\u00e1tica desativada \u00b7 Bull escolhe",
    },
    "log.theme_dark": {
        "es": "tema oscuro \u00b7 reinicia para aplicarlo",
        "en": "dark theme \u00b7 restart to apply",
        "pt": "tema escuro \u00b7 reinicie para aplicar",
    },
    "log.theme_light": {
        "es": "tema claro \u00b7 reinicia para aplicarlo",
        "en": "light theme \u00b7 restart to apply",
        "pt": "tema claro \u00b7 reinicie para aplicar",
    },
    "log.theme_rgb": {
        "es": "tema rgb · reinicia para aplicarlo",
        "en": "rgb theme · restart to apply",
        "pt": "tema rgb · reinicie para aplicar",
    },
    "log.language": {
        "es": "idioma {code} \u00b7 reinicia para aplicarlo",
        "en": "language {code} \u00b7 restart to apply",
        "pt": "idioma {code} \u00b7 reinicie para aplicar",
    },
    "log.restart_blocked": {
        "es": "no se reinicia: el motor sigue bloqueado; cierra la app para soltarlo",
        "en": "not restarting: the engine is still stuck; close the app to release it",
        "pt": "não reiniciando: o motor continua travado; feche o app para liberá-lo",
    },
    "log.update_failed": {
        "es": "no se pudo aplicar la actualización: {error}",
        "en": "could not apply the update: {error}",
        "pt": "n\u00e3o foi poss\u00edvel aplicar a atualiza\u00e7\u00e3o: {error}",
    },
    "log.update_applied": {
        "es": "actualización {version} aplicada",
        "en": "update {version} applied",
        "pt": "atualiza\u00e7\u00e3o {version} aplicada",
    },
    "log.restart_failed": {
        "es": "no se pudo reiniciar: {error}",
        "en": "could not restart: {error}",
        "pt": "n\u00e3o foi poss\u00edvel reiniciar: {error}",
    },
    "log.save_failed": {
        "es": "no se guard\u00f3: {error}",
        "en": "not saved: {error}",
        "pt": "n\u00e3o foi salvo: {error}",
    },
    "log.session_gone": {
        "es": "ese archivo de sesi\u00f3n ya no est\u00e1",
        "en": "that session file is gone",
        "pt": "esse arquivo de sess\u00e3o n\u00e3o est\u00e1 mais",
    },
    "log.ui_error": {
        "es": "error de la interfaz: {error}",
        "en": "ui error: {error}",
        "pt": "erro da interface: {error}",
    },
    "log.goal": {
        "es": "gol \u00b7 {count}",
        "en": "goal \u00b7 {count}",
        "pt": "gol \u00b7 {count}",
    },
    "log.ended": {
        "es": "sesi\u00f3n terminada",
        "en": "session ended",
        "pt": "sess\u00e3o encerrada",
    },
    "log.coach_risk": {
        "es": "riesgo del coach \u00d7{risk} para {brawler}",
        "en": "coach risk \u00d7{risk} for {brawler}",
        "pt": "risco do coach \u00d7{risk} para {brawler}",
    },
    "log.tempo": {
        "es": "ritmo del rival de partidas previas \u00b7 {seconds} s",
        "en": "enemy tempo from earlier matches \u00b7 {seconds} s",
        "pt": "tempo inimigo de partidas anteriores \u00b7 {seconds} s",
    },
    "log.map": {"es": "mapa: {map}", "en": "map: {map}", "pt": "mapa: {map}"},
    "log.map_after": {
        "es": "para cambiar de mapa, det\u00e9n la sesi\u00f3n",
        "en": "stop the session to change the map",
        "pt": "pare a sess\u00e3o para mudar o mapa",
    },
    "log.start_failed": {
        "es": "no se pudo arrancar: {error}",
        "en": "could not start: {error}",
        "pt": "n\u00e3o foi poss\u00edvel iniciar: {error}",
    },
    "log.stop_stuck": {
        "es": "el motor no se detuvo; cierra la app para soltarlo",
        "en": "engine did not stop; close the app to release it",
        "pt": "o motor n\u00e3o parou; feche o app para liber\u00e1-lo",
    },
    "log.paused": {
        "es": "sesi\u00f3n en pausa \u00b7 el reloj se queda quieto",
        "en": "session paused \u00b7 clock holds",
        "pt": "sess\u00e3o em pausa \u00b7 o rel\u00f3gio para",
    },
    "log.resumed": {"es": "sesión reanudada", "en": "session resumed", "pt": "sessão retomada"},
    "log.retry": {
        "es": "reintento del motor {count}/{total} en {seconds} s",
        "en": "engine retry {count}/{total} in {seconds} s",
        "pt": "nova tentativa do motor {count}/{total} em {seconds} s",
    },
    "log.live_retry": {
        "es": "el motor en vivo salió con código {code}; reintento {attempt} en {seconds} s",
        "en": "live engine exited with code {code}; retry {attempt} in {seconds} s",
        "pt": "o motor ao vivo saiu com código {code}; nova tentativa {attempt} em {seconds} s",
    },
    "log.next_cancelled": {
        "es": "auto siguiente cancelado",
        "en": "auto next cancelled",
        "pt": "auto seguinte cancelado",
    },
    "log.next_in": {
        "es": "siguiente partida en {seconds} s \u00b7 auto siguiente",
        "en": "next match in {seconds} s \u00b7 auto next",
        "pt": "pr\u00f3xima partida em {seconds} s \u00b7 auto seguinte",
    },
    "log.run_playstyle": {
        "es": "el playstyle: {error}",
        "en": "playstyle: {error}",
        "pt": "o playstyle: {error}",
    },
    "log.run_playstyle_error": {
        "es": "error del playstyle: {error}",
        "en": "playstyle error: {error}",
        "pt": "erro do playstyle: {error}",
    },
    "log.run_recording": {
        "es": "grabando en {path}",
        "en": "recording to {path}",
        "pt": "gravando em {path}",
    },
    "log.run_logfile": {
        "es": "archivo de registro: {error}",
        "en": "log file: {error}",
        "pt": "arquivo de registro: {error}",
    },
    "log.run_started": {
        "es": "partida iniciada · {mode} · {song}",
        "en": "session started · {mode} · {song}",
        "pt": "partida iniciada · {mode} · {song}",
    },
    "log.run_coach_risk": {
        "es": "riesgo del coach ×{ratio} para {brawler}",
        "en": "coach risk ×{ratio} for {brawler}",
        "pt": "risco do coach ×{ratio} para {brawler}",
    },
    "log.run_hud": {"es": "hud: {error}", "en": "hud: {error}", "pt": "hud: {error}"},
    "log.run_engine_stopped": {
        "es": "motor detenido: {error}",
        "en": "engine stopped: {error}",
        "pt": "motor parado: {error}",
    },
    "log.run_over": {
        "es": "partida terminada · {frames} cuadros · {actions} acciones",
        "en": "match over · {frames} frames · {actions} actions",
        "pt": "partida terminada · {frames} quadros · {actions} ações",
    },
    "log.run_stopped": {
        "es": "sesión detenida · {frames} cuadros · {actions} acciones",
        "en": "session stopped · {frames} frames · {actions} actions",
        "pt": "sessão encerrada · {frames} quadros · {actions} ações",
    },
    "log.result_won": {"es": "partida ganada", "en": "match won", "pt": "partida ganha"},
    "log.result_lost": {"es": "partida perdida", "en": "match lost", "pt": "partida perdida"},
    "log.result_open": {"es": "partida abierta", "en": "match open", "pt": "partida aberta"},
    "log.result_session": {
        "es": "sesi\u00f3n abierta",
        "en": "session open",
        "pt": "sess\u00e3o aberta",
    },
    "log.one_goal": {"es": "1 gol", "en": "1 goal", "pt": "1 gol"},
    "log.n_goals": {"es": "{count} gol{es}", "en": "{count} goal{s}", "pt": "{count} gol{s}"},
    "log.summary": {
        "es": "resumen \u00b7 {result} \u00b7 {goals} \u00b7 cuadros {frames} \u00b7 acciones {actions} \u00b7 {avg} cuadros/s de media",
        "en": "summary \u00b7 {result} \u00b7 {goals} \u00b7 {frames} frames \u00b7 {actions} actions \u00b7 {avg} frames/s",
        "pt": "resumo \u00b7 {result} \u00b7 {goals} \u00b7 quadros {frames} \u00b7 a\u00e7\u00f5es {actions} \u00b7 {avg} quadros/s de m\u00e9dia",
    },
    "log.auto_stopped": {
        "es": "el auto siguiente par\u00f3 tras {count} fallos del motor",
        "en": "auto next stopped after {count} engine failures",
        "pt": "a auto seguinte parou ap\u00f3s {count} falhas do motor",
    },
    "log.goal_stop": {
        "es": "meta diaria cumplida · {done} / {goal} · sesión detenida",
        "en": "daily goal reached · {done} / {goal} · session stopped",
        "pt": "meta diária cumprida · {done} / {goal} · sessão parada",
    },
    "log.limit_stop": {
        "es": "l\u00edmite de sesi\u00f3n cumplido \u00b7 {minutes} min \u00b7 sesi\u00f3n detenida",
        "en": "session limit reached \u00b7 {minutes} min \u00b7 session stopped",
        "pt": "limite de sess\u00e3o cumprido \u00b7 {minutes} min \u00b7 sess\u00e3o parada",
    },
    "log.break_start": {
        "es": "descanso \u00b7 {minutes} min \u00b7 despu\u00e9s sigue solo",
        "en": "break time \u00b7 {minutes} min rest \u00b7 starts again after it",
        "pt": "descanso \u00b7 {minutes} min \u00b7 depois segue sozinho",
    },
    "log.break_end": {
        "es": "descanso terminado \u00b7 la sesi\u00f3n sigue",
        "en": "break over \u00b7 session starts again",
        "pt": "descanso acabou \u00b7 a sess\u00e3o continua",
    },
    "log.panic_stop": {
        "es": "tecla de p\u00e1nico \u00b7 sesi\u00f3n detenida",
        "en": "panic key \u00b7 session stopped",
        "pt": "tecla de p\u00e2nico \u00b7 sess\u00e3o parada",
    },
    "log.panic_idle": {
        "es": "tecla de p\u00e1nico \u00b7 nada en marcha",
        "en": "panic key \u00b7 nothing running",
        "pt": "tecla de p\u00e2nico \u00b7 nada em execu\u00e7\u00e3o",
    },
    "log.panic_on": {
        "es": "tecla de p\u00e1nico activa \u00b7 {chord} detiene desde cualquier ventana",
        "en": "panic key on \u00b7 {chord} stops from any window",
        "pt": "tecla de p\u00e2nico ativa \u00b7 {chord} para de qualquer janela",
    },
    "log.panic_off": {
        "es": "tecla de p\u00e1nico apagada \u00b7 {chord} \u00b7 {reason}",
        "en": "panic key off \u00b7 {chord} \u00b7 {reason}",
        "pt": "tecla de p\u00e2nico desligada \u00b7 {chord} \u00b7 {reason}",
    },
    "log.playstyle_imported": {
        "es": "playstyle importado \u00b7 {name}",
        "en": "playstyle imported \u00b7 {name}",
        "pt": "playstyle importado \u00b7 {name}",
    },
    "log.playstyle_import_failed": {
        "es": "no se pudo importar el playstyle \u00b7 {error}",
        "en": "could not import the playstyle \u00b7 {error}",
        "pt": "n\u00e3o foi poss\u00edvel importar o playstyle \u00b7 {error}",
    },
    "log.learned": {
        "es": "coach \u00b7 aprendi\u00f3 de {goals} \u00b7 {brawler}",
        "en": "coach \u00b7 learned from {goals} \u00b7 {brawler}",
        "pt": "coach \u00b7 aprendeu com {goals} \u00b7 {brawler}",
    },
    "log.watchdog": {
        "es": "vig\u00eda \u00b7 sin un cuadro en {seconds} s; sesi\u00f3n estancada \u00b7 cierra VANTA para soltarla",
        "en": "watchdog \u00b7 no frame for {seconds} s; session stalled \u00b7 close VANTA to release it",
        "pt": "vigia \u00b7 sem um quadro em {seconds} s; sess\u00e3o parada \u00b7 feche VANTA para liber\u00e1-la",
    },
    "pyla.ball_hawk.desc": {
        "es": "Brawl Ball de Pyla 1.1: se queda el bal\u00f3n en los pies, solo chuta al gol dentro de 8 casillas o bajo presi\u00f3n, y prefiere pasar o resetear antes que chutar.",
        "en": "Native Brawl Ball for Pyla 1.1: keeps the ball at its feet, only kicks at the goal within 8 tiles or under pressure, and prefers a pass or a reset before kicking.",
        "pt": "Brawl Ball nativo para Pyla 1.1: mant\u00e9m a bola nos p\u00e9s, s\u00f3 chuta ao gol dentro de 8 casas ou sob press\u00e3o, e prefere passar ou recuar antes de chutar.",
    },
    "pyla.universal.desc": {
        "es": "Un cerebro, todos los modos: lee la capa de modo y juega Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball y lo que el motor describa.",
        "en": "One brain, every mode: reads the mode layer and plays Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball and anything else the engine describes.",
        "pt": "Um c\u00e9rebro, todos os modos: l\u00ea a camada de modo e joga Gem Grab, Heist, Hot Zone, Bounty, Knockout, Showdown, Brawl Ball e o que o motor descrever.",
    },
    "pyla.trio_showdown_v4.desc": {
        "es": "Showdown en tr\u00edo para Pyla 1.1: distancias en casillas, navegaci\u00f3n nativa, escape del gas y reagrupaci\u00f3n con el equipo.",
        "en": "Trio Showdown for Pyla 1.1: tile distances, native pathfinding, gas escape and regrouping with the team.",
        "pt": "Showdown em trio para Pyla 1.1: dist\u00e2ncias em casas, navega\u00e7\u00e3o nativa, fuga do g\u00e1s e reagrupamento com a equipa.",
    },
    "mode.bounty.win": {
        "es": "Más estrellas al final; las rachas valen más, así que morir pesa",
        "en": "Most stars at the end; streaks are worth more, so not dying matters",
        "pt": "Mais estrelas no final; sequências valem mais, então não morrer importa",
    },
    "mode.knockout.win": {
        "es": "Borra al equipo rival, sin reapariciones; una sola muerte pierde la ronda",
        "en": "Wipe the enemy team, no respawns; a single death loses the round",
        "pt": "Elimine o time inimigo, sem renascer; uma única morte perde a rodada",
    },
    "mode.hot_zone.win": {
        "es": "Sostén la zona hasta que el porcentaje se llene",
        "en": "Hold the zone until the percentage fills",
        "pt": "Segure a zona até o percentual encher",
    },
    "mode.wipeout.win": {
        "es": "Llega primero al objetivo de kills, sin reaparecer",
        "en": "Reach the kill target first",
        "pt": "Chegue primeiro à meta de kills",
    },
    "mode.showdown_solo.win": {
        "es": "Sé el último en pie; los cubos y el veneno deciden",
        "en": "Be the last one alive; cubes and poison decide it",
        "pt": "Seja o último de pé; cubos e veneno decidem",
    },
    "mode.showdown_duo.win": {
        "es": "El último equipo en pie",
        "en": "Last team alive",
        "pt": "O último time de pé",
    },
    "mode.showdown_trio.win": {
        "es": "El último equipo en pie",
        "en": "Last team alive",
        "pt": "O último time de pé",
    },
    "mode.duels.win": {
        "es": "El mejor de tres 1v1",
        "en": "Best of three 1v1s",
        "pt": "O melhor de três 1v1s",
    },
    "queue.more": {
        "es": "+%d modos m\u00e1s  \u2192",
        "en": "+%d more modes  \u2192",
        "pt": "+%d modos a mais  \u2192",
    },
    "palette.cat.session": {"es": "sesi\u00f3n", "en": "session", "pt": "sess\u00e3o"},
    "palette.cat.brawler": {"es": "brawler", "en": "brawler", "pt": "brawler"},
    "palette.cat.action": {"es": "acci\u00f3n", "en": "action", "pt": "a\u00e7\u00e3o"},
    "palette.cat.page": {"es": "p\u00e1gina", "en": "page", "pt": "p\u00e1gina"},
    "palette.cat.mode": {"es": "modo", "en": "mode", "pt": "modo"},
    "home.commands": {"es": "comandos", "en": "commands", "pt": "comandos"},
    "home.advanced": {
        "es": "ajustes avanzados \u203a",
        "en": "advanced settings \u203a",
        "pt": "configura\u00e7\u00f5es avan\u00e7adas \u203a",
    },
    "home.space": {
        "es": "empezar / parar \u00b7 P para pausar",
        "en": "start / stop \u00b7 P to pause",
        "pt": "iniciar / parar \u00b7 P para pausar",
    },
    # ---- brawlers hero
    # ---- brawler roles, reach and reasons
    "role.tank": {"es": "tanque", "en": "tank", "pt": "tanque"},
    "role.damage": {"es": "da\u00f1o", "en": "damage", "pt": "dano"},
    "role.sniper": {"es": "francotirador", "en": "sniper", "pt": "franco-atirador"},
    "role.thrower": {"es": "lanzador", "en": "thrower", "pt": "arremessador"},
    "role.assassin": {"es": "asesino", "en": "assassin", "pt": "assassino"},
    "role.support": {"es": "soporte", "en": "support", "pt": "suporte"},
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
    "brawlers.auto": {
        "es": "elecci\u00f3n autom\u00e1tica",
        "en": "auto pick",
        "pt": "escolha autom\u00e1tica",
    },
    "brawlers.pinned": {"es": "fijado", "en": "pinned", "pt": "fixado"},
    "brawlers.manual": {"es": "manual", "en": "manual", "pt": "manual"},
    "brawlers.best_fit": {"es": "mejor encaje", "en": "best fit", "pt": "melhor encaixe"},
    "brawlers.best_available": {
        "es": "mejor disponible",
        "en": "best available",
        "pt": "melhor dispon\u00edvel",
    },
    "brawlers.unpin": {"es": "soltar", "en": "unpin", "pt": "soltar"},
    "brawlers.why": {"es": "por qu\u00e9: {why}", "en": "why: {why}", "pt": "por qu\u00ea: {why}"},
    "brawlers.match": {
        "es": "encaje para {mode}",
        "en": "match for {mode}",
        "pt": "encaixe para {mode}",
    },
    "brawlers.closest": {
        "es": "lo m\u00e1s cerca para {mode}",
        "en": "closest match for {mode}",
        "pt": "mais pr\u00f3ximo para {mode}",
    },
    "brawlers.next": {"es": "siguiente", "en": "next", "pt": "pr\u00f3ximos"},
    "brawlers.reco": {
        "es": "recomendado para {mode}: {playstyle}",
        "en": "recommended for {mode}: {playstyle}",
        "pt": "recomendado para {mode}: {playstyle}",
    },
    "brawlers.style_global": {
        "es": "playstyle: usar global",
        "en": "playstyle: use global",
        "pt": "playstyle: usar global",
    },
    "brawlers.style_set": {
        "es": "playstyle: {file}",
        "en": "playstyle: {file}",
        "pt": "playstyle: {file}",
    },
    "brawlers.plan_off": {
        "es": "plan apagado",
        "en": "plan off",
        "pt": "plano desligado",
    },
    "brawlers.plan_set": {
        "es": "plan {target}",
        "en": "plan {target}",
        "pt": "plano {target}",
    },
    "brawlers.streak_off": {
        "es": "racha apagada",
        "en": "streak off",
        "pt": "sequ\u00eancia desligada",
    },
    "brawlers.streak_set": {
        "es": "racha {target}",
        "en": "streak {target}",
        "pt": "sequ\u00eancia {target}",
    },
    "brawlers.wins_off": {
        "es": "victorias apagadas",
        "en": "wins off",
        "pt": "vit\u00f3rias desligadas",
    },
    "brawlers.wins_set": {
        "es": "victorias {target}",
        "en": "wins {target}",
        "pt": "vit\u00f3rias {target}",
    },
    "brawlers.matches_off": {
        "es": "partidas apagadas",
        "en": "matches off",
        "pt": "partidas desligadas",
    },
    "brawlers.matches_set": {
        "es": "partidas {target}",
        "en": "matches {target}",
        "pt": "partidas {target}",
    },
    "brawlers.goal_hint": {
        "es": "otras metas",
        "en": "other targets",
        "pt": "outras metas",
    },
    "brawlers.plan_note": {
        "es": "plan de farmeo: {plan}",
        "en": "farm plan: {plan}",
        "pt": "plano de farm: {plan}",
    },
    "brawlers.plan_done": {
        "es": "{done} de {total} hechos",
        "en": "{done} of {total} done",
        "pt": "{done} de {total} feitos",
    },
    "brawlers.plan_next": {
        "es": "siguiente: {name}",
        "en": "next: {name}",
        "pt": "pr\u00f3ximo: {name}",
    },
    "brawlers.plan_copy": {
        "es": "copiar plan",
        "en": "copy plan",
        "pt": "copiar plano",
    },
    "brawlers.plan_paste": {
        "es": "pegar plan",
        "en": "paste plan",
        "pt": "colar plano",
    },
    "brawlers.plan_sort": {
        "es": "ordenar plan",
        "en": "sort plan",
        "pt": "ordenar plano",
    },
    "brawlers.push_all": {
        "es": "subir todos",
        "en": "push all",
        "pt": "subir todos",
    },
    "brawlers.clear_plan": {
        "es": "borrar plan",
        "en": "clear plan",
        "pt": "apagar plano",
    },
    "brawlers.ladder": {
        "es": "escalera",
        "en": "ladder",
        "pt": "escada",
    },
    "brawlers.search.label": {"es": "buscar", "en": "search", "pt": "buscar"},
    "brawlers.search.clear": {"es": "limpiar", "en": "clear", "pt": "limpar"},
    "brawlers.search.count": {
        "es": "{n} de {total}",
        "en": "{n} of {total}",
        "pt": "{n} de {total}",
    },
    "brawlers.search.none": {
        "es": "ningún brawler coincide",
        "en": "no brawler matches",
        "pt": "nenhum brawler coincide",
    },
    "brawlers.search.empty": {
        "es": "ningún brawler coincide · prueba otro nombre",
        "en": "no brawler matches · try another name",
        "pt": "nenhum brawler coincide · tente outro nome",
    },
    "brawlers.hint_auto_off": {
        "es": "La elecci\u00f3n auto est\u00e1 apagada  \u00b7  juega Bull  \u00b7  toca un brawler para volver a encenderla",
        "en": "Auto pick is off  \u00b7  Bull plays  \u00b7  tap a brawler to turn it back on",
        "pt": "A escolha auto est\u00e1 desligada  \u00b7  Bull joga  \u00b7  toque um brawler para religar",
    },
    "brawlers.hint_pinned": {
        "es": "Fijado  \u00b7  al cambiar de modo vuelve a elegir el recomendado",
        "en": "Pinned  \u00b7  changing mode returns to the recommended pick",
        "pt": "Fixado  \u00b7  ao trocar de modo volta \u00e0 escolha recomendada",
    },
    "brawlers.hint_auto": {
        "es": "Toca un brawler para fijarlo  \u00b7  al cambiar de modo vuelve al recomendado",
        "en": "Tap a brawler to pin it  \u00b7  changing mode returns to the recommended pick",
        "pt": "Toque um brawler para fixar  \u00b7  ao trocar de modo volta ao recomendado",
    },
    "brawlers.note": {
        "es": "Cobertura, coach y forma: el lobby se lee, no se toca.",
        "en": "Coverage, coach and form: the lobby is read, not touched.",
        "pt": "Cobertura, coach e forma: o lobby \u00e9 lido, n\u00e3o \u00e9 tocado.",
    },
    "brawlers.coach.export": {"es": "exportar", "en": "export", "pt": "exportar"},
    "brawlers.coach.pin": {"es": "fijar mejor", "en": "pin best", "pt": "fixar melhor"},
    # ---- settings
    "settings.language": {"es": "idioma", "en": "language", "pt": "idioma"},
    "settings.language_hint": {
        "es": "Se aplica al reiniciar VANTA",
        "en": "applies when VANTA restarts",
        "pt": "Aplica ao reiniciar o VANTA",
    },
    "settings.restart": {"es": "reiniciar", "en": "restart", "pt": "reiniciar"},
    "settings.restart_dev": {
        "es": "Idioma guardado. Cierra y abre VANTA para verlo.",
        "en": "Language saved. Close and reopen VANTA to see it.",
        "pt": "Idioma salvo. Feche e reabra o VANTA para ver.",
    },
    # ---- empty states: a page that has nothing yet says what starts it
    "empty.start": {
        "es": "empezar una sesi\u00f3n",
        "en": "start a session",
        "pt": "iniciar uma sess\u00e3o",
    },
    "empty.folder": {"es": "abrir carpeta", "en": "open folder", "pt": "abrir pasta"},
    "empty.history.title": {
        "es": "todav\u00eda no hay sesiones",
        "en": "no sessions yet",
        "pt": "ainda n\u00e3o h\u00e1 sess\u00f5es",
    },
    "empty.history.reading.title": {
        "es": "leyendo sesiones",
        "en": "reading sessions",
        "pt": "lendo sess\u00f5es",
    },
    "empty.history.reading.hint": {
        "es": "El escaneo corre fuera de la ventana; los totales aparecen en cuanto termina.",
        "en": "The scan runs off the window; its totals land when it is done.",
        "pt": "A leitura roda fora da janela; os totais aparecem quando ela termina.",
    },
    "empty.history.hint": {
        "es": "Cada sesi\u00f3n escribe un JSONL en la carpeta de datos; aqu\u00ed "
        "aparecen su resultado y sus n\u00fameros.",
        "en": "Every session writes one JSONL to the data folder; its result "
        "and numbers land here.",
        "pt": "Cada sess\u00e3o escreve um JSONL na pasta de dados; o resultado "
        "e os n\u00fameros aparecem aqui.",
    },
    "empty.logs.title": {
        "es": "a\u00fan no hay registro",
        "en": "no log yet",
        "pt": "ainda sem registro",
    },
    "empty.logs.hint": {
        "es": "Cada l\u00ednea que el motor escribe aparece aqu\u00ed, la m\u00e1s nueva abajo.",
        "en": "Every line the engine writes lands here, the newest at the bottom.",
        "pt": "Cada linha que o motor escreve aparece aqui, a mais nova embaixo.",
    },
    "empty.playstyles.title": {
        "es": "No hay ning\u00fan archivo .pyla",
        "en": "no .pyla file found",
        "pt": "nenhum arquivo .pyla",
    },
    "empty.playstyles.hint": {
        "es": "Deja un .pyla en la carpeta, o vuelve a traer los archivos "
        "incluidos, y pulsa Recargar.",
        "en": "Drop a .pyla in the folder, or bring the bundled files back, then press Reload.",
        "pt": "Deixe um .pyla na pasta, ou traga os arquivos inclu\u00eddos "
        "de volta, e pressione Recarregar.",
    },
    "empty.coach.title": {
        "es": "El coach no ha visto ning\u00fan partido",
        "en": "The coach has not seen a match",
        "pt": "O coach n\u00e3o viu nenhuma partida",
    },
    "empty.coach.hint": {
        "es": "Una sesi\u00f3n de 3 segundos ya cuenta: despu\u00e9s de dos, "
        "cada brawler tiene su l\u00ednea.",
        "en": "A 3-second session already counts: after two, every brawler has its line.",
        "pt": "Uma sess\u00e3o de 3 segundos j\u00e1 conta: depois de duas, "
        "cada brawler tem a sua linha.",
    },
    # ---- dashboard and profile copy
    "live.sandbox": {"es": "vista previa", "en": "preview", "pt": "pr\u00e9via"},
    "live.field": {"es": "campo", "en": "field", "pt": "campo"},
    "live.idle.title": {"es": "sin sesi\u00f3n", "en": "no session yet", "pt": "sem sess\u00e3o"},
    "live.idle.hint": {
        "es": "Pulsa Start y el campo se mueve aqu\u00ed",
        "en": "Press Start and the field moves here",
        "pt": "Pressione Start e o campo se move aqui",
    },
    "live.legend": {
        "es": "anillo vida  \u00b7  pips munición  \u00b7  arco super  "
        "\u00b7  % enemigo  \u00b7  discontinuo/atenuado = retenido",
        "en": "ring health  \u00b7  pips ammo  \u00b7  arc super  "
        "\u00b7  % enemy  \u00b7  dashed/dimmed = held",
        "pt": "anel vida  \u00b7  pips muni\u00e7\u00e3o  \u00b7  arco super  "
        "\u00b7  % inimigo  \u00b7  tracejado/esmaecido = retido",
    },
    "live.stats.fps": {"es": "fps", "en": "fps", "pt": "fps"},
    "live.stats.time": {"es": "partida", "en": "match", "pt": "partida"},
    "live.stats.lobby": {"es": "lobby %ds", "en": "lobby %ds", "pt": "lobby %ds"},
    "live.stats.objective": {"es": "objetivo", "en": "objective", "pt": "objetivo"},
    "live.stats.result": {"es": "resultado", "en": "result", "pt": "resultado"},
    "live.stats.reason": {"es": "motivo", "en": "reason", "pt": "motivo"},
    "live.action.shot": {"es": "disparo", "en": "shot", "pt": "tiro"},
    "live.action.dodge": {"es": "esquiva", "en": "dodge", "pt": "esquiva"},
    "live.action.super": {"es": "super", "en": "super", "pt": "super"},
    "live.action.objective": {"es": "objetivo", "en": "objective", "pt": "objetivo"},
    "live.result.victory": {"es": "victoria", "en": "victory", "pt": "vit\u00f3ria"},
    "live.result.defeat": {"es": "derrota", "en": "defeat", "pt": "derrota"},
    "live.result.draw": {"es": "empate", "en": "draw", "pt": "empate"},
    "live.result.ended": {"es": "terminada", "en": "ended", "pt": "terminada"},
    "live.result.stopped": {"es": "detenida", "en": "stopped", "pt": "parada"},
    # The child writes these words in its own result record. A reason it did
    # not write stays hidden; a code with no entry shows its raw text.
    "live.reason.connection": {
        "es": "error de conexión",
        "en": "connection error",
        "pt": "erro de conexão",
    },
    "live.reason.engine": {"es": "error del motor", "en": "engine error", "pt": "erro do motor"},
    "live.reason.time": {"es": "tiempo agotado", "en": "time up", "pt": "tempo esgotado"},
    "live.reason.stopped": {"es": "salida manual", "en": "manual stop", "pt": "saída manual"},
    "live.reason.result": {
        "es": "pantalla de resultado",
        "en": "result screen",
        "pt": "tela de resultado",
    },
    "live.reason.lost": {"es": "jugador perdido", "en": "player lost", "pt": "jogador perdido"},
    "live.reason.frame": {
        "es": "tamaño de frame cambiado",
        "en": "frame size changed",
        "pt": "tamanho do frame mudou",
    },
    "palette.hint": {
        "es": "Filtrar  \u00b7  \u2191\u2193 / PgUp PgDn mover  \u00b7  "
        "Ctrl 1\u20139 ir a p\u00e1gina  \u00b7  Enter ejecutar  \u00b7  Esc cerrar",
        "en": "Filter  \u00b7  \u2191\u2193 / PgUp PgDn move  \u00b7  "
        "Ctrl 1\u20139 jump to a page  \u00b7  Enter run  \u00b7  Esc close",
        "pt": "Filtrar  \u00b7  \u2191\u2193 / PgUp PgDn mover  \u00b7  "
        "Ctrl 1\u20139 ir a p\u00e1gina  \u00b7  Enter executar  \u00b7  Esc fechar",
    },
    "palette.range": {
        "es": "{first}–{last} de {total}",
        "en": "{first}–{last} of {total}",
        "pt": "{first}–{last} de {total}",
    },
    "palette.empty": {
        "es": "ning\u00fan comando coincide",
        "en": "no command matches that",
        "pt": "nenhum comando corresponde",
    },
    "palette.open": {"es": "abrir", "en": "open", "pt": "abrir"},
    "palette.start": {
        "es": "iniciar sesi\u00f3n",
        "en": "start session",
        "pt": "iniciar sess\u00e3o",
    },
    "palette.stop": {"es": "detener sesi\u00f3n", "en": "stop session", "pt": "parar sess\u00e3o"},
    "palette.autopick_on": {
        "es": "autoelecci\u00f3n on",
        "en": "auto pick on",
        "pt": "escolha autom\u00e1tica on",
    },
    "palette.autopick_off": {
        "es": "autoelecci\u00f3n off",
        "en": "auto pick off",
        "pt": "escolha autom\u00e1tica off",
    },
    "palette.logs_folder": {
        "es": "Abrir la carpeta de logs",
        "en": "open the logs folder",
        "pt": "Abrir a pasta de logs",
    },
    "palette.data_folder": {
        "es": "Abrir la carpeta de datos",
        "en": "open the data folder",
        "pt": "Abrir a pasta de dados",
    },
    "palette.reload": {
        "es": "recargar playstyles",
        "en": "reload playstyles",
        "pt": "recarregar playstyles",
    },
    "palette.repo": {
        "es": "Abrir la p\u00e1gina de GitHub",
        "en": "open the GitHub page",
        "pt": "Abrir a p\u00e1gina do GitHub",
    },
    "palette.play": {"es": "jugar", "en": "play", "pt": "jogar"},
    "debug.copy": {"es": "copiar", "en": "copy", "pt": "copiar"},
    "debug.copied": {"es": "copiado", "en": "copied", "pt": "copiado"},
    "debug.save": {"es": "guardar", "en": "save", "pt": "salvar"},
    "debug.saved": {
        "es": "guardado {name}",
        "en": "saved {name}",
        "pt": "salvo {name}",
    },
    "debug.save_failed": {
        "es": "no se pudo guardar: {error}",
        "en": "could not save: {error}",
        "pt": "n\u00e3o foi poss\u00edvel salvar: {error}",
    },
    "debug.strafe": {"es": "strafe", "en": "strafe", "pt": "strafe"},
    "debug.engage": {"es": "engage", "en": "engage", "pt": "engage"},
    "debug.bundle": {"es": "paquete", "en": "bundle", "pt": "pacote"},
    "debug.bundled": {
        "es": "paquete {name}",
        "en": "bundle {name}",
        "pt": "pacote {name}",
    },
    "debug.bundle_failed": {
        "es": "no se pudo empaquetar: {error}",
        "en": "could not bundle: {error}",
        "pt": "não foi possível empacotar: {error}",
    },
    "debug.runtime": {"es": "entorno", "en": "runtime", "pt": "ambiente"},
    "debug.files": {"es": "archivos", "en": "files", "pt": "arquivos"},
    "debug.engine": {"es": "motor", "en": "engine", "pt": "motor"},
    "debug.field": {"es": "\u00faltimo cuadro", "en": "last frame", "pt": "\u00faltimo quadro"},
    "debug.version": {"es": "versi\u00f3n", "en": "version", "pt": "vers\u00e3o"},
    "debug.python": {"es": "python", "en": "python", "pt": "python"},
    "debug.tk": {"es": "tk", "en": "tk", "pt": "tk"},
    "debug.platform": {"es": "sistema", "en": "system", "pt": "sistema"},
    "debug.language": {"es": "idioma", "en": "language", "pt": "idioma"},
    "debug.unreadable": {
        "es": "no se pudo leer",
        "en": "could not be read",
        "pt": "n\u00e3o foi poss\u00edvel ler",
    },
    "debug.files_unreadable": {
        "es": "Una carpeta no se pudo leer ({error}).",
        "en": "A folder could not be read ({error}).",
        "pt": "N\u00e3o foi poss\u00edvel ler uma pasta ({error}).",
    },
    "debug.data": {"es": "datos", "en": "data", "pt": "dados"},
    "debug.logs": {"es": "registros", "en": "logs", "pt": "registros"},
    "debug.playstyles": {"es": "estilos", "en": "playstyles", "pt": "estilos"},
    "debug.brain": {"es": "estilo", "en": "playstyle", "pt": "estilo"},
    "debug.file": {"es": "archivo", "en": "file", "pt": "arquivo"},
    "debug.aggression": {"es": "aggression", "en": "aggression", "pt": "aggression"},
    "debug.withdraw_hp": {"es": "withdraw_hp", "en": "withdraw_hp", "pt": "withdraw_hp"},
    "debug.gadget_hp": {"es": "gadget_hp", "en": "gadget_hp", "pt": "gadget_hp"},
    "debug.super_hp": {"es": "super_hp", "en": "super_hp", "pt": "super_hp"},
    "debug.dodge": {"es": "dodge", "en": "dodge", "pt": "dodge"},
    "debug.default": {"es": "por defecto", "en": "default", "pt": "padrão"},
    "debug.stage": {"es": "etapa", "en": "stage", "pt": "etapa"},
    "debug.mode": {"es": "modo", "en": "mode", "pt": "modo"},
    "debug.clock": {"es": "reloj", "en": "clock", "pt": "rel\u00f3gio"},
    "debug.health": {"es": "salud", "en": "health", "pt": "vida"},
    "debug.ammo": {"es": "munici\u00f3n", "en": "ammo", "pt": "muni\u00e7\u00e3o"},
    "debug.ball": {"es": "bal\u00f3n", "en": "ball", "pt": "bola"},
    "debug.enemies": {"es": "enemigos", "en": "enemies", "pt": "inimigos"},
    "debug.target": {"es": "blanco", "en": "target", "pt": "alvo"},
    "debug.super": {"es": "súper", "en": "super", "pt": "super"},
    "debug.shells": {"es": "proyectiles", "en": "shells", "pt": "projéteis"},
    "debug.none": {"es": "ninguno", "en": "none", "pt": "nenhum"},
    "debug.fire": {"es": "disparar", "en": "fire", "pt": "disparar"},
    "debug.hold": {"es": "guardar", "en": "hold", "pt": "guardar"},
    "debug.tiles": {
        "es": "{tiles} casillas",
        "en": "{tiles} tiles",
        "pt": "{tiles} casas",
    },
    "debug.hp_value": {
        "es": "salud {hp}",
        "en": "health {hp}",
        "pt": "vida {hp}",
    },
    "debug.shells_value": {
        "es": "{n} en el aire · {r} recargando",
        "en": "{n} in the air · {r} reloading",
        "pt": "{n} no ar · {r} recarregando",
    },
    "debug.yes": {"es": "s\u00ed", "en": "yes", "pt": "sim"},
    "debug.no": {"es": "no", "en": "no", "pt": "n\u00e3o"},
    "debug.no_frame": {
        "es": "Empieza una sesi\u00f3n para leer el campo.",
        "en": "Start a session to read the field.",
        "pt": "Inicie uma sess\u00e3o para ler o campo.",
    },
    "debug.waiting": {
        "es": "Esperando el primer cuadro de esta sesi\u00f3n\u2026",
        "en": "Waiting for this session's first frame\u2026",
        "pt": "Aguardando o primeiro quadro desta sess\u00e3o\u2026",
    },
    "debug.field_note": {
        "es": "El \u00faltimo cuadro que el cerebro ley\u00f3.",
        "en": "The last frame the brain read.",
        "pt": "O \u00faltimo quadro que o c\u00e9rebro leu.",
    },
    "action.pause": {"es": "pausar", "en": "pause", "pt": "pausar"},
    "action.resume": {"es": "seguir", "en": "resume", "pt": "retomar"},
    "action.cancel": {"es": "cancelar", "en": "cancel", "pt": "cancelar"},
    "profile.badge": {
        "es": "aprendizaje autom\u00e1tico",
        "en": "auto-learning",
        "pt": "aprendizagem autom\u00e1tica",
    },
    "profile.open": {
        "es": "Ning\u00fan partido terminado  \u00b7  una parada temprana es "
        "abierta, no una derrota",
        "en": "No finished match yet  \u00b7  an early stop is open, not a loss",
        "pt": "Nenhuma partida terminada  \u00b7  uma parada cedo \u00e9 "
        "aberta, n\u00e3o uma derrota",
    },
    "profile.record": {
        "es": "{finished} terminado{es}  \u00b7  {wins}-{losses}",
        "en": "{finished} finished  \u00b7  {wins}-{losses}",
        "pt": "{finished} terminado{es}  \u00b7  {wins}-{losses}",
    },
    "profile.streak": {"es": "racha de {n}", "en": "{n} win streak", "pt": "sequ\u00eancia de {n}"},
    "profile.best_record": {
        "es": "{role} \u00b7 {wins}-{losses} en {n} terminado{es}",
        "en": "{role} \u00b7 {wins}-{losses} over {n} finished",
        "pt": "{role} \u00b7 {wins}-{losses} em {n} terminado{es}",
    },
    "coach.sessions_record": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  {wins}-{losses}",
        "en": "{sessions} session{s}  \u00b7  {wins}-{losses}",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  {wins}-{losses}",
    },
    "coach.sessions_open": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  abiertas",
        "en": "{sessions} session{s}  \u00b7  open",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  abertas",
    },
    "coach.sessions_goals": {
        "es": "{sessions} sesi\u00f3n{es}  \u00b7  {goals} gol{es_g}",
        "en": "{sessions} session{s}  \u00b7  {goals} goal{s_g}",
        "pt": "{sessions} sess\u00e3o{es}  \u00b7  {goals} gol{es_g}",
    },
    "coach.rate": {
        "es": "{rate} /sesi\u00f3n",
        "en": "{rate} /session",
        "pt": "{rate} /sess\u00e3o",
    },
    "profile.best_goals": {
        "es": "{role} \u00b7 {goals} gol{es_g} en {n} sesi\u00f3n{es}",
        "en": "{role} \u00b7 {goals} goal{s_g} over {n} session{s}",
        "pt": "{role} \u00b7 {goals} gol{es_g} em {n} sess\u00e3o{es}",
    },
    "page.playstyles.count": {"es": "{count} archivo{s}", "en": "{count} file{s}", "pt": "{count} arquivo{s}"},
    "playstyles.read_failed": {"es": "no se pudo leer la carpeta: {error}", "en": "could not read the folder: {error}", "pt": "não foi possível ler a pasta: {error}"},
    "playstyles.active_missing": {"es": "el archivo elegido ya no está: {name} · elige otro", "en": "the selected file is gone: {name} · pick another", "pt": "o arquivo escolhido sumiu: {name} · escolhe outro"},
    "history.damaged": {"es": "sesiones con campos ilegibles: {n}", "en": "sessions with unreadable fields: {n}", "pt": "sessões com campos ilegíveis: {n}"},
    "history.export": {"es": "exportar csv", "en": "export csv", "pt": "exportar csv"},
    "history.weekday.worst": {"es": "peor {day} {net}", "en": "worst {day} {net}", "pt": "pior {day} {net}"},
    "log.export_empty": {"es": "no hay sesiones que exportar", "en": "no sessions to export yet", "pt": "nenhuma sessão para exportar"},
    "log.exported": {"es": "historial guardado en {path}", "en": "history saved to {path}", "pt": "histórico salvo em {path}"},
    "log.coach_exported": {"es": "reporte del coach guardado en {path}", "en": "coach report saved to {path}", "pt": "relatório do coach salvo em {path}"},
    "log.coach_html_exported": {"es": "reporte html del coach guardado en {path}", "en": "coach html report saved to {path}", "pt": "relatório html do coach salvo em {path}"},
    "log.coach_changed": {
        "es": "coach \u00b7 playstyle recomendado cambi\u00f3 de {old} a {new}",
        "en": "coach \u00b7 recommended playstyle changed from {old} to {new}",
        "pt": "coach \u00b7 playstyle recomendado mudou de {old} para {new}",
    },
    "log.session_closed": {
        "es": "resumen de sesi\u00f3n: {matches} partidas \u00b7 {rate} \u00b7 {goals} goles \u00b7 guardado en {path}",
        "en": "session summary: {matches} matches \u00b7 {rate} \u00b7 {goals} goals \u00b7 saved to {path}",
        "pt": "resumo da sess\u00e3o: {matches} partidas \u00b7 {rate} \u00b7 {goals} gols \u00b7 salvo em {path}",
    },
    "log.export_failed": {"es": "no se pudo escribir el csv: {error}", "en": "could not write the csv: {error}", "pt": "não foi possível escrever o csv: {error}"},
    "empty.history.error.title": {"es": "no se pudieron leer las sesiones", "en": "could not read the sessions", "pt": "não foi possível ler as sessões"},
    "empty.history.error.hint": {"es": "La carpeta de datos no respondió. Revisa que exista y que puedas leerla; el resto de la app sigue en pie.", "en": "The data folder did not answer. Check that it exists and that you can read it; the rest of the app is fine.", "pt": "A pasta de dados não respondeu. Verifique se ela existe e se você pode lê-la; o resto do app continua."},
    "empty.history.retry": {"es": "reintentar", "en": "retry", "pt": "tentar de novo"},
    "palette.check_updates": {"es": "buscar actualizaciones", "en": "check for updates", "pt": "verificar atualizações"},
    "log.plan_copy_empty": {
        "es": "no hay plan para copiar",
        "en": "no plan to copy",
        "pt": "nenhum plano para copiar",
    },
    "log.plan_copied": {
        "es": "plan copiado · {n} brawlers",
        "en": "plan copied · {n} brawlers",
        "pt": "plano copiado · {n} brawlers",
    },
    "log.plan_paste_empty": {
        "es": "el portapapeles no tiene un plan",
        "en": "the clipboard has no plan",
        "pt": "a área de transferência não tem um plano",
    },
    "log.plan_bad": {
        "es": "plan no válido · {error}",
        "en": "bad plan · {error}",
        "pt": "plano inválido · {error}",
    },
    "log.plan_pasted": {
        "es": "plan pegado · {n} brawlers",
        "en": "plan pasted · {n} brawlers",
        "pt": "plano colado · {n} brawlers",
    },
    "log.plan_sort_empty": {
        "es": "no hay plan para ordenar",
        "en": "no plan to sort",
        "pt": "nenhum plano para ordenar",
    },
    "log.plan_sorted": {
        "es": "plan ordenado · {n} brawlers",
        "en": "plan sorted · {n} brawlers",
        "pt": "plano ordenado · {n} brawlers",
    },
    "log.plan_cleared": {
        "es": "plan borrado · {n} brawlers",
        "en": "plan cleared · {n} brawlers",
        "pt": "plano apagado · {n} brawlers",
    },
    "log.plan_clear_empty": {
        "es": "no hay plan para borrar",
        "en": "no plan to clear",
        "pt": "nenhum plano para apagar",
    },
    "log.plan_laddered": {
        "es": "plan escalera armado · {n} brawlers",
        "en": "ladder plan built · {n} brawlers",
        "pt": "plano escada montado · {n} brawlers",
    },
    "log.plan_laddered_skipped": {
        "es": "plan escalera armado · {n} brawlers · {skipped} quedaron fuera",
        "en": "ladder plan built · {n} brawlers · {skipped} left out",
        "pt": "plano escada montado · {n} brawlers · {skipped} ficaram de fora",
    },
    "log.plan_ladder_done": {
        "es": "todos los brawlers ya están en 1000 o más",
        "en": "every brawler is at 1000 or more",
        "pt": "todos os brawlers já estão em 1000 ou mais",
    },
    "log.plan_ladder_empty": {
        "es": "todavía no hay trofeos leídos",
        "en": "no trophies read yet",
        "pt": "ainda não há troféus lidos",
    },
    "log.backup_saved": {
        "es": "copia guardada en {path}",
        "en": "backup saved to {path}",
        "pt": "cópia salva em {path}",
    },
    "log.backup_restored": {
        "es": "copia restaurada · reinicia para aplicar todo",
        "en": "backup restored · restart to apply all",
        "pt": "cópia restaurada · reinicie para aplicar tudo",
    },
    "log.backup_bad": {
        "es": "copia mala: {error}",
        "en": "bad backup: {error}",
        "pt": "cópia ruim: {error}",
    },
    "log.backup_failed": {
        "es": "no se pudo guardar la copia: {error}",
        "en": "could not save the backup: {error}",
        "pt": "não foi possível salvar a cópia: {error}",
    },
    "log.plan_pushed": {
        "es": "plan armado · {n} brawlers",
        "en": "plan built · {n} brawlers",
        "pt": "plano montado · {n} brawlers",
    },
    "log.plan_pushed_skipped": {
        "es": "plan armado · {n} brawlers · {skipped} quedaron fuera",
        "en": "plan built · {n} brawlers · {skipped} left out",
        "pt": "plano montado · {n} brawlers · {skipped} ficaram de fora",
    },
    "log.plan_push_empty": {
        "es": "todavía no hay trofeos leídos",
        "en": "no trophies read yet",
        "pt": "ainda não há troféus lidos",
    },
    "log.plan_push_done": {
        "es": "todos los brawlers ya están en 1000 o más",
        "en": "every brawler is at 1000 or more",
        "pt": "todos os brawlers já estão em 1000 ou mais",
    },
    "log.recap": {
        "es": "resumen copiado y guardado en {path}",
        "en": "recap copied and saved to {path}",
        "pt": "resumo copiado e salvo em {path}",
    },
    "log.recap_failed": {
        "es": "no se pudo guardar el resumen: {error}",
        "en": "could not save the recap: {error}",
        "pt": "não foi possível salvar o resumo: {error}",
    },
    "log.summary_empty": {
        "es": "no hay sesiones para resumir",
        "en": "no sessions to summarize yet",
        "pt": "nenhuma sessão para resumir",
    },
    "log.session_summary": {
        "es": "resumen guardado en {path}",
        "en": "summary saved to {path}",
        "pt": "resumo salvo em {path}",
    },
    "log.session_summary_failed": {
        "es": "no se pudo escribir el resumen: {error}",
        "en": "could not write the summary: {error}",
        "pt": "não foi possível escrever o resumo: {error}",
    },
    "log.draft_meta_saved": {
        "es": "meta del draft guardada en {path}",
        "en": "draft meta saved to {path}",
        "pt": "meta do draft salva em {path}",
    },
    "log.draft_meta_loaded": {
        "es": "meta del draft cargada: {brawlers} brawlers · {maps} mapas",
        "en": "draft meta loaded: {brawlers} brawlers · {maps} maps",
        "pt": "meta do draft carregada: {brawlers} brawlers · {maps} mapas",
    },
    "log.draft_meta_missing": {
        "es": "no hay draft-meta.json en la carpeta de registros",
        "en": "no draft-meta.json in the logs folder",
        "pt": "não há draft-meta.json na pasta de registros",
    },
    "log.draft_meta_invalid": {
        "es": "meta del draft inválida: {error}",
        "en": "invalid draft meta: {error}",
        "pt": "meta do draft inválida: {error}",
    },
    "log.draft_meta_failed": {
        "es": "no se pudo guardar la meta del draft: {error}",
        "en": "could not save the draft meta: {error}",
        "pt": "não foi possível salvar a meta do draft: {error}",
    },
    "log.draft_map": {
        "es": "mapa del draft: {map}", "en": "draft map: {map}",
        "pt": "mapa do draft: {map}",
    },
    "log.copied": {
        "es": "registro copiado · {lines} líneas",
        "en": "log copied · {lines} lines",
        "pt": "registro copiado · {lines} linhas",
    },
    "log.copy_empty": {
        "es": "nada que copiar todavía",
        "en": "nothing to copy yet",
        "pt": "nada para copiar ainda",
    },
    "log.saved": {
        "es": "registro guardado · {name}",
        "en": "log saved · {name}",
        "pt": "registro salvo · {name}",
    },
    "log.save_empty": {
        "es": "nada que guardar todavía",
        "en": "nothing to save yet",
        "pt": "nada para salvar ainda",
    },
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
