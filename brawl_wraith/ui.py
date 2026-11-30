"""Brawl Wraith desktop app.

Hand-drawn dark UI: no widget theme, no stock dialogs, no rounded-card soup.
Everything the window shows comes from the real engine loop, running against
the synthetic match in `sim.py` until a model and a device are configured.
"""
from __future__ import annotations

import ctypes
import math
import os
import queue
import threading
import time
import tkinter as tk

from . import mark as markart
from .logger import MatchLogger
from .modes import DEFAULT_MODE, MODES, get
from .resources import asset_path, logs_dir, playstyle_path
from .session import build
from .sim import BUSHES, FIELD_H, FIELD_W, WALLS
from .tracking import MATCH_RADIUS, pair

BG = "#0B0C0E"
RAIL = "#0E1013"
SURFACE = "#131519"
SURFACE2 = "#191C21"
LINE = "#23272E"
TEXT = "#E7E9EC"
MUTED = "#7A818C"
DIM = "#4A5058"
ACCENT = "#E8B93B"
ACCENT_DARK = "#3B3014"
OK = "#5BD38A"
BAD = "#E05B5B"

UI = "Segoe UI"
MONO = "Consolas"

# ---------------------------------------------------------------- helpers
def mix(c1: str, c2: str, t: float) -> str:
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def rounded(cv, x1, y1, x2, y2, r, **kw):
    pts = (x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1)
    return cv.create_polygon(pts, smooth=True, **kw)


def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass


def hline(parent, color=LINE, **pack):
    f = tk.Frame(parent, bg=color, height=1)
    f.pack(fill="x", **pack)
    return f


# ---------------------------------------------------------------- widgets
class Button(tk.Canvas):
    def __init__(self, master, text, command, variant="accent", width=168, height=42,
                 font_size=10):
        super().__init__(master, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.variant = variant
        self.font_size = font_size
        self.w, self.h = width, height
        self._hover = 0.0
        self._hover_target = 0.0
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _colors(self):
        if self.variant == "accent":
            return mix(ACCENT, "#FFFFFF", 0.16 * self._hover), "#141207"
        return mix(SURFACE2, "#FFFFFF", 0.07 * self._hover), TEXT

    def _draw(self):
        self.delete("all")
        fill, ink = self._colors()
        rounded(self, 1, 1, self.w - 1, self.h - 1, 8, fill=fill,
                outline=LINE if self.variant != "accent" else fill)
        self.create_text(self.w / 2, self.h / 2 + 1, text=self.text, fill=ink,
                         font=(UI, self.font_size, "bold"))

    def _enter(self, _):
        self._hover_target = 1.0
        self._glide()

    def _leave(self, _):
        self._hover_target = 0.0
        self._glide()

    def _glide(self):
        self._hover += (self._hover_target - self._hover) * 0.3
        self._draw()
        if abs(self._hover - self._hover_target) > 0.01:
            self.after(16, self._glide)

    def _press(self, _):
        self.move("all", 0, 1)

    def _release(self, _):
        self._draw()
        if self.command:
            self.command()

    def set_text(self, text):
        self.text = text
        self._draw()


class Stat(tk.Frame):
    def __init__(self, master, label, value="0"):
        super().__init__(master, bg=SURFACE, bd=0, relief="flat", highlightthickness=1,
                         highlightbackground=LINE, highlightcolor=LINE)
        self.value = tk.Label(self, text=value, bg=SURFACE, fg=TEXT,
                              font=(MONO, 19, "bold"), anchor="w")
        self.value.pack(fill="x", padx=14, pady=(11, 0))
        self.caption = tk.Label(self, text=label.upper(), bg=SURFACE, fg=MUTED,
                                font=(UI, 7), anchor="w")
        self.caption.pack(fill="x", padx=15, pady=(2, 11))

    def set(self, value):
        text = str(value)
        if text != self.value.cget("text"):
            self.value.configure(text=text)

    def set_label(self, label):
        self.caption.configure(text=label.upper())


class Sparkline(tk.Canvas):
    def __init__(self, master, width=214, height=46):
        super().__init__(master, width=width, height=height, bg=SURFACE,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.data = []
        self.bind("<Configure>", lambda e: self._draw())

    def push(self, value):
        self.data.append(float(value))
        if len(self.data) > 60:
            self.data.pop(0)
        self._draw()

    def _draw(self):
        self.delete("all")
        if len(self.data) < 2:
            return
        lo, hi = 0.0, max(90.0, max(self.data))
        step = self.w / (len(self.data) - 1)
        pts = []
        for i, v in enumerate(self.data):
            x = i * step
            y = self.h - (v - lo) / (hi - lo) * (self.h - 6) - 3
            pts.extend((x, y))
        self.create_line(*pts, fill=ACCENT, width=1.5, smooth=False)


def enemy_marks(world) -> list:
    """One (x, y, health) record per enemy.

    Position and health travel together so an index shift (the detector
    reorders enemies between frames) can never hand one bar to another.
    """
    health = list(world.enemy_hp)
    if len(health) < len(world.enemies):
        health += [None] * (len(world.enemies) - len(health))
    return [(e.center[0], e.center[1], hp)
            for e, hp in zip(world.enemies, health)]


# The enemy sprite: a 9 px halo with a 6 px core. The health bar must clear
# it, or the fill reads as part of the sprite instead of as a fraction.
HALO_R = 9.0
CORE_R = 6.0

# Bar geometry in field pixels. The canvas scale is applied, but the floors
# keep it readable on the 520 px pitch as well as on a resized window: at the
# default scale a 3 * s bar was 1.2 px tall, which is a red smudge.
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
        ox, oy, _old_hp = old[oi]
        nx, ny, hp = new[ni]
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


class Pitch(tk.Canvas):
    def __init__(self, master, width=520, height=300):
        super().__init__(master, width=width, height=height, bg="#0F1114",
                         highlightthickness=1, highlightbackground=LINE, bd=0)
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
        s = min((self.w - 16) / FIELD_W, (self.h - 16) / FIELD_H)
        ox = (self.w - FIELD_W * s) / 2
        oy = (self.h - FIELD_H * s) / 2
        return s, ox, oy

    def _draw(self):
        self.delete("all")
        s, ox, oy = self._scale()
        if s <= 0:
            return

        def pt(p):
            return (ox + p[0] * s, oy + p[1] * s)

        w, h = 1280 * s, 720 * s
        self.create_rectangle(ox, oy, ox + w, oy + h, outline="#1E2329")

        # grid, one line every three tiles, barely there
        step = 108 * s
        x = ox + step
        while x < ox + w - 1:
            self.create_line(x, oy + 1, x, oy + h - 1, fill="#10141A")
            x += step
        y = oy + step
        while y < oy + h - 1:
            self.create_line(ox + 1, y, ox + w - 1, y, fill="#10141A")
            y += step

        # the two goals, tinted by side: theirs cold, yours gold
        for gy, fill, edge in ((0, "#1A1214", "#3A2529"),
                               (720 - 56, "#191508", "#3C3218")):
            a, b = pt((640 - 100, gy)), pt((640 + 100, gy + 56))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=edge, fill=fill)

        self.create_line(*pt((0, 360)), *pt((1280, 360)), fill="#1A1E23")
        cx, cy = pt((640, 360))
        r = 90 * s
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#1A1E23")

        for x1, y1, x2, y2 in BUSHES:
            a, b = pt((x1, y1)), pt((x2, y2))
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#111A14", outline="#1A261D")

        for x1, y1, x2, y2 in WALLS:
            a, b = pt((x1, y1)), pt((x2, y2))
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#20252C", outline="#262C34")

        snap = normalise_snap(self.snap)
        for zone in snap.get("safes", []):
            a, b = pt((zone[0] - 20, zone[1] - 10)), pt((zone[0] + 20, zone[1] + 10))
            self.create_rectangle(a[0], a[1], b[0], b[1], outline=MUTED, dash=(2, 2))
        if snap.get("zone"):
            zx, zy = pt((snap["zone"][0] - 100, snap["zone"][1] - 100))
            zw = 200 * s
            self.create_rectangle(zx, zy, zx + zw, zy + zw, outline="#2E3A2E", fill="#121A14")
        for gx, gy in snap.get("gems", []):
            x, y = pt((gx, gy))
            self.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y, fill="#8ED7FF", outline="")
        if snap.get("ball"):
            for i in range(1, len(self.trail)):
                a, b = pt(self.trail[i - 1]), pt(self.trail[i])
                fade = i / max(1, len(self.trail))
                self.create_line(*a, *b, fill=mix("#161A1F", TEXT, fade * 0.65), width=2)
            x, y = pt(snap["ball"])
            self.create_oval(x - 7, y - 7, x + 7, y + 7, outline=mix("#0F1114", TEXT, 0.22))
            self.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=TEXT, outline="")
        for mx, my in snap.get("teammates") or []:
            x, y = pt((mx, my))
            self.create_oval(x - 15, y - 15, x + 15, y + 15,
                             fill="#0E1712", outline="#22402F", tags="mate")
            self.create_oval(x - 6, y - 6, x + 6, y + 6, fill=OK, outline="", tags="mate")
        for ex, ey, hp in snap.get("enemies", []):
            x, y = pt((ex, ey))
            self.create_oval(x - HALO_R, y - HALO_R, x + HALO_R, y + HALO_R,
                             fill=mix("#0F1114", BAD, 0.16), outline="", tags="enemy")
            self.create_oval(x - CORE_R, y - CORE_R, x + CORE_R, y + CORE_R,
                             fill=BAD, outline="", tags="enemy")
            if hp is not None:
                track, fill = bar_boxes(x, y, s, hp)
                self.create_rectangle(*track, fill="#2C1B1E", outline="#3A2427",
                                      tags="enemy_hp_track")
                self.create_rectangle(*fill, fill=BAD, outline="", tags="enemy_hp")
        if snap.get("player"):
            x, y = pt(snap["player"])
            mx, my = snap.get("move", (0.0, 0.0))
            mag = (mx * mx + my * my) ** 0.5 or 1.0
            self.create_oval(x - 17, y - 17, x + 17, y + 17, fill="#15130B", outline="")
            ball = snap.get("ball")
            if ball:
                px, py = snap["player"]
                if (px - ball[0]) ** 2 + (py - ball[1]) ** 2 < 3600:
                    self.create_oval(x - 12, y - 12, x + 12, y + 12,
                                     outline=mix(ACCENT, "#FFFFFF", 0.45))
            self.create_line(x, y, x + mx / mag * 22, y + my / mag * 22,
                             fill=mix("#0F1114", ACCENT, 0.55), width=1.5)
            self.create_oval(x - 7, y - 7, x + 7, y + 7, fill=ACCENT, outline="")
            aim = snap.get("aim")
            if aim:
                ax, ay = pt(aim)
                self.create_line(x, y, ax, ay, fill=mix("#0F1114", ACCENT, 0.30),
                                 width=1, dash=(2, 3), tags="aim")
                self.create_oval(ax - 3, ay - 3, ax + 3, ay + 3,
                                 outline=mix("#0F1114", ACCENT, 0.55), tags="aim")

        if self.goal_alpha > 0.01:
            self.create_text(self.w / 2, 26, text="GOAL",
                             fill=mix("#0F1114", ACCENT, self.goal_alpha),
                             font=(MONO, 12, "bold"))


class ModeList(tk.Frame):
    ROW = 32

    def __init__(self, master, on_select, current):
        super().__init__(master, bg=RAIL)
        self.on_select = on_select
        self.rows = {}
        for i in range(2):
            self.grid_columnconfigure(i, weight=1, uniform="mode")
        for i, mode in enumerate(MODES.values()):
            self._add(mode, i)
        self.select(current, notify=False)

    def _add(self, mode, index):
        r, c = divmod(index, 2)
        row = tk.Frame(self, bg=RAIL, height=self.ROW, cursor="hand2")
        row.grid(row=r, column=c, sticky="ew", padx=(0, 2), pady=1)
        row.grid_propagate(False)
        bar = tk.Frame(row, bg=RAIL, width=2)
        bar.pack(side="left", fill="y")
        label = tk.Label(row, text=mode.name, bg=RAIL, fg=MUTED, anchor="w",
                         font=(UI, 8), padx=7, cursor="hand2")
        label.pack(side="left", fill="both", expand=True)
        for widget in (row, label):
            widget.bind("<Button-1>", lambda e, m=mode.id: self.select(m))
            widget.bind("<Enter>", lambda e, m=mode.id: self._hover(m, True))
            widget.bind("<Leave>", lambda e, m=mode.id: self._hover(m, False))
        self.rows[mode.id] = (row, bar, label)

    def _paint(self, mode_id, selected):
        row, bar, label = self.rows[mode_id]
        row.configure(bg=SURFACE2 if selected else RAIL)
        label.configure(bg=SURFACE2 if selected else RAIL,
                        fg=TEXT if selected else MUTED,
                        font=(UI, 8, "bold" if selected else "normal"))
        bar.configure(bg=ACCENT if selected else RAIL)

    def _hover(self, mode_id, inside):
        if mode_id == self.current:
            return
        row, bar, label = self.rows[mode_id]
        label.configure(fg=TEXT if inside else MUTED)

    def select(self, mode_id, notify=True):
        self.current = mode_id
        for key in self.rows:
            self._paint(key, key == mode_id)
        if notify:
            self.on_select(mode_id)
            self._flash(mode_id, 6)

    def _flash(self, mode_id, step):
        if step < 0 or mode_id != self.current:
            return
        row, bar, label = self.rows[mode_id]
        tint = mix(SURFACE2, ACCENT, 0.16 * step / 6.0)
        row.configure(bg=tint)
        label.configure(bg=tint)
        self.after(30, lambda: self._flash(mode_id, step - 1))


# ---------------------------------------------------------------- worker
class Runner(threading.Thread):
    def __init__(self, mode_id: str, out: queue.Queue, stop: threading.Event):
        super().__init__(daemon=True)
        self.mode_id = mode_id
        self.out = out
        self.stop = stop
        self.start_time = time.perf_counter()

    def run(self):
        mode = get(self.mode_id)
        try:
            song, detector, bot = build(self.mode_id, playstyle_path("universal.pyla"))
        except Exception as exc:  # broken playstyle must not kill the app
            self.out.put({"type": "log", "level": "err", "text": "playstyle: %s" % exc})
            self.out.put({"type": "stopped"})
            return

        log = None
        try:
            prefix = time.strftime("match_%Y%m%d_%H%M%S")
            log = MatchLogger(logs_dir(), self.mode_id, prefix=prefix)
            self.out.put({"type": "log", "level": "dim",
                          "text": "recording to %s" % log.path})
        except OSError as exc:
            self.out.put({"type": "log", "level": "err",
                          "text": "log file: %s" % exc})

        self.out.put({"type": "log", "level": "ok",
                      "text": "session started · %s · %s" % (mode.name, song.name)})

        try:
            self._loop(bot, detector, log)
        finally:
            if log is not None:
                log.close()

    def _loop(self, bot, detector, log):
        frame = 0
        last_actions = 0
        last_supers = 0
        last_report = time.perf_counter()
        while not self.stop.is_set():
            started = time.perf_counter()
            movement = bot.step()
            attacked = bot.stats.actions > last_actions
            last_actions = bot.stats.actions
            super_used = bot.stats.supers > last_supers
            last_supers = bot.stats.supers
            detector.advance(movement, attacked, super_used, bot.last_aim)
            frame += 1
            if log is not None and frame % 3 == 0:
                log.frame(bot.api.world, movement, bot.mode)

            now = time.perf_counter()
            if now - last_report >= 1 / 30.0:
                elapsed = now - self.start_time
                world = bot.api.world
                self.out.put({
                    "type": "frame",
                    "fps": frame / max(1e-6, elapsed),
                    "frames": bot.stats.frames,
                    "actions": bot.stats.actions,
                    "errors": bot.stats.exceptions,
                    "uptime": elapsed,
                    "stage": bot.stage.stage.value,
                    "player": world.player_pos,
                    "enemies": enemy_marks(world),
                    "teammates": [m.center for m in world.teammates],
                    "aim": bot.last_aim,
                    "ball": world.ball,
                    "gems": [g.center for g in world.gems],
                    "safes": [s.center for s in world.safes],
                    "zone": world.zones[0].center if world.zones else None,
                    "move": movement,
                    "goal": detector.goal_time > 0,
                    "goals": detector.goals,
                    "gem_count": len(detector.gems),
                    "hp": world.player_hp,
                    "ammo": world.ammo,
                    "super": world.super_charge,
                    "clock": bot.api.time_left,
                })
                last_report = now
                if bot.stats.exceptions:
                    self.out.put({"type": "log", "level": "err",
                                  "text": "playstyle error: %s" % bot.stats.last_error})

            budget = 1 / 60.0 - (time.perf_counter() - started)
            if budget > 0:
                time.sleep(budget)

        uptime = max(1e-6, time.perf_counter() - self.start_time)
        summary = {
            "frames": bot.stats.frames,
            "actions": bot.stats.actions,
            "errors": bot.stats.exceptions,
            "goals": detector.goals,
            "uptime": uptime,
            "avg_fps": bot.stats.frames / uptime,
        }
        self.out.put({"type": "log", "level": "dim",
                      "text": "session stopped · %d frames · %d actions"
                              % (bot.stats.frames, bot.stats.actions)})
        self.out.put({"type": "stopped", "summary": summary})


# ---------------------------------------------------------------- app
class App(tk.Tk):
    def __init__(self, mode_id: str = DEFAULT_MODE):
        super().__init__()
        dpi_aware()
        self.title("Brawl Wraith")
        self.geometry("1160x760")
        self.minsize(1040, 680)
        self.configure(bg=BG)
        dark_title_bar(self)

        self.queue: queue.Queue = queue.Queue()
        self.runner: Runner | None = None
        self.mode_id = mode_id if mode_id in MODES else DEFAULT_MODE
        self.spark = []
        self.snaps: list = []
        self.view: dict = {}
        self.trail: list = []
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.goal_at = -10.0
        self.goals = 0
        self.draws = 0
        self._summarized = False

        self._build()
        self._apply_mode(self.mode_id, restart=False)
        icon = asset_path("assets", "icon.png")
        if os.path.exists(icon):
            try:
                self._icon = tk.PhotoImage(file=icon)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<space>", lambda e: self._toggle())
        self.after(60, self._poll)
        self.after(16, self._tick)

    # ---------- layout ----------
    def _build(self):
        root = tk.Frame(self, bg=BG)
        root.pack(fill="both", expand=True)
        root.grid_columnconfigure(1, weight=1)
        root.grid_rowconfigure(0, weight=1)

        rail = tk.Frame(root, bg=RAIL, width=232)
        rail.grid(row=0, column=0, sticky="ns")
        rail.pack_propagate(False)
        tk.Frame(root, bg=LINE, width=1).grid(row=0, column=0, sticky="nse")

        # brand
        brand = tk.Frame(rail, bg=RAIL)
        brand.pack(fill="x", padx=16, pady=(16, 10))
        mark_cv = tk.Canvas(brand, width=40, height=40, bg=RAIL, highlightthickness=0)
        mark_cv.pack(side="left")
        markart.draw(mark_cv, 40)
        name = tk.Frame(brand, bg=RAIL)
        name.pack(side="left", padx=(10, 0))
        tk.Label(name, text="WRAITH", bg=RAIL, fg=TEXT, font=(UI, 12, "bold")).pack(anchor="w")
        tk.Label(name, text="brawl bot", bg=RAIL, fg=DIM, font=(UI, 7)).pack(anchor="w")

        tk.Label(rail, text="MODES", bg=RAIL, fg=DIM, font=(UI, 7, "bold")).pack(
            anchor="w", padx=18, pady=(6, 6))
        self.mode_list = ModeList(rail, self._apply_mode, self.mode_id)
        self.mode_list.pack(fill="x", padx=(8, 4))

        bottom = tk.Frame(rail, bg=RAIL)
        bottom.pack(fill="x", side="bottom", padx=18, pady=14)
        tk.Label(bottom, text="PLAYSTYLE", bg=RAIL, fg=DIM,
                 font=(UI, 7, "bold")).pack(anchor="w")
        tk.Label(bottom, text="universal.pyla", bg=RAIL, fg=TEXT,
                 font=(MONO, 8)).pack(anchor="w", pady=(3, 0))
        tk.Label(bottom, text="sandbox · no device", bg=RAIL, fg=DIM,
                 font=(UI, 7)).pack(anchor="w", pady=(2, 0))
        hline(bottom, pady=(12, 8))
        tk.Label(bottom, text="v0.2  ·  simulator", bg=RAIL, fg=DIM,
                 font=(MONO, 8)).pack(anchor="w")

        spacer = tk.Frame(rail, bg=RAIL)
        spacer.pack(fill="both", expand=True)
        ghost = tk.Canvas(spacer, width=124, height=124, bg=RAIL, highlightthickness=0)
        ghost.place(relx=0.5, rely=0.45, anchor="center")
        markart.draw(ghost, 124, color="#161A20")

        main = tk.Frame(root, bg=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(2, weight=1)

        # header
        header = tk.Frame(main, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=26, pady=(22, 0))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        self.title_lbl = tk.Label(left, text="Brawl Ball", bg=BG, fg=TEXT,
                                  font=(UI, 21, "bold"), anchor="w")
        self.title_lbl.pack(anchor="w")
        self.sub_lbl = tk.Label(left, text="", bg=BG, fg=MUTED, font=(UI, 9),
                                anchor="w", justify="left")
        self.sub_lbl.pack(anchor="w", pady=(3, 0))

        self.badge = tk.Canvas(header, width=118, height=26, bg=BG, highlightthickness=0)
        self.badge.pack(side="right", anchor="n", pady=(6, 0))
        rounded(self.badge, 1, 1, 117, 25, 12, fill=SURFACE2, outline=LINE)
        self.badge_dot = self.badge.create_oval(13, 11, 19, 17, fill=OK, outline="")
        self.badge_text = self.badge.create_text(26, 13, text="SIMULATION", anchor="w",
                                                 fill=MUTED, font=(UI, 7, "bold"))

        # stats
        stats = tk.Frame(main, bg=BG)
        stats.grid(row=1, column=0, sticky="ew", padx=26, pady=(20, 0))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1, uniform="stat")
        self.stat_fps = Stat(stats, "frame rate", "0")
        self.stat_frames = Stat(stats, "frames", "0")
        self.stat_actions = Stat(stats, "actions", "0")
        self.stat_errors = Stat(stats, "errors", "0")
        for i, widget in enumerate((self.stat_fps, self.stat_frames,
                                    self.stat_actions, self.stat_errors)):
            widget.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 10, 0))

        # body
        body = tk.Frame(main, bg=BG)
        body.grid(row=2, column=0, sticky="nsew", padx=26, pady=(16, 0))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self.pitch = Pitch(body)
        self.pitch.grid(row=0, column=0, sticky="nsew")

        side = tk.Frame(body, bg=SURFACE, bd=0, relief="flat", highlightthickness=1,
                        highlightbackground=LINE, highlightcolor=LINE)
        side.grid(row=0, column=1, sticky="ns", padx=(14, 0))
        tk.Label(side, text="SESSION", bg=SURFACE, fg=DIM, font=(UI, 7, "bold")).pack(
            anchor="w", padx=16, pady=(14, 8))
        self.rows = {}
        for key, label in (("playstyle", "playstyle"), ("mode", "mode"),
                           ("device", "device"), ("stage", "stage"),
                           ("brawler", "brawler"), ("goals", "goals"),
                           ("gems", "gems"),
                           ("hp", "hp"), ("ammo", "ammo"),
                           ("super", "super"), ("clock", "clock"),
                           ("uptime", "uptime")):
            row = tk.Frame(side, bg=SURFACE)
            row.pack(fill="x", padx=16, pady=1)
            tk.Label(row, text=label, bg=SURFACE, fg=MUTED, font=(UI, 8),
                     width=9, anchor="w").pack(side="left")
            value = tk.Label(row, text="—", bg=SURFACE, fg=TEXT, font=(MONO, 8), anchor="e")
            value.pack(side="right")
            self.rows[key] = value
        hline(side, pady=(10, 0))
        tk.Label(side, text="ACTIVITY", bg=SURFACE, fg=DIM, font=(UI, 7, "bold")).pack(
            anchor="w", padx=16, pady=(10, 4))
        self.sparkline = Sparkline(side, 214, 46)
        self.sparkline.pack(padx=16, pady=(0, 14))

        # controls
        controls = tk.Frame(main, bg=BG)
        controls.grid(row=3, column=0, sticky="ew", padx=26, pady=(16, 0))
        self.btn = Button(controls, "START", self._toggle, width=176)
        self.btn.pack(side="left")
        self.btn_logs = Button(controls, "OPEN LOGS", self._open_logs, variant="ghost", width=132)
        self.btn_logs.pack(side="left", padx=(10, 0))
        self.hint = tk.Label(controls, text="space to start / stop", bg=BG, fg=DIM, font=(UI, 8))
        self.hint.pack(side="right")

        # log
        log_wrap = tk.Frame(main, bg=BG)
        log_wrap.grid(row=4, column=0, sticky="ew", padx=26, pady=(14, 20))
        head = tk.Frame(log_wrap, bg=BG)
        head.pack(fill="x", pady=(0, 6))
        tk.Label(head, text="LOG", bg=BG, fg=DIM, font=(UI, 7, "bold")).pack(side="left")
        Button(head, "CLEAR", self._clear_log, variant="ghost", width=62, height=24,
               font_size=7).pack(side="right")
        self.log = tk.Text(log_wrap, height=4, bg=SURFACE, fg=MUTED, bd=0, relief="flat",
                           highlightthickness=1, highlightbackground=LINE,
                           font=(MONO, 8), padx=12, pady=8, wrap="none",
                           insertbackground=BG, state="disabled")
        self.log.pack(fill="x")
        self.log.tag_configure("ok", foreground=OK)
        self.log.tag_configure("err", foreground=BAD)
        self.log.tag_configure("dim", foreground=DIM)
        self.log.tag_configure("txt", foreground=MUTED)

    # ---------- actions ----------
    def _apply_mode(self, mode_id, restart=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        self.title_lbl.configure(text=mode.name)
        self.sub_lbl.configure(text="%s  ·  %s" % (mode.team, mode.win))
        self._fade_title(8)
        self.rows["mode"].configure(text=mode.id)
        if restart and self.runner:
            self._stop()
            self._start()

    def _toggle(self):
        if self.runner:
            self._stop()
        else:
            self._start()

    def _start(self):
        if self.runner:
            return
        self._log("sandbox · no device attached, nothing reaches the game", "dim")
        self._log("starting simulator · %s" % get(self.mode_id).name, "dim")
        self.goals = 0
        self.rows["goals"].configure(text="0")
        self.rows["gems"].configure(text="0")
        self.trail = []
        self.snaps = []
        self.view = {}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self._summarized = False
        self.stat_fps.set("0")
        self.stat_fps.set_label("frame rate")
        self.stat_frames.set("0")
        self.stat_actions.set("0")
        self.stat_errors.set("0")
        self.stat_errors.set_label("errors")
        self.stat_errors.value.configure(fg=TEXT)
        stop = threading.Event()
        self.runner = Runner(self.mode_id, self.queue, stop)
        self._stop_event = stop
        self.runner.start()
        self.btn.set_text("STOP")
        self.badge.itemconfigure(self.badge_dot, fill=OK)

    def _stop(self):
        if not self.runner:
            return
        self._stop_event.set()
        self.runner.join(timeout=1.5)
        self.runner = None
        self.btn.set_text("START")
        self.badge.itemconfigure(self.badge_dot, fill=MUTED)
        self.rows["stage"].configure(text="—")

    def _finish(self, summary):
        """A session ended: the cards become its summary, not its last numbers."""
        self.runner = None
        self.btn.set_text("START")
        self.badge.itemconfigure(self.badge_dot, fill=MUTED)
        self.rows["stage"].configure(text="—")
        if not summary or self._summarized:
            return
        self._summarized = True

        frames = summary.get("frames", 0)
        actions = summary.get("actions", 0)
        goals = summary.get("goals", 0)
        avg = summary.get("avg_fps", 0.0)

        self.stat_fps.set("%d" % round(avg))
        self.stat_fps.set_label("avg fps")
        self.stat_frames.set("{:,}".format(frames))
        self.stat_actions.set("{:,}".format(actions))
        self.stat_errors.set(goals)
        self.stat_errors.set_label("goals")
        self.stat_errors.value.configure(fg=TEXT)
        self._log("summary · %d goal%s · %s frames · %s actions · %d avg fps"
                  % (goals, "" if goals == 1 else "s", "{:,}".format(frames),
                     "{:,}".format(actions), round(avg)), "ok")

    def _fade_title(self, step):
        self.title_lbl.configure(fg=mix(ACCENT, TEXT, 1.0 - step / 8.0))
        if step > 0:
            self.after(26, lambda: self._fade_title(step - 1))

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _open_logs(self):
        path = logs_dir()
        try:
            os.startfile(path)  # noqa: S606 - opens Explorer on Windows
        except (AttributeError, OSError):
            import subprocess
            subprocess.Popen(["explorer", path])

    def _log(self, text, level="txt"):
        stamp = time.strftime("%H:%M:%S")
        self.log.configure(state="normal")
        self.log.insert("end", "%s  %s\n" % (stamp, text), level)
        self.log.see("end")
        self.log.configure(state="disabled")

    # ---------- loop ----------
    def _poll(self):
        try:
            while True:
                msg = self.queue.get_nowait()
                kind = msg.get("type")
                if kind == "frame":
                    self._frame(msg)
                elif kind == "log":
                    self._log(msg["text"], msg.get("level", "txt"))
                elif kind == "stopped":
                    self._finish(msg.get("summary"))
        except queue.Empty:
            pass
        self.after(60, self._poll)

    def _frame(self, msg):
        """New data: keep it and let the tick ease towards it."""
        msg["_at"] = time.perf_counter()
        self.snaps.append(msg)
        if len(self.snaps) > 2:
            self.snaps.pop(0)

        self.targets["fps"] = msg["fps"]
        self.targets["frames"] = msg["frames"]
        self.targets["actions"] = msg["actions"]
        self.stat_errors.set(msg["errors"])
        self.stat_errors.value.configure(fg=BAD if msg["errors"] else TEXT)
        self.sparkline.push(msg["fps"])

        self.rows["stage"].configure(
            text=msg["stage"],
            fg=OK if msg["stage"] == "match" else MUTED)
        self.rows["uptime"].configure(text=fmt_time(msg["uptime"]))
        self.rows["device"].configure(text="simulator")
        self.rows["brawler"].configure(text="bull")
        self.rows["playstyle"].configure(text="universal")
        self.rows["hp"].configure(text=fmt_pct(msg.get("hp")),
                                  fg=BAD if (msg.get("hp") or 1.0) < 0.30 else TEXT)
        self.rows["ammo"].configure(text=fmt_ammo(msg.get("ammo")))
        self.rows["super"].configure(text=fmt_pct(msg.get("super")))
        self.rows["gems"].configure(text="%d" % msg.get("gem_count", 0))
        clock = msg.get("clock")
        self.rows["clock"].configure(text=fmt_time(clock) if clock is not None else "\u2014")

        goals = msg.get("goals", 0)
        if goals != self.goals:
            if goals > self.goals:
                self.goal_at = time.perf_counter()
            self.goals = goals
            self.rows["goals"].configure(text="%d" % goals)

        ball = msg.get("ball")
        if not ball:
            self.trail = []
        else:
            jump = 0.0
            if self.trail:
                jump = abs(ball[0] - self.trail[-1][0]) + abs(ball[1] - self.trail[-1][1])
            if jump > 120:
                self.trail = [ball]          # the ball reset: not a trail
            elif not self.trail or jump > 10:
                self.trail.append(ball)
                if len(self.trail) > 6:
                    self.trail.pop(0)

    # ---------- animation ----------
    def _tick(self):
        # Frozen when no session runs: the last drawn frame stays on screen.
        # One bad frame must not stop the animation for the rest of the run.
        try:
            if self.runner and self.snaps:
                self._ease_view(self.snaps[-1])
                alpha = max(0.0, 1.0 - (time.perf_counter() - self.goal_at) / 1.4)
                self.pitch.set_view(self.view, list(self.trail), alpha)
                self.draws += 1
                self._ease_stats()
                self._pulse()
        finally:
            self.after(16, self._tick)

    def _ease_view(self, snap):
        keys = ("player", "enemies", "ball", "gems", "safes", "zone",
                "teammates", "aim")
        if not self.view:
            self.view = {k: snap.get(k) for k in keys}
            self.view["move"] = snap.get("move", (0.0, 0.0))
            return
        v = self.view
        k = 0.34

        def glide(a, b):
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)

        if snap.get("player"):
            v["player"] = glide(v["player"], snap["player"]) if v.get("player") else snap["player"]
        else:
            v["player"] = None

        # Position is identity: a reordered list (NMS) keeps each health on
        # its own enemy, and a count change only affects that enemy.
        v["enemies"] = ease_enemies(v.get("enemies") or [],
                                    snap.get("enemies") or [], k=k)

        ball = snap.get("ball")
        if ball and v.get("ball"):
            v["ball"] = glide(v["ball"], ball)
        else:
            v["ball"] = ball

        for key in ("gems", "safes", "zone", "teammates", "aim"):
            v[key] = snap.get(key)
        v["move"] = snap.get("move", (0.0, 0.0))

    def _ease_stats(self):
        for key, stat in (("fps", self.stat_fps), ("frames", self.stat_frames),
                          ("actions", self.stat_actions)):
            self.shown[key] += (self.targets[key] - self.shown[key]) * 0.28
            value = int(round(self.shown[key]))
            stat.set("{:,}".format(value) if key != "fps" else str(value))

    def _pulse(self):
        if not self.runner:
            return
        wave = 0.5 + 0.5 * math.sin(time.perf_counter() * 4.0)
        self.badge.itemconfigure(self.badge_dot, fill=mix(MUTED, OK, 0.35 + 0.65 * wave))

    def _close(self):
        if self.runner:
            self._stop_event.set()
            self.runner.join(timeout=1.0)
        self.destroy()


def fmt_pct(value) -> str:
    return "\u2014" if value is None else "%d%%" % round(value * 100)


def fmt_ammo(value) -> str:
    return "\u2014" if value is None else "%d/3" % round(value * 3)


def fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def run_ui(mode_id: str = DEFAULT_MODE, background: bool = False) -> int:
    previous = 0
    if background:
        try:
            previous = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            previous = 0

    app = App(mode_id)
    if background:
        # Map it invisible, minimise it without activating, then hand the
        # focus back: starting the app must not interrupt what is on screen.
        app.attributes("-alpha", 0.0)
        app.update()
        try:
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
            ctypes.windll.user32.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
        except Exception:
            app.iconify()
        app.attributes("-alpha", 1.0)
        if previous:
            try:
                ctypes.windll.user32.SetForegroundWindow(previous)
            except Exception:
                pass
    app.mainloop()
    return 0


def selftest_ui(out_path: str = "ui-selftest.txt") -> int:
    """Build every widget headlessly, exercise one frame, write the result."""
    lines = []
    ok = True
    try:
        app = App(DEFAULT_MODE)
        app.withdraw()
        app.update_idletasks()
        app.update()
        lines.append("window: %dx%d" % (app.winfo_width(), app.winfo_height()))
        lines.append("modes: %d" % len(app.mode_list.rows))
        lines.append("widgets: %d" % len(app.winfo_children()))
        app._start()
        for _ in range(60):
            app.update()
            time.sleep(0.02)
            if app.stat_frames.value.cget("text") != "0":
                break
        lines.append("frames after start: %s" % app.stat_frames.value.cget("text"))
        lines.append("start button: %s" % app.btn.text)
        if app.stat_frames.value.cget("text") == "0":
            ok = False
            lines.append("FAIL: no frames")
        app._stop()
        lines.append("stop button: %s" % app.btn.text)

        end = time.time() + 0.6
        while time.time() < end and app.stat_fps.caption.cget("text") != "AVG FPS":
            app.update()
            time.sleep(0.01)
        lines.append("summary: %s fps · %s frames · %s actions · %s goals" % (
            app.stat_fps.value.cget("text"), app.stat_frames.value.cget("text"),
            app.stat_actions.value.cget("text"), app.stat_errors.value.cget("text")))
        if app.stat_fps.caption.cget("text") != "AVG FPS":
            ok = False
            lines.append("FAIL: no session summary after stop")

        # The canvas must show one bar per enemy whose health is known, each
        # bar on its own enemy, with a track and a gap above the sprite halo.
        pitch = app.pitch
        live = app.view.get("enemies") or []
        want = [m for m in live if m[2] is not None]
        live_bars = pitch.find_withtag("enemy_hp")
        lines.append("live health bars: %d of %d" % (len(live_bars), len(want)))
        if len(live_bars) != len(want):
            ok = False
            lines.append("FAIL: live health bars do not match the enemies")
        else:
            s, ox, oy = pitch._scale()
            for item, (ex, ey, hp) in zip(live_bars, want):
                x1, y1, x2, y2 = pitch.coords(item)
                _track, fill = bar_boxes(ox + ex * s, oy + ey * s, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(y1 - fill[1]) > 0.01
                        or abs(x2 - fill[2]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a live health bar is not on its enemy")
                if y2 > oy + ey * s - HALO_R:
                    ok = False
                    lines.append("FAIL: a live health bar sits inside the halo")

        s, ox, oy = pitch._scale()
        known = [(400.0, 300.0, 1.0), (700.0, 350.0, 0.5)]
        pitch.set_view({"enemies": known + [(900.0, 500.0, None)]}, [], 0.0)
        pitch.update_idletasks()
        bars = pitch.find_withtag("enemy_hp")
        tracks = pitch.find_withtag("enemy_hp_track")
        lines.append("drawn health bars: %d of 2" % len(bars))
        lines.append("health tracks: %d of 2" % len(tracks))
        if len(bars) != 2 or len(tracks) != 2:
            ok = False
            lines.append("FAIL: an unknown health must not draw a bar")
        else:
            for item, (ex, ey, hp) in zip(bars, known):
                x1, y1, x2, y2 = pitch.coords(item)  # exact, bbox rounds out
                cx, cy = ox + ex * s, oy + ey * s
                track, fill = bar_boxes(cx, cy, s, hp)
                if (abs(x1 - fill[0]) > 0.01 or abs(x2 - fill[2]) > 0.01
                        or abs(y1 - fill[1]) > 0.01 or abs(y2 - fill[3]) > 0.01):
                    ok = False
                    lines.append("FAIL: a health bar is not on its enemy")
                if abs((x2 - x1) - (track[2] - track[0]) * hp) > 0.01:
                    ok = False
                    lines.append("FAIL: the fill is not the health fraction")
                if (x2 - x1) < 8.0 or (y2 - y1) < 3.0:
                    ok = False
                    lines.append("FAIL: a health bar is too small to read")
                if y2 > cy - HALO_R:
                    ok = False
                    lines.append("FAIL: a health bar sits inside the halo")

        # The ally and the shot the brain is taking are part of the picture:
        # without them the window shows a fight whose other half is invisible.
        pitch.set_view({"player": (450.0, 400.0), "teammates": [(520.0, 380.0)],
                        "aim": (600.0, 400.0)}, [], 0.0)
        pitch.update_idletasks()
        mates = len(pitch.find_withtag("mate"))
        aims = len(pitch.find_withtag("aim"))
        lines.append("teammate marks: %d  aim marks: %d" % (mates, aims))
        if mates != 2 or aims < 2:
            ok = False
            lines.append("FAIL: the ally or the aim point is not drawn")

        # A mark that carries only a position must not crash the canvas.
        try:
            pitch.set_view({"enemies": [(500.0, 400.0)]}, [], 0.0)
            pitch.update_idletasks()
            two = len(pitch.find_withtag("enemy_hp"))
            lines.append("two-field mark: %d bars" % two)
            if two:
                ok = False
                lines.append("FAIL: a position-only mark drew a bar")
        except Exception as exc:  # noqa: BLE001 - the selftest reports it
            ok = False
            lines.append("FAIL: a position-only mark crashed: %r" % (exc,))

        # A reordered detection list must keep each health on its own enemy.
        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(700.0, 350.0, 0.75), (400.0, 300.0, 0.25)]})
        held = [m[2] for m in app.view["enemies"]]
        lines.append("health after reorder: %s" % held)
        if held != [0.25, 0.75]:
            ok = False
            lines.append("FAIL: health followed the index, not the enemy")

        # One enemy leaving must not teleport the one that stayed.
        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(404.0, 300.0, 0.25)]})
        rest = app.view["enemies"]
        lines.append("one enemy leaves: %d at x=%.1f"
                     % (len(rest), rest[0][0] if rest else -1.0))
        if len(rest) != 1 or rest[0][2] != 0.25 or rest[0][0] > 402.0:
            ok = False
            lines.append("FAIL: a count change teleported the survivors")

        before = app.draws
        end = time.time() + 0.4
        while time.time() < end:
            app.update()
            time.sleep(0.01)
        lines.append("draws idle: %d (before: %d)" % (app.draws, before))
        if app.draws != before:
            ok = False
            lines.append("FAIL: still redrawing with no session")

        app.destroy()
    except Exception as exc:  # noqa: BLE001 - selftest reports everything
        ok = False
        lines.append("EXCEPTION: %r" % (exc,))
    lines.append("OK" if ok else "FAILED")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1
