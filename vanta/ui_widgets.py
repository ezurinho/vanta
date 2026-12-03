"""The shared visual pieces: the toolkit, the cards, the palette and the hero."""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont

from . import APP_NAME, __version__
from . import mark as markart
from . import theme as T
from .brawlers import ROLE_COLOR, TRAIT_LABEL
from .format import FIELD_KEYS, ammo, ammo_pips
from .modes import MODES, get
from .sim import BUSHES, FIELD_H, FIELD_W, WALLS
from .tracking import MATCH_RADIUS, pair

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
)



NAV_SPLIT = 5



HOME_HERO_W = 680



HOME_STAGE_W = 300



HOME_GAP = 28



HOME_PAD = 26



GUTTER = T.PAD_PAGE   # the page margin: theme.PAD_PAGE, the vertical edge



GUTTER_X = T.PAD_PAGE_X   # the side margin: a little more air than the top



STAGE_TONE = {"match": T.OK, "result": T.ACCENT, "lobby": T.INFO}



TRAIT_KEYS = {label: key for key, label in TRAIT_LABEL.items()}



def local_role(app, role: str) -> str:
    """Role names are UI copy, not roster data."""
    return app.t("role.%s" % role) if role else role



def local_reach(app, reach: str) -> str:
    return app.t("reach.%s" % reach) if reach else reach



def local_reasons(app, reasons) -> str:
    """The picker returns English labels; show them in the app language."""
    parts = []
    for reason in reasons or ():
        key = TRAIT_KEYS.get(reason)
        parts.append(app.t("trait.%s" % key) if key else reason)
    return "  \u00b7  ".join(parts)



UI = T.FONT



MONO = T.MONO



LOG_LINES = 2000          # visible session log; the JSONL on disk is complete



LOG_TRIM = 64             # trim in batches, not once per appended line



AUTO_NEXT_MS = 1600       # pause after a decided match



RETRY_NEXT_MS = 3000      # pause after an engine failure



MAX_SESSION_FAILURES = 3  # stop auto-next instead of spinning on a broken engine



STALL_SECONDS = 15.0      # a frame gap this long is a stalled source, not slow play



def fit(text: str, width: int, size: int = 9, weight: str = "normal") -> str:
    """Shorten to fit a pixel width, with an ellipsis. Never splits a word badly."""
    text = str(text)
    if T.measure(text, size, weight) <= width:
        return text
    while text and T.measure(text + "\u2026", size, weight) > width:
        text = text[:-1]
    return text.rstrip() + "\u2026"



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



class PageHeader(tk.Frame):
    """The same header block on every page: an eyebrow, a sentence, controls.

    Six pages each built this by hand with four different bottom margins, so
    the first row of every page started on a different line, and the count or
    the button beside the sentence moved with it. One class means a header
    cannot drift again: the page's title lives in the top bar, and this block
    is the eyebrow, the one sentence under it and the controls on the right.
    """

    def __init__(self, master, eyebrow, sub):
        super().__init__(master, bg=T.BG)
        self.columnconfigure(0, weight=1)
        left = tk.Frame(self, bg=T.BG)
        left.grid(row=0, column=0, sticky="w")
        T.label(left, eyebrow, size=T.EYEBROW, weight="bold",
                fg=T.DIM).pack(anchor="w")
        self.sub = T.label(left, sub, size=T.BODY, fg=T.MUTED)
        self.sub.pack(anchor="w", pady=(2, 0))
        # The controls sit on the eyebrow's own line, so a pill or a button
        # never pushes the sentence down.
        self.right = tk.Frame(self, bg=T.BG)
        self.right.grid(row=0, column=1, sticky="e")



class EmptyState(tk.Frame):
    """What a page says before it has anything to show.

    A blank rectangle reads as a page that failed to load, and a bare sentence
    in the middle of it does not say what to do next. Every page uses this
    block: an icon, a title, one sentence and, when there is one, the control
    that starts the thing the page is waiting for.
    """

    def __init__(self, master, icon_name, title, hint, *, bg=T.BG,
                 tone=T.MUTED, action="", command=None, pad=T.PAD_CARD):
        super().__init__(master, bg=bg)
        row = tk.Frame(self, bg=bg)
        row.pack(anchor="center", padx=pad, pady=pad)
        mark = tk.Canvas(row, width=34, height=34, bg=bg, highlightthickness=0,
                         bd=0)
        mark.pack(side="left", padx=(0, 12))
        T.rounded(mark, 1, 1, 33, 33, 10, fill=T.SURFACE2, outline=T.LINE_SOFT)
        T.icon(mark, icon_name, 17, 17, size=17, color=tone, width=1.6)
        words = tk.Frame(row, bg=bg)
        words.pack(side="left", fill="x")
        self.title = T.label(words, title, size=T.BODY, weight="bold",
                             fg=T.TEXT, bg=bg)
        self.title.pack(anchor="w")
        # 380, not 440: the profile's coach column leaves the hint 398 px at
        # the 1120 minimum, and a wider wrap cut the sentence at its edge.
        self.hint = T.label(words, hint, size=T.SMALL, fg=T.MUTED, bg=bg,
                            wraplength=380)
        self.hint.pack(anchor="w", pady=(2, 0))
        self.button = None
        if command is not None and action:
            self.button = T.Button(words, action, command, variant="ghost",
                                   width=136, height=28, font_size=T.SMALL, bg=bg)
            self.button.pack(anchor="w", pady=(9, 0))



class LinkRow(tk.Canvas):
    """A quiet rail link: an icon, two words, hover and the keyboard.

    It is a canvas, not a label, so it takes the same focus ring as every
    other control the app draws, and Space runs it the way a click does.
    """

    W, H = 206, 24

    def __init__(self, master, icon_name, text, command, *, bg=T.RAIL):
        super().__init__(master, width=self.W, height=self.H, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.text = text
        self.command = command
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=7, inset=1.0)
        self._draw()

    def _click(self, _event=None):
        self.command()

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.W, self.winfo_width() or self.W)
        h = self.H
        tone = T.MUTED if self._hover else T.DIM
        T.icon(self, self.icon_name, 9, h / 2, size=13, color=tone, width=1.4)
        self.create_text(26, h / 2, text=fit(self.text, w - 30, T.SMALL),
                         anchor="w", fill=tone, font=(UI, T.SMALL))
        T.draw_ring(self, w, h, 7, 1.0)



class Pitch(tk.Canvas):
    """The field: what the bot sees, and where it is looking."""

    MARGIN = 14.0

    @classmethod
    def arena_scale(cls, width, height):
        """The pixels per field unit for a canvas of this size."""
        return min(max(0.0, width - cls.MARGIN) / FIELD_W,
                   max(0.0, height - cls.MARGIN) / FIELD_H)

    @classmethod
    def arena_size(cls, width, height):
        """The arena a canvas of this size draws, in pixels."""
        s = cls.arena_scale(width, height)
        return FIELD_W * s, FIELD_H * s

    def __init__(self, master, width=520, height=300):
        super().__init__(master, width=width, height=height, bg=T.SURFACE,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.snap = None
        self.trail = []
        self.goal_alpha = 0.0
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self.w, self.h = event.width, event.height
        self._draw()

    def set_view(self, snap, trail, goal_alpha):
        self.snap = snap
        self.trail = trail
        self.goal_alpha = goal_alpha
        self._draw()

    def _scale(self):
        s = self.arena_scale(self.w, self.h)
        ox = (self.w - FIELD_W * s) / 2
        oy = (self.h - FIELD_H * s) / 2
        return s, ox, oy

    def _shadow(self, a, b, shade, ox, oy, w, h):
        x1 = max(ox + 2, a[0] + 2)
        y1 = max(oy + 2, a[1] + 2.5)
        x2 = min(ox + w - 2, b[0] + 2)
        y2 = min(oy + h - 2, b[1] + 2.5)
        if x2 > x1 and y2 > y1:
            self.create_rectangle(x1, y1, x2, y2, fill=shade, outline="")

    def _draw(self):
        self.delete("all")
        self._number_boxes = []
        s, ox, oy = self._scale()
        if s <= 0:
            return

        def pt(p):
            return (ox + p[0] * s, oy + p[1] * s)

        w, h = 1280 * s, 720 * s
        T.rounded(self, ox, oy, ox + w, oy + h, 10,
                  fill=ARENA, outline=T.LINE)
        self.create_rectangle(ox, oy, ox + w, oy + h, outline="")

        # The arena is a surface, not a flat fill: mowing bands run across
        # it, full width (the side inset would read as a pinstripe) and clear
        # of the rounded corners. The border is redrawn after them, because
        # a band covers the 1 px edge it crosses.
        band = T.mix(ARENA, T.LINE, 0.22)
        for top in range(0, 720, 360):
            y1 = max(oy + 12, oy + top * s)
            y2 = min(oy + h - 12, oy + (top + 180) * s)
            if y2 > y1:
                self.create_rectangle(ox, y1, ox + w, y2,
                                      fill=band, outline="")
        T.rounded(self, ox, oy, ox + w, oy + h, 10, fill="",
                  outline=T.LINE)

        # One line every three tiles, barely there.
        step = 108 * s
        x = ox + step
        while x < ox + w - 1:
            self.create_line(x, oy + 1, x, oy + h - 1, fill="#11151B")
            x += step
        y = oy + step
        while y < oy + h - 1:
            self.create_line(ox + 1, y, ox + w - 1, y, fill="#11151B")
            y += step

        # The two goals, tinted by side: theirs cold, yours warm.
        for gy, fill, edge in ((0, "#1B1215", "#3A2529"),
                               (720 - 56, "#1B1509", "#3D3218")):
            a, b = pt((640 - 100, gy)), pt((640 + 100, gy + 56))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=edge, fill=fill)

        self.create_line(*pt((0, 360)), *pt((1280, 360)), fill="#171C22")
        cx, cy = pt((640, 360))
        r = 90 * s
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#171C22")
        self.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill="#171C22",
                         outline="")
        # The lit rim belongs to the whole top edge, so it is drawn after the
        # goals: a goal box must not interrupt the arena's own light.
        self.create_line(ox + 12, oy + 1.4, ox + w - 12, oy + 1.4,
                         fill=T.mix(ARENA, T.TEXT, 0.05))

        # Every block sits in its own contact shadow, clamped to the arena:
        # a 2 px drop grounds the geometry without drawing a second outline.
        shade = T.mix(ARENA, "#000000", 0.55)
        for x1, y1, x2, y2 in BUSHES:
            a, b = pt((x1, y1)), pt((x2, y2))
            self._shadow(a, b, shade, ox, oy, w, h)
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#101A14",
                                  outline="#1A261D")
        for x1, y1, x2, y2 in WALLS:
            a, b = pt((x1, y1)), pt((x2, y2))
            self._shadow(a, b, shade, ox, oy, w, h)
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#1D232B",
                                  outline="#262D37")

        snap = normalise_snap(self.snap)
        if self.snap is None:
            self._idle_overlay()
            return

        for zone in snap.get("safes", []):
            a, b = pt((zone[0] - 20, zone[1] - 10)), pt((zone[0] + 20, zone[1] + 10))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=T.MUTED, dash=(2, 2))
        if snap.get("zone"):
            zx, zy = pt((snap["zone"][0] - 100, snap["zone"][1] - 100))
            zw = 200 * s
            self.create_rectangle(zx, zy, zx + zw, zy + zw, outline="#2C3A2E",
                                  fill="#111A14")
        if snap.get("objective"):
            ox2, oy2 = pt(snap["objective"])
            self.create_polygon(ox2, oy2 - 7, ox2 + 7, oy2, ox2, oy2 + 7,
                                ox2 - 7, oy2, outline=T.ACCENT, fill="",
                                dash=(2, 2))
        for gx, gy in snap.get("gems", []):
            x, y = pt((gx, gy))
            self.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y,
                                fill="#8ED7FF", outline="")
        if snap.get("ball"):
            for i in range(1, len(self.trail)):
                a, b = pt(self.trail[i - 1]), pt(self.trail[i])
                fade = i / max(1, len(self.trail))
                self.create_line(*a, *b, fill=T.mix("#11151B", T.TEXT, fade * 0.55),
                                 width=2)
            x, y = pt(snap["ball"])
            self.create_oval(x - 7, y - 7, x + 7, y + 7,
                             outline=T.mix("#0E1217", T.TEXT, 0.25))
            self.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=T.TEXT,
                             outline="")
        for mx, my in snap.get("teammates") or []:
            x, y = pt((mx, my))
            self.create_oval(x - 15, y - 15, x + 15, y + 15, fill="#0E1712",
                             outline="#22402F", tags="mate")
            self.create_oval(x - 6, y - 6, x + 6, y + 6, fill=T.OK, outline="",
                             tags="mate")
        for ex, ey, hp in snap.get("enemies", []):
            x, y = pt((ex, ey))
            self.create_oval(x - HALO_R, y - HALO_R, x + HALO_R, y + HALO_R,
                             fill=T.mix("#0E1217", T.BAD, 0.16), outline="",
                             tags="enemy")
            self.create_oval(x - CORE_R, y - CORE_R, x + CORE_R, y + CORE_R,
                             fill=T.BAD, outline="", tags="enemy")
            if hp is not None:
                track, fill = bar_boxes(x, y, s, hp)
                self.create_rectangle(*track, fill=BAR_TRACK,
                                      outline=BAR_TRACK_EDGE,
                                      tags="enemy_hp_track")
                self.create_rectangle(*fill, fill=enemy_tone(hp), outline="",
                                      tags="enemy_hp")
                # The number is the detail the bar cannot give: 40% and 60% are
                # two fills that look alike at 30 px wide.
                self._enemy_percent(track, hp)
        if snap.get("player"):
            x, y = pt(snap["player"])
            mx, my = snap.get("move") or (0.0, 0.0)
            mag = math.hypot(mx, my) or 1.0
            self.create_oval(x - 17, y - 17, x + 17, y + 17, fill=BODY_HALO,
                             outline="", tags="player_body")
            ball = snap.get("ball")
            if ball:
                px, py = snap["player"]
                if (px - ball[0]) ** 2 + (py - ball[1]) ** 2 < 3600:
                    self.create_oval(x - 12, y - 12, x + 12, y + 12,
                                     outline=T.mix(T.ACCENT, "#FFFFFF", 0.45))
            # 17 px, not 22: the pips sit 20 px under the body and the tick
            # would die beneath the middle one when the player moves down.
            self.create_line(x, y, x + mx / mag * 17, y + my / mag * 17,
                             fill=T.mix(ARENA, T.ACCENT, 0.55), width=1.5,
                             tags="player_move")
            self.create_oval(x - 7, y - 7, x + 7, y + 7, fill=T.ACCENT,
                             outline="", tags="player_core")
            aim = snap.get("aim")
            if aim:
                ax, ay = pt(aim)
                self.create_line(x, y, ax, ay, fill=T.mix("#0E1217", T.ACCENT, 0.30),
                                 width=1, dash=(2, 3), tags="aim")
                self.create_oval(ax - 3, ay - 3, ax + 3, ay + 3,
                                 outline=T.mix("#0E1217", T.ACCENT, 0.55),
                                 tags="aim")
            # The readings go on top of the body: a filled body drawn after
            # them would hide the health ring inside its own halo.
            self._draw_player_detail(x, y, snap)

        if self.goal_alpha > 0.01:
            self.create_text(self.w / 2, 26, text="GOAL",
                             fill=T.mix("#0E1217", T.ACCENT, self.goal_alpha),
                             font=(MONO, 12, "bold"))

    def _enemy_percent(self, track, hp):
        """The % of a health bar: above it if it fits, else beside it.

        Placement is measured, never assumed: Tk scales the font with the
        display, so a fixed pixel guess put the number on the bar at 125%.
        Two enemies standing together get their numbers side by side rather
        than printed on top of each other.
        """
        text = "%d" % round(hp * 100)
        side_y = max((track[1] + track[3]) / 2.0, 5.0)
        item = self._enemy_number((track[0] + track[2]) / 2.0,
                                  track[1] - 2.0, text, "s")
        if self.bbox(item)[1] < 1.0:
            self.delete(item)
            item = self._enemy_number(track[2] + 3.0, side_y, text, "w")
            if self.bbox(item)[2] > self.w - 1.0:
                self.delete(item)
                item = self._enemy_number(track[0] - 3.0, side_y, text, "e")
        self._keep_inside(item)
        for _attempt in range(3):
            box = self.bbox(item)
            clash = next((b for b in self._number_boxes
                          if box[0] < b[2] and box[2] > b[0]
                          and box[1] < b[3] and box[3] > b[1]), None)
            if clash is None:
                break
            self.move(item, clash[2] + 2 - box[0], 0)
            self._keep_inside(item)
        self._number_boxes.append(self.bbox(item))
        return item

    def _enemy_number(self, x, y, text, anchor):
        return self.create_text(x, y, text=text, anchor=anchor,
                                fill=ENEMY_NUMBER, font=(MONO, 6),
                                tags="enemy_hp_number")

    def _keep_inside(self, item):
        """Move a text item fully into the canvas, never off the edge."""
        x1, y1, x2, y2 = self.bbox(item)
        dx = 0.0
        if x2 > self.w - 1.0:
            dx = self.w - 1.0 - x2
        if x1 + dx < 1.0:
            dx = 1.0 - x1
        dy = 0.0
        if y1 < 1.0:
            dy = 1.0 - y1
        if y2 + dy > self.h - 1.0:
            dy = self.h - 1.0 - y2
        if dx or dy:
            self.move(item, dx, dy)
        return item

    def _draw_player_detail(self, x: float, y: float, snap) -> None:
        """The player's own reading on the body: a health ring, super, pips.

        The situation card states the numbers; this says where they are on the
        field. A number the HUD served from its hold is drawn dashed and
        dimmed, so a held reading is never shown as the truth.
        """
        stale = snap.get("stale") or ()
        ring = CORE_R + 9.0
        hp = snap.get("hp")
        # Unknown is not zero: without a reading the field draws no gauge at
        # all, as the card shows a dash and not 0%. A held zero still shows
        # its track dashed, so a hold is not silenced by a zero-length arc.
        if hp is not None:
            held = "hp" in stale
            # The track is not a reading: it keeps its visible tone and only
            # the dash says held, or the empty half would fade away.
            self.create_oval(x - ring, y - ring, x + ring, y + ring,
                             outline=BAR_TRACK, width=2,
                             tags="player_hp_track", **held_style(held))
            if hp > 0.005:
                self.create_arc(x - ring, y - ring, x + ring, y + ring,
                                start=90, extent=-359.9 * min(1.0, hp),
                                style="arc",
                                outline=(held_tone(hp_tone(hp)) if held
                                         else hp_tone(hp)),
                                width=2, tags="player_hp",
                                **held_style(held))
        # The super is a halo over the top half, not a full ring: the pips
        # sit directly under the body, where a full ring would run through
        # them and read as three beads on one string.
        charge = snap.get("super")
        outer = ring + 4.0
        # The halo has a track like the health ring: an empty super is a
        # visible empty gauge and an unknown one draws nothing at all. The
        # track is not a reading, so held dashes it and keeps its tone.
        if charge is not None:
            held = "super" in stale
            self.create_arc(x - outer, y - outer, x + outer, y + outer,
                            start=180, extent=-180, style="arc",
                            outline=BAR_TRACK, width=1,
                            tags="player_super_track", **held_style(held))
            if charge > 0.005:
                self.create_arc(x - outer, y - outer, x + outer, y + outer,
                                start=180, extent=-180 * min(1.0, charge),
                                style="arc",
                                outline=(held_tone(T.INFO) if held else T.INFO),
                                width=1, tags="player_super",
                                **held_style(held))
        # The three readings the HUD holds are the three drawn here, so all
        # three say when they were served from a hold instead of a fresh read.
        held_ammo = "ammo" in stale
        for index, filled in enumerate(ammo_pips(snap.get("ammo"))):
            # Half-pixel centring: three 5 px pips on an 8 px pitch are 21 px
            # wide, and the body's centre is at 10.5, not 10.
            left = x - 10.5 + index * 8.0
            lit = held_tone(T.TEXT) if held_ammo else T.TEXT
            T.rounded(self, left, y + ring + 5.0, left + 5.0, y + ring + 8.0, 2,
                      fill=lit if filled else PIP_EMPTY, outline="",
                      tags="player_ammo")
        if held_ammo:
            # A held empty magazine shows the same three empty pips as a fresh
            # 0/3; the dashed rule under them is the hold, not the count.
            self.create_line(x - 10.5, y + ring + 12.0, x + 10.5,
                             y + ring + 12.0, fill=held_tone(T.TEXT), width=1,
                             dash=(2, 2), tags="player_ammo_held")

    def _idle_overlay(self):
        markart.draw(self, 46, self.w / 2 - 23, self.h / 2 - 52, color="#1C222B")
        self.create_text(self.w / 2, self.h / 2 + 8, text="No session yet",
                         fill=T.MUTED, font=(UI, 11, "bold"))
        self.create_text(self.w / 2, self.h / 2 + 30,
                         text="Press start and the sandbox plays here",
                         fill=T.DIM, font=(UI, 8))



class _OrphanImageTk:
    def call(self, *args, **kwargs):
        return ""



_ORPHAN_IMAGE_TK = _OrphanImageTk()



class CommandPill(tk.Canvas):
    def __init__(self, master, command):
        super().__init__(master, width=170, height=30, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: command())
        T.focusable(self, command, self._draw, radius=9)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        fill = T.SURFACE2 if self._hover else T.SURFACE
        T.rounded(self, 0.5, 0.5, 169.5, 29.5, 9, fill=fill, outline=T.LINE)
        T.icon(self, "search", 17, 15, size=14, color=T.MUTED, width=1.5)
        self.create_text(30, 15.5, text="Commands", anchor="w", fill=T.MUTED,
                         font=(UI, T.BODY))
        T.rounded(self, 118, 7, 163, 23, 5, fill=T.BG, outline=T.LINE)
        self.create_text(140, 15.5, text="Ctrl K", fill=T.DIM, font=(MONO, 7))
        T.draw_ring(self, 170, 30, 9)



class SessionCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        self._note_shown = True
        self._sub_shown = True
        self._live = False
        self._paused = False
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SESSION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED)
        self.badge.pack(side="right")

        row = self.row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(6, 0))
        self.state = T.label(row, "Ready", size=T.METRIC, weight="bold", fg=T.TEXT)
        self.state.pack(side="left", anchor="s")
        clock = tk.Frame(row, bg=T.SURFACE)
        clock.pack(side="right", anchor="s")
        self.clock = tk.Label(clock, text="0:00", bg=T.SURFACE, fg=T.TEXT,
                              font=(MONO, 15, "bold"), anchor="e")
        self.clock.pack(anchor="e")
        self.clock_note = tk.Label(clock, text="match clock", bg=T.SURFACE,
                                   fg=T.DIM, font=(UI, 7), anchor="e")
        self.clock_note.pack(anchor="e")

        self.sub = T.label(b, "", size=8, fg=T.MUTED)
        self.sub.pack(fill="x", pady=(2, 0))

        # A raised pick row on the session card: one clear fill step, no
        # outline, so it reads as an inset instead of a second box.
        mini_fill = T.RAISED
        card = self.mini_card = T.Panel(b, fill=mini_fill, border=None,
                                        radius=T.RADIUS_INSET, pad=4,
                                        bg=T.SURFACE, height=52)
        card.pack(fill="x", pady=(8, 0))
        inner = card.body
        avatar = tk.Canvas(inner, width=36, height=36, bg=mini_fill,
                           highlightthickness=0, bd=0)
        avatar.pack(side="left")
        T.rounded(avatar, 1, 1, 35, 35, 9, fill=T.ACCENT_TINT, outline="")
        markart.draw(avatar, 24, 6, 6, color=T.ACCENT)
        names = tk.Frame(inner, bg=mini_fill)
        names.pack(side="left", padx=(10, 0), fill="y")
        self.brawler = tk.Label(names, text="Bull", bg=mini_fill, fg=T.TEXT,
                                font=(UI, 11, "bold"), anchor="w")
        self.brawler.pack(anchor="w")
        self.playstyle = tk.Label(names, text="universal.pyla", bg=mini_fill,
                                  fg=T.DIM, font=(UI, 8), anchor="w")
        self.playstyle.pack(anchor="w")
        self._playstyle_shown = True
        inner.bind("<Configure>", self._fit_playstyle)
        goals = tk.Frame(inner, bg=mini_fill)
        goals.pack(side="right")
        self.goals = tk.Label(goals, text="0", bg=mini_fill, fg=T.TEXT,
                              font=(UI, 14, "bold"))
        self.goals.pack(side="left")
        tk.Label(goals, text="GOALS", bg=mini_fill, fg=T.DIM,
                 font=(UI, 7, "bold")).pack(side="left", padx=(5, 0))

        self.progress = tk.Canvas(b, height=4, bg=T.SURFACE, highlightthickness=0,
                                  bd=0)
        self.progress.pack(fill="x", pady=(4, 0))
        self.progress.bind("<Configure>", lambda e: self._draw_progress())
        self._progress = 0.0

        self.note = tk.Label(b, text="Sandbox \u00b7 no device attached, nothing reaches the game",
                             bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.note.pack(side="bottom", fill="x", pady=(5, 0))
        self.buttons = tk.Frame(b, bg=T.SURFACE)
        self.buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.start_btn = T.Button(self.buttons, "Start", app.start, width=116,
                                  height=30, icon_name="play", bg=T.SURFACE)
        self.start_btn.pack(side="left")
        self.pause_btn = T.Button(self.buttons, "Pause", app.toggle_pause,
                                  variant="ghost", width=86, height=30,
                                  icon_name="pause", bg=T.SURFACE)
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = T.Button(self.buttons, "Stop", app.stop, variant="ghost",
                                 width=100, height=30, icon_name="stop",
                                 bg=T.SURFACE)
        self.stop_btn.pack(side="left", padx=(8, 0))
        tk.Label(self.buttons, text="space", bg=T.SURFACE, fg=T.DIM,
                 font=(MONO, 7)).pack(side="right")
        tk.Label(self.buttons, text="start / stop", bg=T.SURFACE, fg=T.DIM,
                 font=(UI, 7)).pack(side="right", padx=(0, 4))
        self.bind("<Configure>", self._fit_note)

    def _fit_playstyle(self, event):
        """The file name goes before it is cut through the middle."""
        room = event.height - self.brawler.winfo_reqheight()
        want = room >= self.playstyle.winfo_reqheight() * 0.75
        if want == self._playstyle_shown:
            return
        self._playstyle_shown = want
        if want:
            self.playstyle.pack(anchor="w")
        else:
            self.playstyle.pack_forget()

    def _fit_note(self, event):
        """The note goes first, then the mode line: the buttons keep their edge."""
        body = event.height - 2 * self.pad
        need = (self.head.winfo_reqheight() + 6 + self.row.winfo_reqheight()
                + 2 + self.sub.winfo_reqheight() + 8
                + self.mini_card.winfo_reqheight() + 4
                + self.progress.winfo_reqheight() + 6
                + self.buttons.winfo_reqheight())
        want = body >= need + self.note.winfo_reqheight() + 5
        if want != self._note_shown:
            self._note_shown = want
            if want:
                self.note.pack(side="bottom", fill="x", pady=(5, 0),
                               before=self.buttons)
            else:
                self.note.pack_forget()
        want_sub = body >= need
        if want_sub != self._sub_shown:
            self._sub_shown = want_sub
            if want_sub:
                self.sub.pack(fill="x", pady=(2, 0), before=self.mini_card)
            else:
                self.sub.pack_forget()

    def set_mode(self, mode):
        self.sub.configure(text=fit("%s \u00b7 %s" % (mode.name, mode.win), 540, 8))

    def set_brawler(self, name):
        self.brawler.configure(text=name)

    def set_playstyle(self, label):
        self.playstyle.configure(text=fit(label, 240, 8))

    def set_clock(self, text, fraction):
        self.clock.configure(text=text)
        self._progress = max(0.0, min(1.0, fraction))
        self._draw_progress()

    def set_goals(self, goals):
        self.goals.configure(text=str(goals))

    def _draw_progress(self):
        cv = self.progress
        cv.delete("all")
        w = cv.winfo_width()
        if w <= 2:
            return
        T.rounded(cv, 0, 1, w, 5, 2, fill=T.SURFACE3, outline="")
        if self._progress > 0.01:
            T.rounded(cv, 0, 1, max(3, w * self._progress), 5, 2,
                      fill=T.ACCENT, outline="")

    def set_live(self, live: bool):
        self._live = bool(live)
        if not live:
            self._paused = False
        self.state.configure(text="Running" if live else "Ready")
        self.state.configure(fg=T.TEXT)
        self.badge.set("LIVE" if live else "IDLE",
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        self.start_btn.set_enabled(not live)
        self.stop_btn.set_enabled(live)
        self.pause_btn.set_enabled(live)
        if live:
            self.stop_btn.set_label("Stop", "stop")
        if not live:
            self.pause_btn.set_label("Pause", "pause")
        elif self._paused:
            # A tick must not relabel a held clock as running.
            self.set_paused(True)

    def set_result(self, result: str, ended: bool = False, pending: bool = False,
                   failed: bool = False):
        """A finished sandbox match leaves its result on the card.

        `open` with `ended` is a clock timeout with no decidable winner: the
        match is over, but it is not a loss. Without `ended` it is an early
        Stop and the card simply goes back to Ready. A failed engine owns the
        card just as it owns the top status: Retrying while a retry is queued,
        Failed when it is not.
        """
        if result not in ("win", "loss", "open"):
            result = "open"
        # One row per terminal state: (text, text colour, badge, badge tone,
        # badge fill, badge border). The buttons and the pending-next tail are
        # the same for all of them, so they are written once below.
        if failed:
            row = ("Retrying" if pending else "Failed",
                   T.ACCENT if pending else T.BAD,
                   "RETRY" if pending else "FAIL",
                   T.ACCENT if pending else T.BAD,
                   T.ACCENT_TINT if pending else T.mix(T.SURFACE, T.BAD, 0.10),
                   (T.mix(T.LINE, T.ACCENT, 0.4) if pending
                    else T.mix(T.LINE, T.BAD, 0.35)))
        elif result == "open" and not ended:
            # An early Stop returns to Ready; an engine failure with auto-next
            # on is a Retry, and the same Stop button cancels the wait.
            row = ("Retrying" if pending else "Ready",
                   T.ACCENT if pending else T.TEXT,
                   "RETRY" if pending else "IDLE",
                   T.ACCENT if pending else T.MUTED,
                   T.ACCENT_TINT if pending else T.SURFACE2,
                   T.mix(T.LINE, T.ACCENT, 0.4) if pending else T.LINE)
        elif result == "open":
            row = ("Open", T.MUTED, "OPEN", T.MUTED, T.SURFACE2, T.LINE)
        else:
            color = T.OK if result == "win" else T.BAD
            row = ("Won" if result == "win" else "Lost", color,
                   "WIN" if result == "win" else "LOSS", color,
                   T.mix(T.SURFACE, color, 0.10),
                   T.mix(T.LINE, color, 0.35))
        text, fg, badge, tone, fill, border = row
        self.state.configure(text=text, fg=fg)
        self.badge.set(badge, tone=tone, fill=fill, border=border)
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)
        self.pause_btn.set_label("Pause", "pause")
        self.set_pending_next(pending)

    def set_pending_next(self, pending: bool):
        """During the auto-next wait, Stop means cancel the next match."""
        if pending:
            self.stop_btn.set_enabled(True)
            self.stop_btn.set_label("Cancel", "stop")
        elif not self._live:
            self.stop_btn.set_enabled(False)
            self.stop_btn.set_label("Stop", "stop")

    def set_paused(self, paused: bool):
        """Pause is a state, not a second stop: the world holds its clock."""
        if not self._live:
            return
        self._paused = bool(paused)
        if paused:
            self.state.configure(text="Paused")
            self.badge.set("PAUSED", tone=T.ACCENT,
                           fill=T.ACCENT_TINT,
                           border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.pause_btn.set_label("Resume", "play")
        else:
            self.state.configure(text="Running")
            self.badge.set("LIVE", tone=T.OK,
                           fill=T.mix(T.SURFACE, T.OK, 0.10),
                           border=T.mix(T.LINE, T.OK, 0.35))
            self.pause_btn.set_label("Pause", "pause")



class SituationCard(T.Panel):
    def __init__(self, master, app):
        # Same inset as SessionCard beside it, so both eyebrows start on one line.
        super().__init__(master, pad=16)
        self.app = app
        self._footer_shown = True
        self._meters_shown = ()
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SITUATION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right")

        mid = self.mid = tk.Frame(b, bg=T.SURFACE)
        mid.pack(fill="x", pady=(4, 2))
        left = tk.Frame(mid, bg=T.SURFACE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text="OBJECTIVE", bg=T.SURFACE, fg=T.MUTED,
                 font=(UI, 8), anchor="w").pack(anchor="w", pady=(6, 0))
        self.big = tk.Label(left, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                            font=(UI, T.METRIC, "bold"), anchor="w")
        self.big.pack(anchor="w")
        self.big_note = tk.Label(left, text="waiting for a frame", bg=T.SURFACE,
                                 fg=T.DIM, font=(UI, 7), anchor="w")
        self.big_note.pack(anchor="w")
        self.radar = T.Radar(mid, size=76, bg=T.SURFACE)
        self.radar.pack(side="right", padx=(6, 0))

        self.meters = {}
        for key, label_text, color in (("objective", "Objective", T.ACCENT),
                                       ("threat", "Threat", T.BAD),
                                       ("health", "Health", T.OK),
                                       ("super", "Super", T.INFO)):
            meter = T.Meter(b, label_text, bg=T.SURFACE, color=color, height=4)
            meter.pack(fill="x", pady=(1, 0))
            self.meters[key] = meter
        self._meters_shown = tuple(self.meters)

        self.footer = tk.Label(b, text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0",
                               bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        self.bind("<Configure>", self._fit_footer)

    # What a short card gives up, in order. Health is the reading a player
    # acts on, so it outlives Threat and Super; Objective is the plan.
    METER_DROP = ("super", "threat")

    def _fit_footer(self, event):
        # The meters keep their full height: meters go before a scale loses
        # its name. Two pixels of slack let the bottom meter stay on a 100%
        # display, where the loss is invisible; anything more is a cut.
        body = event.height - 2 * self.pad
        meters = self.meters
        head = self.head.winfo_reqheight() + 6 + self.mid.winfo_reqheight()
        hidden = set()
        while len(hidden) < len(self.METER_DROP):
            total = head + sum(m.winfo_reqheight() + 1
                               for key, m in meters.items() if key not in hidden)
            if body >= total - 2:
                break
            hidden.add(self.METER_DROP[len(hidden)])
        shown = tuple(key for key in meters if key not in hidden)
        if shown != self._meters_shown:
            self._meters_shown = shown
            for meter in meters.values():
                meter.pack_forget()
            for key in shown:
                meters[key].pack(fill="x", pady=(1, 0))
        # The footer only returns when every meter and the footer fit.
        need = (head + sum(m.winfo_reqheight() + 1 for m in meters.values())
                + self.footer.winfo_reqheight() + 4)
        want = len(shown) == len(meters) and body >= need - 2
        if want == self._footer_shown:
            return
        self._footer_shown = want
        if want:
            self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        else:
            self.footer.pack_forget()

    def set_idle(self):
        self.badge.set("IDLE", tone=T.MUTED, fill=T.SURFACE2, border=T.LINE)
        self.big.configure(text="\u2014")
        self.big_note.configure(text="waiting for a frame")
        for meter in self.meters.values():
            meter.set(0.0, "\u2014")
            # A session that ended while a reading was held must not leave the
            # card looking held into the next idle.
            meter.val.configure(fg=T.TEXT)
        self.radar.set_state({})
        self.footer.configure(text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0")

    def update_from(self, msg):
        # The chip says which stage the bot is in, so its colour must mean that
        # and not "a session is running": green is a live match, copper is a
        # decided one, blue is the lobby, and nothing else is grey.
        stage = msg.get("stage")
        tone = STAGE_TONE.get(stage, T.MUTED)
        self.badge.set("Thinking" if stage == "match" else
                       (stage or "idle").title(), tone=tone,
                       fill=T.mix(T.SURFACE, tone, 0.10),
                       border=T.mix(T.LINE, tone, 0.35))
        urgency = msg.get("urgency")
        if urgency is not None:
            self.big.configure(text="%d%%" % round(urgency * 100))
        distance = msg.get("distance")
        self.big_note.configure(
            text="\u2014" if distance is None else "%.1f tiles to the objective" % distance)
        self.meters["objective"].set(urgency or 0.0,
                                     fmt_pct(urgency))
        threat = msg.get("threat") or 0.0
        self.meters["threat"].set(threat, fmt_pct(threat))
        self._update_readings(msg)
        self.radar.set_state({
            "live": True,
            "player": msg.get("player"),
            "enemies": [e[:2] for e in msg.get("enemies") or []],
            "teammates": msg.get("teammates") or [],
            "ball": msg.get("ball"),
            "objective": msg.get("objective"),
            "range": msg.get("range") or 300.0,
        })

    def _update_readings(self, msg):
        """The card's half of the reading: same numbers, same held state.

        The card dims the readings the field dashes: held is a state of the
        reading, not of one surface. An unreadable bar is unknown, not empty:
        the dash the field shows by drawing no ring, never a 0% as death.
        """
        held = msg.get("stale") or ()
        hp = msg.get("hp")
        self.meters["health"].set(hp or 0.0, fmt_pct(hp))
        self.meters["health"].val.configure(
            fg=T.MUTED if "hp" in held else T.TEXT)
        sup = msg.get("super")
        self.meters["super"].set(sup or 0.0, fmt_pct(sup))
        self.meters["super"].val.configure(
            fg=T.MUTED if "super" in held else T.TEXT)
        suffix = "  \u00b7  held: %s" % ", ".join(held) if held else ""
        self.footer.configure(text="Health %s  \u00b7  Ammo %s  \u00b7  Pressure %.1f%s"
                                   % (fmt_pct(hp), fmt_ammo(msg.get("ammo")),
                                      msg.get("pressure") or 0.0, suffix))



class LiveCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 10))
        T.label(self.head, "LIVE FIELD", size=7, weight="bold",
                fg=T.DIM).pack(side="left")
        self.hint = tk.Label(self.head, text="simulator", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7))
        self.hint.pack(side="right")
        self.badge = T.Pill(self.head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right", padx=(0, 8))
        # The field is 16:9 and the card is not: the key can sit under the
        # field (full width, one row less height) or beside it (full height,
        # one column less width). Which one leaves a bigger arena depends on
        # the card, so the card measures both and picks the winner.
        self.pitch = Pitch(b)
        self.legend = tk.Label(b, text=app.t("live.legend"), bg=T.SURFACE,
                               fg=T.DIM, font=(UI, 7), justify="left",
                               anchor="nw")
        self._legend_beside = None
        self._legend_font = tkfont.Font(font=self.legend.cget("font"))
        self._place_legend(False)
        b.bind("<Configure>", self._fit)

    def _key_metrics(self, width):
        """The key wrapped at this width: (widest line, height) in pixels."""
        lines, line = [], ""
        for word in self.legend.cget("text").split():
            trial = (line + " " + word).strip()
            if line and self._legend_font.measure(trial) > width - 4:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        return (max(self._legend_font.measure(part) for part in lines),
                len(lines) * self._legend_font.metrics("linespace") + 6)

    def _fit(self, event):
        """Give the key the side that leaves the bigger field."""
        if event.width <= 2 or event.height <= 2:
            return
        key_w = self._key_metrics(140)[0] + 10
        legend_h = self._key_metrics(event.width)[1]
        head = self.head.winfo_reqheight() + 10
        # The body loses a few pixels before pack hands the rest over.
        inside = 6
        bottom = Pitch.arena_size(event.width,
                                  event.height - head - legend_h - inside)
        beside = Pitch.arena_size(event.width - key_w,
                                  event.height - head - inside)
        self._place_legend(beside[0] * beside[1] > bottom[0] * bottom[1])

    def _place_legend(self, beside):
        if beside == self._legend_beside:
            if not beside:
                self.legend.configure(wraplength=max(120, self.body.winfo_width() - 4))
            return
        self._legend_beside = beside
        self.pitch.pack_forget()
        self.legend.pack_forget()
        if beside:
            self.legend.configure(wraplength=140)
            self.legend.pack(side="right", fill="y", padx=(10, 0))
            self.pitch.pack(side="left", fill="both", expand=True)
        else:
            self.legend.configure(wraplength=max(120, self.body.winfo_width() - 4))
            self.legend.pack(side="bottom", fill="x", pady=(6, 0))
            self.pitch.pack(fill="both", expand=True)

    def set_live(self, live: bool):
        # Same fill and border rule as the session chip, so the three chips on
        # the dashboard read as one family.
        self.badge.set("LIVE" if live else "IDLE", tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The frame rate lives on the stat card above, once and at one size.
        # This line says where the field comes from, which that card cannot.
        self.hint.configure(text=self.app.t("live.field" if live
                                           else "live.sandbox"))



class ModeMini(tk.Canvas):
    H = 36

    def __init__(self, master, app):
        super().__init__(master, bg=T.SURFACE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=7)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active: bool):
        self.mode = mode
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        if self.active:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.30))
        elif self._hover:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.SURFACE2,
                      outline=T.LINE)
        tile = T.ACCENT_TINT if self.active else T.SURFACE2
        T.rounded(self, 7, 8, 33, self.H - 8, 7, fill=tile, outline="")
        T.icon(self, T.OBJECTIVE_ICONS.get(self.mode.objective, "target"),
               20, self.H / 2, size=14, color=T.ACCENT if self.active else T.MUTED)
        name = fit(self.mode.name, w - 120, 9, "bold" if self.active else "normal")
        self.create_text(40, 13, text=name, anchor="w",
                         fill=T.TEXT if self.active else T.MUTED,
                         font=(UI, 9, "bold" if self.active else "normal"))
        self.create_text(40, 27, text="%s \u00b7 %s" % (self.mode.team.upper(),
                                                       self.mode.objective.upper()),
                         anchor="w", fill=T.DIM, font=(UI, 7))
        weight = float(self.mode.weights.get("objective", 1.0))
        bar_w = 42
        T.rounded(self, w - bar_w - 10, self.H - 16, w - 10, self.H - 12, 2,
                  fill=T.SURFACE3, outline="")
        T.rounded(self, w - bar_w - 10, self.H - 16,
                  w - 10 - bar_w * (1.0 - weight), self.H - 12, 2,
                  fill=T.ACCENT if self.active else T.MUTED, outline="")
        self.create_text(w - 10, 12, text="%.1f" % weight, anchor="e",
                         fill=T.MUTED, font=(MONO, 7))
        T.draw_ring(self, w, self.H, 7)



class WeightsStrip(tk.Canvas):
    """The mode's four drives as tiny bars: data the brain really reads."""

    def __init__(self, master):
        super().__init__(master, height=48, bg=T.SURFACE, highlightthickness=0, bd=0)
        self.weights = {}
        self.bind("<Configure>", lambda e: self._draw())

    def set_weights(self, weights):
        self.weights = dict(weights or {})
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or not self.weights:
            return
        items = (("objective", "OBJECTIVE", T.ACCENT), ("fight", "FIGHT", T.BAD),
                 ("defend", "DEFEND", T.OK), ("survive", "SURVIVE", T.INFO))
        cell_w = w / 2.0
        cell_h = 24.0
        for index, (key, text, color) in enumerate(items):
            x = (index % 2) * cell_w
            y = (index // 2) * cell_h
            value = max(0.0, min(1.0, float(self.weights.get(key, 0.0))))
            self.create_text(x, y, text=text, anchor="nw", fill=T.DIM,
                             font=(UI, 7, "bold"))
            self.create_text(x + cell_w - 14, y, text="%.2f" % value, anchor="ne",
                             fill=T.MUTED, font=(MONO, 7))
            bar = cell_w - 14
            T.rounded(self, x, y + 15, x + bar, y + 19, 2, fill=T.SURFACE3,
                      outline="")
            if value > 0.01:
                T.rounded(self, x, y + 15, x + max(2, bar * value), y + 19, 2,
                          fill=color, outline="")



class QueueCard(T.Panel):
    ROWS = 5

    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 8))
        T.label(self.head, "QUEUE", size=7, weight="bold",
                fg=T.DIM).pack(side="left")
        T.Button(self.head, "Edit", lambda: app.show_page("queue"),
                 variant="quiet", width=54, height=24, font_size=8,
                 bg=T.SURFACE).pack(side="right")

        self.minis = []
        for _ in range(self.ROWS):
            mini = ModeMini(b, app)
            mini.pack(fill="x")
            self.minis.append(mini)

        self.more = tk.Label(b, text="", bg=T.SURFACE, fg=T.ACCENT,
                             font=(UI, 7, "bold"), anchor="w", cursor="hand2")
        self.more.pack(side="bottom", fill="x", pady=(6, 0))
        self.more.bind("<Button-1>", lambda e: app.show_page("queue"))
        self._more_shown = True
        self._slots = self.ROWS

        self.detail = tk.Frame(b, bg=T.SURFACE)
        self.detail_name = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.TEXT,
                                    font=(UI, 9, "bold"), anchor="w")
        self.detail_name.pack(fill="x")
        self.detail_win = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=(UI, 7), anchor="w", justify="left",
                                   wraplength=290)
        self.detail_win.pack(fill="x", pady=(2, 0))
        self.weights = WeightsStrip(self.detail)
        self.weights.pack(fill="x", pady=(8, 0))
        self._detail_shown = False
        self.bind("<Configure>", self._fit_detail)

    def _fit_detail(self, event):
        """The note and the last modes only appear when they truly fit."""
        # event.height is the card's; the pack cavity is inside the padding.
        body_h = event.height - 2 * self.pad
        slots = (body_h - self.head.winfo_reqheight() - 8) // ModeMini.H
        slots = max(1, min(self.ROWS, int(slots)))
        if slots != self._slots:
            self._slots = slots
            for mini in self.minis:
                mini.pack_forget()
            for mini in self.minis[:slots]:
                mini.pack(fill="x")
        room = body_h - self.head.winfo_reqheight() - 8 - slots * ModeMini.H
        want_more = room >= self.more.winfo_reqheight() + 6
        if want_more != self._more_shown:
            self._more_shown = want_more
            if want_more:
                self.more.pack(side="bottom", fill="x", pady=(6, 0))
            else:
                self.more.pack_forget()
        # The note needs its real, font-scaled height: the four bars cannot
        # be cut in half by a threshold that assumes 100%.
        more_room = self.more.winfo_reqheight() + 6 if want_more else 0
        want = (room - more_room >= self.detail.winfo_reqheight() + 8
                and self.detail.winfo_reqheight() > 1)
        if want and not self._detail_shown:
            self.detail.pack(side="bottom", fill="x", pady=(8, 0))
            self._detail_shown = True
        elif not want and self._detail_shown:
            self.detail.pack_forget()
            self._detail_shown = False

    def refresh(self):
        active = get(self.app.mode_id)
        order = [active] + [m for m in MODES.values() if m.id != active.id]
        for mini, mode in zip(self.minis, order[:self.ROWS], strict=False):
            mini.set_mode(mode, mode.id == active.id)
        self.detail_name.configure(text=active.name)
        self.detail_win.configure(text=active.win)
        self.weights.set_weights(active.weights)
        rest = len(MODES) - self.ROWS
        self.more.configure(text="+%d more modes  \u2192" % max(0, rest))



class ModeRow(tk.Canvas):
    H = 52

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=9)

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None and not self.active:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active):
        self.mode = mode
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        if self.active:
            T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.35))
            T.rounded(self, 0, 14, 2.5, h - 14, 1.2, fill=T.ACCENT, outline="")
        elif self._hover:
            T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=T.SURFACE, outline=T.LINE)
        T.rounded(self, 12, 12, 40, h - 12, 8,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, T.OBJECTIVE_ICONS.get(self.mode.objective, "target"),
               26, h / 2, size=16, color=T.ACCENT if self.active else T.MUTED)
        self.create_text(50, 18, text=self.mode.name, anchor="w",
                         fill=T.TEXT, font=(UI, 10, "bold"))
        self.create_text(50, 35, text=fit(self.mode.win, w - 190, 7), anchor="w",
                         fill=T.MUTED, font=(UI, 7))
        self.create_text(w - 14, 15, text=self.mode.team, anchor="e",
                         fill=T.MUTED, font=(MONO, 8))
        weight = float(self.mode.weights.get("objective", 1.0))
        bar_w = 54
        T.rounded(self, w - bar_w - 14, 27, w - 14, 31, 2, fill=T.SURFACE3,
                  outline="")
        T.rounded(self, w - bar_w - 14, 27, w - 14 - bar_w * (1.0 - weight), 31,
                  2, fill=T.ACCENT if self.active else T.MUTED, outline="")
        self.create_text(w - 14, 40, text="objective %.1f" % weight, anchor="e",
                         fill=T.DIM, font=(MONO, 7))
        T.draw_ring(self, w, h, 9)



class PlaystyleRow(tk.Canvas):
    H = 78

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self.active = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=11)

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _event=None):
        if self.entry is not None and not self.active:
            self.app.set_playstyle(self.entry["path"])

    def set_entry(self, entry, active):
        self.entry = entry
        self.active = active
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        T.rounded(self, 1, 1, w - 1, h - 1, 12,
                  fill=T.SURFACE if (self.active or self._hover) else T.BG,
                  outline=T.mix(T.LINE, T.ACCENT, 0.35) if self.active
                  else (T.LINE if self._hover else T.LINE_SOFT))
        T.rounded(self, 14, 16, 56, h - 16, 10,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, "playstyle", 35, h / 2, size=22,
               color=T.ACCENT if self.active else T.MUTED)
        entry = self.entry
        self.create_text(70, 20, text=entry["name"], anchor="w", fill=T.TEXT,
                         font=(UI, 11, "bold"))
        self.create_text(70, 40, text=fit(entry["description"] or "No description.",
                                          w - 210, 8), anchor="w", fill=T.MUTED,
                         font=(UI, 8))
        meta = "%s%s  \u00b7  %s" % (entry["author"], "  \u00b7  " + entry["date"]
                                      if entry["date"] else "", fmt_size(entry["size"]))
        self.create_text(70, 58, text=meta, anchor="w", fill=T.DIM,
                         font=(MONO, 7))
        if self.active:
            T.rounded(self, w - 86, 18, w - 14, 36, 9, fill=T.mix(T.SURFACE, T.OK, 0.12),
                      outline=T.mix(T.LINE, T.OK, 0.35))
            self.create_text(w - 50, 27, text="ACTIVE", fill=T.OK,
                             font=(UI, 7, "bold"))
        else:
            self.create_text(w - 16, h / 2, text="use", anchor="e", fill=T.DIM,
                             font=(UI, 8))
        T.draw_ring(self, w, h, 11)



class HistoryRow(tk.Canvas):
    """One recorded session. It opens the file it stands for.

    A row is a record, so it is not a control with nothing to do: it is the
    only way to reach the JSONL that session wrote, and Space opens it the
    way a double click would.
    """

    H = 54

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._open)
        T.focusable(self, self._open, self._draw, radius=10)

    def _open(self, _event=None):
        if self.entry is not None:
            self.app.open_session(self.entry.get("path"))

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def set_entry(self, entry):
        self.entry = entry
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        T.rounded(self, 1, 1, w - 1, h - 1, 10,
                  fill=T.mix(T.SURFACE, T.SURFACE2, 0.5 if self._hover else 0.0),
                  outline=T.mix(T.LINE_SOFT, T.LINE, 0.6 if self._hover else 0.0))
        self.create_text(14, 18, text=self.entry["day"], anchor="w", fill=T.DIM,
                         font=(UI, T.EYEBROW, "bold"))
        self.create_text(14, 35, text=self.entry["time"], anchor="w", fill=T.MUTED,
                         font=(MONO, T.SMALL))
        self.create_text(84, 19, text=self.entry["mode"], anchor="w", fill=T.TEXT,
                         font=(UI, 10, "bold"))
        self.create_text(84, 36, text="%s frames  \u00b7  %s" %
                         (fmt_count(self.entry["frames"]), fmt_size(self.entry["size"])),
                         anchor="w", fill=T.DIM, font=(MONO, 7))
        self.create_text(w - 90, 19, text=fmt_duration(self.entry["seconds"]),
                         anchor="e", fill=T.TEXT, font=(MONO, 9))
        T.draw_ring(self, w, h, 9)
        self.create_text(w - 16, 19, text="REC", anchor="e", fill=T.DIM,
                         font=(UI, 7, "bold"))
        T.rounded(self, w - 90, 32, w - 16, 36, 2, fill=T.SURFACE3, outline="")
        share = min(1.0, self.entry["seconds"] / 210.0)
        if share > 0.01:
            T.rounded(self, w - 90, 32, w - 90 + 74 * share, 36, 2, fill=T.ACCENT,
                      outline="")



class SettingRow(tk.Frame):
    def __init__(self, master, label_text, value=""):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=6)
        self.left = tk.Frame(self, bg=T.SURFACE)
        self.left.pack(side="left", fill="x", expand=True)
        T.label(self.left, label_text, size=9, fg=T.TEXT).pack(anchor="w")
        self.value = T.label(self.left, value, size=7, fg=T.DIM)
        self.value.pack(anchor="w")
        self.control = None

    def attach(self, control):
        """Pack the control before the labels, or the expanding half eats it."""
        control.pack(side="right", before=self.left)
        self.control = control
        return control

    def set(self, value):
        self.value.configure(text=value)



class CommandPalette(tk.Frame):
    """A real Ctrl+K: every page, the session, and every mode by name."""

    def __init__(self, app):
        # Square on purpose: Tk cannot make a widget's corners transparent,
        # and a rounded sheet left dark notches over the Home backdrop.
        super().__init__(app, bg=T.SURFACE, highlightthickness=1,
                         highlightbackground=T.EDGE)
        self.app = app
        self.commands = []
        self.visible_rows = []
        self.selected = 0

        # The sheet catches the cards' light along its top edge.
        tk.Frame(self, bg=T.mix(T.EDGE, T.TEXT, 0.10), height=1).pack(fill="x")
        head = tk.Frame(self, bg=T.SURFACE, height=52)
        head.pack(fill="x")
        head.pack_propagate(False)
        search = tk.Canvas(head, width=18, height=18, bg=T.SURFACE,
                           highlightthickness=0)
        search.pack(side="left", padx=(18, 0))
        T.icon(search, "search", 9, 9, size=15, color=T.MUTED)
        self.entry = tk.Entry(head, bg=T.SURFACE, fg=T.TEXT,
                              insertbackground=T.ACCENT,
                              selectbackground=T.SURFACE3,
                              selectforeground=T.TEXT,
                              relief="flat", bd=0, highlightthickness=0,
                              font=(UI, 11))
        self.entry.pack(side="left", fill="both", expand=True, padx=(10, 14), pady=12)
        self.entry.bind("<KeyRelease>", self._refresh)
        self._bind_keys(self.entry)
        T.divider(self).pack(fill="x")

        self.list = tk.Frame(self, bg=T.SURFACE)
        self.list.pack(fill="both", expand=True, pady=6)
        self._bind_keys(self)
        self._bind_keys(self.list)
        self.hint = tk.Label(self, text="Type to filter  \u00b7  \u2191\u2193 to move  \u00b7  "
                                        "Enter to run  \u00b7  Esc to close",
                             bg=T.SURFACE, fg=T.DIM, font=(UI, T.EYEBROW),
                             anchor="w")
        self.hint.pack(fill="x", padx=16, pady=(0, 10))

    def build_commands(self):
        app = self.app
        self._query = None
        commands = [
            ("Start session", "SESSION", app.start),
            ("Stop session", "SESSION", app.stop),
            ("Open Dashboard", "PAGE", lambda: app.show_page("dashboard")),
            ("Open Queue", "PAGE", lambda: app.show_page("queue")),
            ("Open Brawlers", "PAGE", lambda: app.show_page("brawlers")),
            ("Auto pick on", "BRAWLER", lambda: app.set_autopick(True)),
            ("Auto pick off", "BRAWLER", lambda: app.set_autopick(False)),
            ("Open Playstyles", "PAGE", lambda: app.show_page("playstyles")),
            ("Open History", "PAGE", lambda: app.show_page("history")),
            ("Open Profile", "PAGE", lambda: app.show_page("profile")),
            ("Open Logs", "PAGE", lambda: app.show_page("logs")),
            ("Open Settings", "PAGE", lambda: app.show_page("settings")),
            ("Open the logs folder", "ACTION", app.open_logs),
            ("Open the data folder", "ACTION", app.open_data),
            ("Reload playstyles", "ACTION", app.reload_playstyles),
            ("Open the GitHub page", "ACTION", app.open_repo),
        ]
        for mode in MODES.values():
            commands.append(("Play %s" % mode.name, "MODE",
                             lambda m=mode.id: app.set_mode(m)))
        self.commands = commands
        return commands

    def _escape(self, _event=None):
        self.app.close_palette()
        return "break"

    def _bind_keys(self, widget):
        """The palette's keys, on every part of it a click can land on.

        A binding on the entry alone dies the moment focus leaves it: a click
        on a row, or the window taking focus back, left the arrows and Esc
        doing nothing until the entry was clicked again.
        """
        widget.bind("<Return>", self._run_selected)
        widget.bind("<Up>", lambda e: self._move(-1))
        widget.bind("<Down>", lambda e: self._move(1))
        widget.bind("<Tab>", lambda e: self._move(1))
        widget.bind("<Shift-Tab>", lambda e: self._move(-1))
        widget.bind("<Escape>", self._escape)
        return widget

    def open(self):
        self.build_commands()
        self.entry.delete(0, "end")
        self._query = None
        self.selected = 0          # the first row, not last time's row
        self._refresh()
        self.place(relx=0.5, rely=0.12, anchor="n", width=560, height=410)
        self.lift()
        self.entry.focus_set()
        self.app.palette_open = True

    def close(self):
        self.place_forget()
        self.app.palette_open = False
        self.app.focus_set()

    def _refresh(self, _event=None):
        query = self.entry.get().strip().lower()
        if query != getattr(self, "_query", None):
            self._query = query
            self.selected = 0
        for row in self.visible_rows:
            row.destroy()
        self.visible_rows = []
        matches = [c for c in self.commands if query in c[0].lower()
                   or query in c[1].lower()]
        if not matches:
            matches = [("No command matches that", "", lambda: None)]
        self.selected = min(self.selected, min(len(matches), 8) - 1)
        self.selected = max(0, self.selected)
        for index, (label, hint, run) in enumerate(matches[:8]):
            self.visible_rows.append(self._row(index, label, hint, run))

    def _row(self, index, label, hint, run):
        selected = index == self.selected
        row = tk.Frame(self.list, bg=T.SURFACE2 if selected else T.SURFACE,
                       height=36, cursor="hand2")
        row.pack(fill="x", padx=8, pady=1)
        row.pack_propagate(False)
        if selected:
            tk.Frame(row, bg=T.ACCENT, width=2).pack(side="left", fill="y")
        text = tk.Label(row, text=label, bg=row.cget("bg"), fg=T.TEXT,
                        font=(UI, T.BODY), anchor="w")
        text.pack(side="left", padx=(12, 0))
        tag = tk.Label(row, text=hint, bg=row.cget("bg"), fg=T.DIM,
                       font=(MONO, T.EYEBROW), anchor="e")
        tag.pack(side="right", padx=12)
        for widget in (row, text, tag):
            widget.bind("<Button-1>", lambda e, r=run: self._run(r))
            self._bind_keys(widget)
        return row

    def _move(self, step):
        count = max(1, len(self.visible_rows))
        self.selected = (self.selected + step) % count
        self._refresh()
        return "break"

    def _run_selected(self, _event=None):
        if self.visible_rows:
            self._run(self._visible_run(self.selected))
        return "break"

    def _visible_run(self, index):
        query = self.entry.get().strip().lower()
        matches = [c for c in self.commands if query in c[0].lower()
                   or query in c[1].lower()] or [("", "", lambda: None)]
        return matches[index][2]

    def _run(self, run):
        self.close()
        run()



class HomeBackdrop(tk.Canvas):
    """The stage behind Home: a deep gradient, a faint grid and two soft lights.

    The whole scene is static on purpose. Moving two 500 px ovals invalidated
    a huge part of the canvas every frame; the hero, button and sheen carry
    the motion instead, and the page stays smooth on a laptop.
    """

    def __init__(self, master):
        super().__init__(master, bg=T.BG, highlightthickness=0, bd=0)
        self._resize_job = None
        self.bind("<Configure>", self._resize)

    def _resize(self, event):
        if event.width < 120 or event.height < 120:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.after(90, self._build)

    def _build(self):
        self._resize_job = None
        if not self.winfo_exists():
            return
        self.delete("all")
        w, h = max(2, self.winfo_width()), max(2, self.winfo_height())
        # Vertical wash: near-black at the edges, a little blue in the middle.
        for y in range(0, h, 4):
            t = y / float(max(1, h))
            wash = T.mix(T.BG, "#0D1420", 0.55 * (1.0 - abs(t - 0.42)))
            self.create_rectangle(0, y, w, y + 4, fill=wash, outline="")
        grid = T.mix(T.BG, T.LINE, 0.32)
        for x in range(0, w, 64):
            self.create_line(x, 0, x, h, fill=grid)
        for y in range(0, h, 64):
            self.create_line(0, y, w, y, fill=grid)
        spread = (HOME_STAGE_W + HOME_GAP) / 2.0
        self._add_glow(w / 2.0 - spread, h * 0.30, min(w, h) * 0.52, T.ACCENT)
        self._add_glow(w / 2.0 + spread, h * 0.76, min(w, h) * 0.44, T.INFO)
        for i in range(16):
            x = (i * 137.0 + 41.0) % max(1, w)
            y = (i * 83.0 + 19.0) % max(1, h)
            color = T.ACCENT if i % 3 == 0 else (T.INFO if i % 4 == 0 else T.TEXT)
            color = T.mix(T.BG, color, 0.28)
            self.create_oval(x - 1, y - 1, x + 1, y + 1, fill=color, outline="")

    def _add_glow(self, cx, cy, radius, color):
        rings = 24
        for i in range(rings):
            t = (i + 1) / float(rings)
            r = radius * (1.0 - 0.76 * t)
            wash = T.mix(T.BG, color, 0.025 + 0.095 * t)
            self.create_oval(cx - r, cy - r, cx + r, cy + r,
                             fill=wash, outline="")



class HeroStage(tk.Canvas):
    """Animated mark and wordmark: the one piece of theatre in the app."""

    def __init__(self, master, app):
        super().__init__(master, width=HOME_STAGE_W, height=158,
                         bg=T.SURFACE, highlightthickness=0, bd=0)
        self.app = app
        self.phase = 0.0
        self.live = False
        self._job = None
        self._stage_w = 0
        self._halos = []
        self._dots = []
        self._letters = []
        self._arc_main = None
        self._arc_echo = None
        self._mark_y = 50.0
        self.bind("<Destroy>", self._stop, add="+")
        self.bind("<Unmap>", self.pause, add="+")
        self.bind("<Map>", self.resume, add="+")
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()
        if self.app.animations:
            self._job = self.after(50, self._loop)

    def set_live(self, live):
        self.live = bool(live)

    def _loop(self):
        try:
            if not self.winfo_exists():
                return
            if not self.winfo_ismapped():
                self._job = self.after(250, self._loop)
                return
            self.phase += 0.045 if self.live else 0.020
            self._draw()
            self._job = self.after(50, self._loop)
        except tk.TclError:
            self._job = None

    def _stop(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def pause(self, _event=None):
        self._stop()

    def resume(self, _event=None):
        if self.app.animations and self._job is None and self.winfo_exists():
            self._job = self.after(50, self._loop)

    def _build_stage(self):
        """Create the scene once; the loop only changes coords and colours."""
        w = max(HOME_STAGE_W, self.winfo_width() or HOME_STAGE_W)
        if w == self._stage_w and self._halos:
            return
        self.delete("all")
        self._stage_w = w
        cx = w / 2.0
        cy = 50 + math.sin(self.phase * 1.7) * 2.0
        # Opaque washes stack: the widest, faintest one goes first, so every
        # ring is painted over and the core is the brightest layer. Painted
        # the other way round, a single flat disc hides the whole gradient.
        self._halos = []
        self._halo_base = []
        for i in range(6, -1, -1):
            radius = 38 + i * 6
            wash = T.mix(T.SURFACE, T.ACCENT, 0.035 + (6 - i) * 0.010)
            item = self.create_oval(cx - radius, cy - radius,
                                    cx + radius, cy + radius,
                                    fill=wash, outline="")
            self._halos.append(item)
            self._halo_base.append(radius)
        # A pool of light under the crest: the stage is lit from above, and
        # a floating mark with no contact reads as a sticker on the card.
        # Large and faint first for the same reason as the halos, and warm
        # enough (0.16 at the core) to sit above the halo's own 0.095.
        for width, height, warmth in ((150, 12, 0.10), (104, 8, 0.13),
                                      (60, 6, 0.16)):
            self.create_oval(cx - width / 2.0, cy + 24 - height / 2.0,
                             cx + width / 2.0, cy + 24 + height / 2.0,
                             fill=T.mix(T.SURFACE, T.ACCENT, warmth),
                             outline="", tags="pool")
        self._arc_main = self.create_arc(
            cx - 44, cy - 44, cx + 44, cy + 44,
            start=(self.phase * 52) % 360, extent=104, style="arc",
            outline=T.mix(T.SURFACE, T.ACCENT, 0.60), width=2)
        self._arc_echo = self.create_arc(
            cx - 44, cy - 44, cx + 44, cy + 44,
            start=(self.phase * 52 + 180) % 360, extent=58, style="arc",
            outline=T.mix(T.SURFACE, T.INFO, 0.42), width=1)
        self._dots = []
        for i in range(3):
            color = T.ACCENT_HI if i == 0 else T.mix(T.SURFACE, T.INFO, 0.65)
            self._dots.append(self.create_oval(0, 0, 0, 0, fill=color, outline=""))
        before = set(self.find_all())
        markart.draw(self, 52, cx - 26, cy - 26, color=T.ACCENT)
        for item in self.find_all():
            if item not in before:
                self.addtag_withtag("mark", item)
        self._mark_y = cy
        size = 30
        letters = "VANTA"
        widths = [T.measure(ch, size, "bold") for ch in letters]
        x = cx - sum(widths) / 2.0
        y = 108
        self._letters = []
        for ch, width in zip(letters, widths, strict=True):
            self.create_text(x + 1, y + 2, text=ch, anchor="nw", fill="#05070A",
                             font=(UI, size, "bold"))
            self._letters.append(self.create_text(
                x, y, text=ch, anchor="nw", fill=T.TEXT,
                font=(UI, size, "bold")))
            x += width
        self.create_text(w - 8, 10, text="v%s" % __version__, anchor="ne",
                         fill=T.DIM, font=(MONO, 7))

    def _draw(self):
        self._build_stage()
        w = self._stage_w
        cx = w / 2.0
        cy = 50 + math.sin(self.phase * 1.7) * 2.0
        pulse = 0.5 + 0.5 * math.sin(self.phase * 1.6)
        for item, base in zip(self._halos, self._halo_base, strict=True):
            radius = base + pulse * 5
            self.coords(item, cx - radius, cy - radius,
                        cx + radius, cy + radius)
        self.coords(self._arc_main, cx - 44, cy - 44, cx + 44, cy + 44)
        self.coords(self._arc_echo, cx - 44, cy - 44, cx + 44, cy + 44)
        self.itemconfigure(self._arc_main, start=(self.phase * 52) % 360)
        self.itemconfigure(self._arc_echo,
                           start=(self.phase * 52 + 180) % 360)
        for i, item in enumerate(self._dots):
            angle = self.phase * 1.1 + i * math.tau / 3.0
            px = cx + math.cos(angle) * 46
            py = cy + math.sin(angle) * 46
            self.coords(item, px - 1.6, py - 1.6, px + 1.6, py + 1.6)
        dy = cy - self._mark_y
        if abs(dy) > 0.001:
            self.move("mark", 0, dy)
            self.move("pool", 0, dy)
            self._mark_y = cy
        for i, item in enumerate(self._letters):
            t = 0.5 + 0.5 * math.sin(self.phase * 1.15 - i * 0.58)
            self.itemconfigure(item,
                               fill=T.mix(T.TEXT, T.ACCENT, 0.16 + 0.44 * t))



class TitleRule(tk.Canvas):
    """The short copper underline that redraws itself on every page change."""

    def __init__(self, master, app):
        super().__init__(master, width=1, height=2, bg=T.BG,
                         highlightthickness=0, bd=0)
        self.app = app
        self._shown = 0.0
        self._target = 0.0
        self._job = None
        self._draw()

    def set_target(self, width, animate=True):
        self._target = max(1.0, float(width))
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        # Fix the widget width once: changing it every frame relayouts the
        # whole top bar for a 2 px line.
        self.configure(width=int(self._target))
        if not animate:
            self._shown = self._target
            self._draw()
            return
        self._shown = 1.0
        self._step()

    def _step(self):
        try:
            if not self.winfo_exists():
                return
            self._shown += (self._target - self._shown) * 0.28
            if abs(self._target - self._shown) < 1.0:
                self._shown = self._target
            self._draw()
            if self._shown < self._target - 0.5:
                self._job = self.after(16, self._step)
            else:
                self._job = None
        except tk.TclError:
            self._job = None

    def _draw(self):
        self.delete("all")
        width = int(max(1, self._shown))
        steps = 14
        for i in range(steps):
            t = i / float(steps - 1)
            x0 = width * i / steps
            x1 = width * (i + 1) / steps + 0.6
            self.create_line(x0, 1.5, x1, 1.5,
                             fill=T.mix(T.ACCENT, T.mix(T.BG, T.ACCENT, 0.55), t),
                             width=2)



class SheenBar(tk.Canvas):
    """A two-pixel catch of light that travels across the top of the window."""

    def __init__(self, master, app):
        super().__init__(master, height=2, bg=T.BG, highlightthickness=0, bd=0)
        self.app = app
        self._phase = 0.0
        self._job = None
        self._light = None
        self._span = 1
        self.bind("<Configure>", self._build)
        self.bind("<Destroy>", self._stop, add="+")
        self.bind("<Unmap>", self._stop, add="+")
        self.bind("<Map>", self._resume, add="+")
        self._build()
        if self.app.animations:
            self._job = self.after(80, self._loop)

    def _build(self, _event=None):
        try:
            w = max(2, self.winfo_width())
        except tk.TclError:
            return
        self._span = w
        self.delete("all")
        steps = 64
        for i in range(steps):
            t = i / float(steps - 1)
            color = T.mix(T.mix(T.BG, T.ACCENT, 0.28),
                          T.mix(T.BG, T.INFO, 0.18), t)
            x0 = w * i / steps
            x1 = w * (i + 1) / steps + 0.8
            self.create_line(x0, 1, x1, 1, fill=color)
        self._light = self.create_line(0, 1, 0, 1, fill=T.ACCENT_HI, width=2)

    def _loop(self):
        try:
            if not self.winfo_exists() or self._light is None:
                return
            if self.winfo_toplevel().state() == "iconic":
                self._job = self.after(500, self._loop)
                return
            self._phase = (self._phase + 0.014) % 1.0
            x = self._phase * (self._span + 180) - 90
            self.coords(self._light, x - 72, 1, x + 72, 1)
            self._job = self.after(80, self._loop)
        except tk.TclError:
            self._job = None

    def _resume(self, _event=None):
        if (self.app.animations and self._job is None
                and self.winfo_exists() and self.winfo_ismapped()):
            self._job = self.after(80, self._loop)

    def _stop(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None



class BrawlerCard(tk.Canvas):
    """One roster cell: role tint, name, match and the pin mark."""

    def __init__(self, master, brawler, app):
        super().__init__(master, width=118, height=58, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.brawler = brawler
        self.app = app
        self.match = 0
        self.learned = 0
        self.reasons = ()
        self.best = False
        self.form = False
        self._hover = False
        self._hover_amt = 0.0
        self._hover_job = None
        self._photo = None
        self._photo_loaded = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Destroy>", self._stop_hover, add="+")
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=9)

    def _click(self, _event=None):
        self.app.set_pinned(self.brawler.id)

    def _enter(self, _event):
        self._hover = True
        self._glide_hover()

    def _leave(self, _event):
        self._hover = False
        self._glide_hover()

    def load_photo(self):
        """Decode the roster face on first show, not while Home starts."""
        if self._photo_loaded:
            return
        self._photo_loaded = True
        self._photo = self.app.portrait(self.brawler.id, 34)
        self._draw()

    def _glide_hover(self):
        # A fast pass over the grid used to leave several 16 ms loops alive.
        self._stop_hover()
        target = 1.0 if self._hover else 0.0
        if not self.app.animations:
            self._hover_amt = target
            self._draw()
            return
        self._hover_amt += (target - self._hover_amt) * 0.38
        if abs(target - self._hover_amt) < 0.02:
            self._hover_amt = target
        self._draw()
        if self.winfo_exists() and self._hover_amt != target:
            self._hover_job = self.after(16, self._glide_hover)

    def _stop_hover(self, _event=None):
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except tk.TclError:
                pass
            self._hover_job = None

    def set_match(self, match, best=False, form=False, learned=0, reasons=()):
        self.match = int(match)
        self.best = bool(best)
        self.form = bool(form)
        self.learned = int(learned or 0)
        self.reasons = tuple(reasons or ())
        self._draw()

    def _draw(self):
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        self.delete("all")
        pick = self.app.pick
        current = pick.id == self.brawler.id
        pinned = current and pick.pinned
        role = self.brawler.role
        color = ROLE_COLOR[role]
        hover = self._hover_amt
        fill = T.mix(T.SURFACE, T.SURFACE2, hover)
        if current:
            fill = T.mix(T.SURFACE, color, 0.13)
        # The grid has to read as a grid: a cell carries a quiet contour at
        # rest and only switches colour when it holds a state (the pick, the
        # hover).
        if current:
            border = color
        elif hover > 0.02:
            border = T.mix(T.EDGE, color, 0.42 * hover)
        else:
            border = T.EDGE
        # Three states, three marks, and none of them is colour alone: the
        # pinned pick gets the star, a manual pick a dashed frame inside the
        # solid one, and an auto pick the plain solid frame.
        shape = {"fill": fill, "outline": border}
        if current and not pick.pinned and pick.manual:
            shape["dash"] = (3, 2)
        T.rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 10, **shape)
        tile_border = T.ACCENT if pinned else T.mix(T.LINE, color, 0.35)
        # The tile shrinks with a short row: at 200% DPI six rows are 37 px,
        # and a fixed 38 px tile would be cut by the card's edge.
        tile = min(19.0, (h - 4.0) / 2.0)
        T.rounded(self, 5, h / 2 - tile, 41, h / 2 + tile, 10,
                  fill=T.mix(T.SURFACE2, color, 0.18 + 0.06 * hover),
                  outline=tile_border)
        if self._photo is not None:
            self.create_image(23, h / 2, image=self._photo, tags="portrait")
        else:
            # The asset is missing: the initials are drawn, never a hole.
            self.create_text(23, h / 2, text=self.brawler.initials, fill=color,
                             font=(UI, 11, "bold"), tags="initials")
        name_w = w - 82
        name_size = 9 if T.measure(self.brawler.name, 9, "bold") <= name_w else 8
        self.create_text(46, h / 2 - 12,
                         text=fit(self.brawler.name, name_w, name_size, "bold"),
                         anchor="w", fill=T.TEXT,
                         font=(UI, name_size, "bold"))
        self.create_text(w - 11, h / 2 - 12,
                         text=("%d%%" % self.match) if self.match else "\u2014",
                         anchor="e",
                         fill=T.ACCENT if self.best else (T.OK if self.form else T.MUTED),
                         font=(MONO, 7, "bold"))
        # Why this brawler fits the mode: the same line, in the same place,
        # on every card, so the grid can be read down a column as well as
        # across a row. The role is on the hero above; this is the reason.
        if self.reasons:
            why = local_reasons(self.app, self.reasons).replace("  \u00b7  ",
                                                                " \u00b7 ")
        else:
            why = local_role(self.app, role)
        self.create_text(46, h / 2 + 3, text=fit(why, w - 112, T.EYEBROW),
                         anchor="w", fill=T.MUTED, font=(UI, T.EYEBROW))
        if self.learned:
            # The coach's edge, under the match: a percentage it won or lost
            # by, not a second bar beside the one the bar already draws.
            self.create_text(w - 11, h / 2 - 2, text="%+d%%" % self.learned,
                             anchor="e", fill=T.OK,
                             font=(MONO, T.EYEBROW, "bold"))
        bar_w = 42
        x0 = w - 11 - bar_w
        T.rounded(self, x0, h / 2 + 12, w - 11, h / 2 + 16, 2,
                  fill=T.SURFACE3, outline="")
        if self.match:
            T.rounded(self, x0, h / 2 + 12, x0 + bar_w * self.match / 100.0,
                      h / 2 + 16, 2, fill=color, outline="")
        if pinned:
            # A single star on the corner of the portrait: with the faces in
            # place, a word would cover the brawler it is describing.
            self.create_oval(30, 3, 44, 17, fill=T.ACCENT,
                             outline=T.SURFACE, width=1.5, tags="pin")
            before = set(self.find_all())
            T.icon(self, "star", 37, 10, size=7, color=T.ACCENT_INK,
                   width=1.2)
            for item in self.find_all():
                if item not in before:
                    self.addtag_withtag("pin", item)
        T.draw_ring(self, w, h, 9)



class FormStrip(tk.Canvas):
    """The last 25 sessions as a little heartbeat, newest first."""

    SLOTS = 25

    def __init__(self, master, *, bg=T.SURFACE, height=30):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self._items: list = []
        self._reveal = 1.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set_items(self, items):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._items = list(items or [])[:self.SLOTS]
        self._reveal = 0.0
        self._animate()

    def _animate(self):
        if not self.winfo_exists():
            return
        self._reveal = min(1.0, self._reveal + 0.13)
        self._draw()
        if self._reveal < 1.0:
            self._job = self.after(16, self._animate)

    def destroy(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        super().destroy()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        gap = 4.0
        tile = max(3.0, (w - gap * (self.SLOTS - 1)) / self.SLOTS)
        for index in range(self.SLOTS):
            item = self._items[index] if index < len(self._items) else None
            goals = int(item.get("goals", 0)) if item else None
            result = item.get("result") if item else None
            if item is None:
                fill = T.mix(T.SURFACE, T.SURFACE3, 0.55)
            elif result == "win":
                fill = T.OK
            elif result == "loss":
                fill = T.BAD
            elif result == "open":
                fill = T.SURFACE3
            elif goals >= 3:
                fill = T.OK
            elif goals >= 1:
                fill = T.ACCENT
            else:
                fill = T.SURFACE3
            reveal = T.clamp(self._reveal * 1.35 - index * 0.012)
            y0 = 2.0 + (1.0 - reveal) * (h - 6.0)
            x0 = index * (tile + gap)
            T.rounded(self, x0, y0, x0 + tile, h - 2.0, 3,
                      fill=T.mix(T.SURFACE, fill, reveal), outline="")



class CoachRow(tk.Canvas):
    """One brawler's learned line: sessions, goals and a growing bar."""

    def __init__(self, master, *, bg=T.SURFACE, height=38):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self._data = None
        self._value = 0.0
        self._target = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, rank, brawler, sessions, goals, wins, finished, rate,
            win_rate, fraction, use_wins):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._data = (rank, brawler, sessions, goals, wins, finished, rate,
                      win_rate, use_wins)
        self._target = max(0.0, min(1.0, fraction))
        self._animate()

    def clear(self):
        self._data = None
        self._target = 0.0
        self._value = 0.0
        self._draw()

    def _animate(self):
        if not self.winfo_exists():
            return
        self._value = T.ease(self._value, self._target, 0.32)
        self._draw()
        if abs(self._value - self._target) > 0.01:
            self._job = self.after(16, self._animate)

    def destroy(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        super().destroy()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2 or h <= 2:
            return
        if self._data is None:
            return
        rank, brawler, sessions, goals, wins, finished, rate, win_rate, use_wins = self._data
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        self.create_text(4, h / 2 - 3, text="%02d" % rank, anchor="w",
                         fill=T.DIM, font=(MONO, 7))
        T.rounded(self, 26, h / 2 - 12, 50, h / 2 + 12, 7,
                  fill=T.mix(T.SURFACE2, color, 0.20), outline="")
        self.create_text(38, h / 2, text=brawler.initials, fill=color,
                         font=(UI, 8, "bold"))
        self.create_text(58, h / 2 - 7, text=fit(brawler.name, w - 150, 8, "bold"),
                         anchor="w", fill=T.TEXT, font=(UI, 8, "bold"))
        if finished:
            sub = "%d sessions  \u00b7  %d-%d" % (sessions, wins, finished - wins)
            value = "%d%%" % round(win_rate * 100)
        elif use_wins:
            sub = "%d sessions  \u00b7  open" % sessions
            value = "\u2014"
        else:
            sub = "%d sessions  \u00b7  %d goals" % (sessions, goals)
            value = "%.1f /s" % rate
        self.create_text(58, h / 2 + 5, text=sub,
                         anchor="w", fill=T.DIM, font=(UI, 7))
        self.create_text(w - 4, h / 2 - 6, text=value, anchor="e",
                         fill=T.ACCENT if (finished or rate) else T.MUTED,
                         font=(MONO, 8, "bold"))
        T.rounded(self, 58, h - 11, w - 4, h - 7, 2,
                  fill=T.SURFACE3, outline="")
        bar = (w - 4 - 58) * self._value
        if bar > 2:
            T.rounded(self, 58, h - 11, 58 + bar, h - 7, 2,
                      fill=color, outline="")


class Shell:
    """The rail, the header and the page host the window sits in.

    Built once, right after the window exists. It sets the app's handle
    on each piece (nav, titles, status pill, content), so the app keeps
    owning the state while this class owns the drawing.
    """

    def __init__(self, app):
        app.grid_columnconfigure(1, weight=1)
        app.grid_rowconfigure(0, weight=1)

        rail = tk.Frame(app, bg=T.RAIL, width=238)
        rail.grid(row=0, column=0, sticky="ns")
        rail.grid_propagate(False)
        rail.pack_propagate(False)   # its children are packed: keep 238 px
        # The rail, the header and the cards share one edge strength.
        tk.Frame(app, bg=T.EDGE, width=1).grid(row=0, column=0, sticky="nse")

        brand = tk.Frame(rail, bg=T.RAIL)
        brand.pack(fill="x", padx=18, pady=(22, 18))
        mark = tk.Canvas(brand, width=40, height=40, bg=T.RAIL, highlightthickness=0)
        mark.pack(side="left")
        T.rounded(mark, 1, 1, 39, 39, 10, fill=T.ACCENT_TINT, outline=T.LINE)
        markart.draw(mark, 26, 7, 7, color=T.ACCENT)
        names = tk.Frame(brand, bg=T.RAIL)
        names.pack(side="left", padx=(10, 0))
        tk.Label(names, text=APP_NAME, bg=T.RAIL, fg=T.TEXT,
                 font=(UI, 14, "bold"), anchor="w").pack(anchor="w")
        tk.Label(names, text="Brawl Stars \u00b7 sandbox", bg=T.RAIL, fg=T.DIM,
                 font=(UI, 8), anchor="w").pack(anchor="w")

        app.nav = {}
        app._page_icons = dict(NAV)
        for index, (key, icon_name) in enumerate(NAV):
            label_text = app.t("nav." + key)
            if index == NAV_SPLIT:
                T.divider(rail).pack(fill="x", padx=20, pady=(14, 12))
            badge = str(len(MODES)) if key == "queue" else ""
            item = T.NavItem(rail, icon_name, label_text,
                             lambda k=key: app.show_page(k), badge=badge,
                             quiet=index >= NAV_SPLIT,
                             animate=app.animations)
            item.pack(fill="x", padx=10, pady=2)
            app.nav[key] = item

        bottom = tk.Frame(rail, bg=T.RAIL)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 16))
        # A quiet version card, clearly lifted off the rail so it is a card
        # and not a patch of the same colour.
        rail_fill = T.RAISED
        card = T.Panel(bottom, fill=rail_fill, border=None,
                       radius=T.RADIUS_INSET, pad=T.PAD_TIGHT, bg=T.RAIL,
                       height=58)
        card.pack(fill="x")
        inner = card.body
        tiny = tk.Canvas(inner, width=26, height=26, bg=rail_fill,
                         highlightthickness=0)
        tiny.pack(side="left")
        markart.draw(tiny, 26, 0, 0, color=T.ACCENT)
        copy = tk.Frame(inner, bg=rail_fill)
        copy.pack(side="left", padx=(8, 0))
        tk.Label(copy, text="%s v%s" % (APP_NAME, __version__), bg=rail_fill,
                 fg=T.TEXT, font=(UI, 8, "bold"), anchor="w").pack(anchor="w")
        app.rail_state = tk.Label(copy, text="Idle", bg=rail_fill, fg=T.MUTED,
                                   font=(UI, 7), anchor="w")
        app.rail_state.pack(anchor="w")
        app.rail_dot = tk.Canvas(inner, width=12, height=12, bg=rail_fill,
                                  highlightthickness=0)
        app.rail_dot.pack(side="right")
        app.rail_dot.create_oval(3, 3, 9, 9, fill=T.MUTED, outline="",
                                  tags="dot")

        LinkRow(bottom, "code", "Source code", app.open_repo).pack(
            fill="x", pady=(12, 2))
        LinkRow(bottom, "external", "MIT license",
                lambda: app._open("https://opensource.org/license/mit")).pack(
            fill="x")

        main = tk.Frame(app, bg=T.BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        top = tk.Frame(main, bg=T.BG)
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        titles = tk.Frame(top, bg=T.BG)
        titles.grid(row=0, column=0, sticky="w", padx=GUTTER_X, pady=(11, 0))
        texts = tk.Frame(titles, bg=T.BG)
        texts.grid(row=0, column=1, sticky="nw")
        app.title_lbl = tk.Label(texts, text="Dashboard", bg=T.BG, fg=T.TEXT,
                                  font=(UI, 17, "bold"), anchor="w")
        app.title_lbl.pack(anchor="w")
        app.sub_lbl = tk.Label(texts, text="", bg=T.BG, fg=T.MUTED,
                                font=(UI, 8), anchor="w")
        app.sub_lbl.pack(anchor="w")
        app.title_rule = TitleRule(texts, app)
        app.title_rule.pack(anchor="w", pady=(3, 0))
        # The page's own mark, in the header: the active nav item and the
        # title now say the same thing with the same tile. The badge is as
        # tall as the title's line and the tile is centred in it, so it
        # tracks the type at any DPI instead of sitting six pixels high.
        badge = tk.Frame(titles, bg=T.BG, width=24,
                         height=app.title_lbl.winfo_reqheight())
        badge.grid(row=0, column=0, sticky="n", padx=(0, 9))
        badge.pack_propagate(False)
        app.page_icon = tk.Canvas(badge, width=24, height=24, bg=T.BG,
                                   highlightthickness=0, bd=0)
        app.page_icon.place(x=0, rely=0.5, anchor="w")
        T.rounded(app.page_icon, 0.5, 0.5, 23.5, 23.5, T.RADIUS_BADGE,
                  fill=T.ACCENT_TINT,
                  outline=T.mix(T.LINE, T.ACCENT, 0.22))
        # A 1 px catch of copper on the straight top: the badge is a small
        # card and gets the same lit edge as every other card.
        app.page_icon.create_line(
            7.5, 1.5, 16.5, 1.5, width=1,
            fill=T.mix(T.ACCENT_TINT, T.ACCENT, 0.32))

        actions = tk.Frame(top, bg=T.BG)
        actions.grid(row=0, column=1, sticky="e", padx=GUTTER_X, pady=(16, 0))
        CommandPill(actions, app.toggle_palette).pack(side="left", padx=(0, 10))
        # The status chip owns its own dot; a second free-floating dot beside it
        # was saying the same thing twice, one accent apart.
        app.status_pill = T.Pill(actions, "Idle", tone=T.MUTED)
        app.status_pill.pack(side="left", padx=(0, 12))
        T.IconButton(actions, "power", app.toggle, size=32).pack(side="left")
        # The header band is closed by a hairline drawn inside the bar's own
        # height, so every page keeps the height the adaptive thresholds
        # count on. It uses the cards' EDGE: the rail, the header and the
        # page are bounded at one strength.
        tk.Frame(top, bg=T.EDGE, height=1).place(
            x=0, rely=1.0, anchor="sw", relwidth=1, height=1)
        app.content = tk.Frame(main, bg=T.BG)
        app.content.grid(row=1, column=0, sticky="nsew")
        app.content.grid_rowconfigure(0, weight=1)
        app.content.grid_columnconfigure(0, weight=1)

        if app.animations:
            app.sheen = SheenBar(main, app)
            app.sheen.place(x=0, y=0, relwidth=1, height=2)
