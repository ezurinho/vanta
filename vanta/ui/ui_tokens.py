"""The numbers the widgets share: the sizes, the tones and the formatters.

The palette is the single place a pitch, a bar or a badge gets its size, so a
height cannot drift between two widgets.
"""
from __future__ import annotations

from ..core.brawlers import TRAIT_LABEL
from ..core.format import FIELD_KEYS, ammo
from ..core.tracking import MATCH_RADIUS, pair
from . import theme as T

REPO_URL = "https://github.com/ezurinho/vanta"

NAV = (
    ("home", "play"),
    ("dashboard", "dashboard"),
    ("queue", "queue"),
    ("brawlers", "brawler"),
    ("playstyles", "playstyle"),
    ("history", "history"),
    ("profile", "profile"),
    ("logs", "logs"),
    ("settings", "settings"),
    ("debug", "code"),
    ("updates", "refresh"),
)

NAV_SPLIT = 5

HOME_STAGE_W = 340

HOME_STAGE_H = 158

HOME_STAGE_TOP = 108

HOME_GAP = 28

GUTTER = T.PAD_PAGE   # the page margin: theme.PAD_PAGE, the vertical edge

GUTTER_X = T.PAD_PAGE_X   # the side margin: a little more air than the top

STAGE_TONE = {"match": T.OK, "result": T.ACCENT, "lobby": T.INFO}

TRAIT_KEYS = {label: key for key, label in TRAIT_LABEL.items()}

def local_role(app, role: str) -> str:
    """Role names are UI copy, not roster data."""
    return app.t("role.%s" % role) if role else role

def local_reach(app, reach: str) -> str:
    return app.t("reach.%s" % reach) if reach else reach

def local_description(app, path, description="", bundled=False) -> str:
    """A shipped playstyle speaks the page's language; a user's file as written."""
    if not bundled:
        # A downloaded file can share a shipped file's name: the folder, not
        # the stem, decides whose words it is.
        return description or app.t("playstyles.no_description")
    name = str(path or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = name[:-5] if name.endswith(".pyla") else name
    key = "pyla.%s.desc" % name
    text = app.t(key)
    if text == key:
        return description or app.t("playstyles.no_description")
    return text

def local_reasons(app, reasons) -> str:
    """The picker returns English labels; show them in the app language."""
    parts = []
    for reason in reasons or ():
        key = TRAIT_KEYS.get(reason)
        parts.append(app.t("trait.%s" % key) if key else reason)
    return "  \u00b7  ".join(parts)

LOG_LINES = 2000          # visible session log; the JSONL on disk is complete
                          # (tests patch it through `vanta.ui`)

LOG_TRIM = 64             # trim in batches, not once per appended line

AUTO_NEXT_MS = 1600       # pause after a decided match

RETRY_NEXT_MS = 3000      # pause after an engine failure

MAX_SESSION_FAILURES = 3  # stop auto-next instead of spinning on a broken engine

STALL_SECONDS = 15.0      # a frame gap this long is a stalled source, not slow play

def fit(text: str, width: int, size: int = T.BODY, weight: str = "normal") -> str:
    """Shorten to fit a pixel width, with an ellipsis, never mid-word.

    The cut walks back to the last space when the words before it keep at
    least 60% of the room, so a sentence ends on a whole word ("primera
    linea...") instead of through one ("primera line..."); a path or one
    long word has no space to walk back to and keeps the character cut.
    """
    text = str(text)
    if T.measure(text, size, weight) <= width:
        return text
    while text and T.measure(text + "\u2026", size, weight) > width:
        text = text[:-1]
    cut = text.rstrip()
    head, _, _tail = cut.rpartition(" ")
    if head and T.measure(head + "\u2026", size, weight) >= width * 0.6:
        cut = head
    # A line that ends on a short function word ("de", "y") is still a
    # bad cut: walk back one word at a time while each further cut keeps
    # 35% of the room, so a 118 px label of `primera linea de la pared`
    # ends on `primera linea...`, not on `primera linea de...` or `la...`.
    while len(cut.rsplit(" ", 1)[-1]) <= 3:
        head, _, _tail = cut.rpartition(" ")
        if not head or T.measure(head + "…", size, weight) < width * 0.35:
            break
        cut = head
    return cut + "\u2026"

SYSTEM_ACCOUNTS = frozenset({
    "administrator", "administrador", "administrateur", "admin", "user",
    "usuario", "utilizador", "usuário", "default", "system", "root",
    "owner", "guest", "convidado",
})

NAME_CHARS = 24

def _shorten(text: str) -> str:
    """A name the hero can say: cut at a word boundary, then an ellipsis.

    The greeting is the page's one loud line; an account is not a
    paragraph. A name longer than ``NAME_CHARS`` is cut at its last whole
    word, and a word longer than that is cut at the character, so the
    greeting keeps one line instead of three and the state pill stays
    inside the hero.
    """
    if len(text) <= NAME_CHARS:
        return text
    head = text[:NAME_CHARS + 1]
    cut = head.rsplit(" ", 1)[0] if " " in head else text[:NAME_CHARS - 1]
    return cut.rstrip(" -,._") + "\u2026"

def display_name(raw) -> str:
    """The Windows account as a name, or "" when it is a machine account.

    The hero greets a person, so a system account (Administrator, Default,
    SYSTEM) is no name at all: the greeting stays a plain "Buenas noches"
    instead of addressing a role. A domain or an e-mail is cut down to the
    account, `_`, `-` and `.` become spaces, the case is kept as written
    (`ezur` is `ezur`, not `Ezur`), and a name longer than a greeting can
    cut at a word (`equipo de soporte…`).
    """
    text = str(raw or "").strip()
    if "\\" in text:
        text = text.rsplit("\\", 1)[-1]
    if "@" in text:
        text = text.split("@", 1)[0]
    text = " ".join(text.replace("_", " ").replace("-", " ")
                     .replace(".", " ").split())
    if not text or text.casefold() in SYSTEM_ACCOUNTS:
        return ""
    return _shorten(text)

def greeting_key(hour) -> str:
    """The part of the day at an hour: night, morning, afternoon, evening."""
    try:
        hour = int(hour) % 24
    except (TypeError, ValueError):
        return "evening"
    if hour < 5 or hour >= 22:
        return "night"
    if hour < 12:
        return "morning"
    if hour < 18:
        return "afternoon"
    return "evening"

def greet(app, hour, raw="") -> str:
    """The hero's greeting: the part of the day and, if there is one, a name."""
    greeting = app.t("home.greeting." + greeting_key(hour))
    name = display_name(raw)
    return app.t("home.greeting.named", greeting=greeting,
                 name=name) if name else greeting

def fmt_pct(value) -> str:
    return "\u2014" if value is None else "%d%%" % round(value * 100)

def fmt_ammo(value) -> str:
    return "\u2014" if value is None else ammo(value)

def fmt_time(seconds) -> str:
    if seconds is None:
        return "\u2014"
    seconds = int(max(0, seconds))
    return "%02d:%02d" % (seconds // 60, seconds % 60)

def fmt_size(size: float) -> str:
    if size >= 1024 * 1024:
        return "%.1f MB" % (size / (1024 * 1024))
    return "%.0f KB" % max(1, size / 1024)

def fmt_duration(seconds: float) -> str:
    """A length of time in the words a person reads, not a stopwatch.

    '1 h 12 min', '4 min 12 s', '42 s': History and Profile both show
    durations, and two spellings of the same half hour is one of the details
    that made the pages look assembled instead of designed.
    """
    seconds = int(max(0, seconds))
    if seconds >= 3600:
        return "%d h %02d min" % (seconds // 3600, seconds % 3600 // 60)
    if seconds >= 60:
        return "%d min %02d s" % (seconds // 60, seconds % 60)
    return "%d s" % seconds

def fmt_count(value) -> str:
    """A whole number grouped by a thin space: 1 234 567.

    None is an unknown number, not a zero: a page that has never run has no
    frames, and a dash is the difference between "none" and "measured none".
    """
    if value is None:
        return "\u2014"
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return "\u2014"
    return "{:,}".format(number).replace(",", " ")

HALO_R = 9.0

CORE_R = 6.0

BAR_W = 30.0

BAR_H = 4.5

BAR_LIFT = 13.0

BAR_MIN_W = 20.0

BAR_MIN_H = 3.5

def mark(raw):
    """(x, y, health) from a snapshot mark; anything unusable is None."""
    try:
        hp = raw[2] if len(raw) > 2 else None
        return (float(raw[0]), float(raw[1]), hp)
    except (TypeError, IndexError, KeyError, ValueError):
        return None

def normalise_snap(snap) -> dict:
    """A snapshot the canvas can draw: every enemy mark is a 3-tuple.

    Marks already in that shape are passed through, so the 60 Hz redraw does
    not rebuild the list for nothing.
    """
    out = snap or {}
    marks = out.get("enemies") or []
    if all(isinstance(m, tuple) and len(m) == 3 for m in marks):
        return out
    out = dict(out)
    out["enemies"] = [m for m in (mark(raw) for raw in marks) if m is not None]
    return out

def ease_enemies(old, new, k: float = 0.34, radius: float = MATCH_RADIUS) -> list:
    """Glide each enemy towards the detection that is actually it.

    Identity is position: NMS can reorder the list, and pairing by index
    would animate one enemy's health onto another. An enemy that leaves the
    frame is dropped and a new one appears where it is; one count change
    must not snap every survivor to its target, which is what the old
    all-or-nothing pairing did.
    """
    old = [m for m in (mark(raw) for raw in old or []) if m is not None]
    new = [m for m in (mark(raw) for raw in new or []) if m is not None]
    if not old:
        return list(new)
    matches, appeared = pair([(o[0], o[1]) for o in old],
                             [(n[0], n[1]) for n in new], radius)
    out = []
    for oi, ni in matches:
        ox, oy, old_hp = old[oi]
        nx, ny, hp = new[ni]
        # The health glides too: a bar that snaps every frame flickers, and
        # the number beside it would jump while its fill eased.
        if old_hp is not None and hp is not None:
            hp = old_hp + (hp - old_hp) * k
        out.append((ox + (nx - ox) * k, oy + (ny - oy) * k, hp))
    for ni in appeared:
        out.append(new[ni])          # it appears there, it does not fly in
    return out

def bar_boxes(cx: float, cy: float, s: float, hp: float):
    """(track, fill) rectangles in canvas pixels for one enemy health bar.

    The track is the full bar, so a wounded enemy still shows how much is
    missing; the fill is the health fraction inside it.
    """
    w = max(BAR_MIN_W, BAR_W * s)
    h = max(BAR_MIN_H, BAR_H * s)
    bottom = cy - max(HALO_R + 2.0, BAR_LIFT * s)
    top = bottom - h
    fill = w * max(0.0, min(1.0, hp))
    return ((cx - w / 2.0, top, cx + w / 2.0, bottom),
            (cx - w / 2.0, top, cx - w / 2.0 + fill, bottom))

def field_view(snap) -> dict:
    """The declared snapshot fields, and nothing the field cannot draw."""
    return {key: snap.get(key) for key in FIELD_KEYS}

def _clamp01(value) -> float:
    return max(0.0, min(1.0, float(value)))

ARENA = "#0E1217"

BODY_HALO = "#1A1309"

BAR_TRACK = T.mix(T.SURFACE3, T.TEXT, 0.26)

BAR_TRACK_EDGE = T.mix(BAR_TRACK, T.TEXT, 0.10)

PIP_EMPTY = T.mix(T.SURFACE3, T.TEXT, 0.28)

PLAYER_LOW = T.mix(T.OK, T.SURFACE, 0.38)

ENEMY_LOW = T.mix(T.BAD, T.SURFACE, 0.78)

def held_style(held: bool) -> dict:
    """The one mark for a reading the HUD served from its hold: dashed."""
    return {"dash": (2, 2)} if held else {}

def held_tone(color: str) -> str:
    """A held mark's colour: the same hue, dimmed toward the field's surface."""
    return T.mix(color, T.SURFACE3, 0.45)

def hp_tone(hp) -> str:
    """The player's green family: bright at full health, never fading at 0.

    Green is the player (and the teammate's cyan); the enemy's red family is
    `enemy_tone`, and the two must never trade places. The low end stays a
    mid green so a dying player's ring does not fade into the field.
    """
    return T.mix(PLAYER_LOW, T.OK, _clamp01(hp))

def enemy_tone(hp) -> str:
    """The enemy's red family: dark when nearly dead, the bar's red at full."""
    return T.mix(ENEMY_LOW, T.BAD, _clamp01(hp))

ENEMY_NUMBER = T.mix(T.BAD, T.TEXT, 0.22)
