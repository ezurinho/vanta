"""Wraith: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute.
"""
from __future__ import annotations

import ctypes
import glob
import math
import os
import queue
import threading
import time
import tkinter as tk
import webbrowser

from . import APP_NAME, __version__, mark as markart
from . import theme as T
from .brawlers import BY_ID, REACH_LABEL, ROLE_COLOR, ROLE_LABEL, ROSTER
from .logger import MatchLogger, read as read_log
from .modes import DEFAULT_MODE, MODES, get
from .picker import Picker
from .resources import (asset_path, load_settings, logs_dir, playstyles_dirs,
                        resolve_playstyle, save_settings, settings_path)
from .sandbox import read_meta
from .session import build
from .sim import BUSHES, FIELD_H, FIELD_W, MODE_SECONDS, WALLS
from .tracking import MATCH_RADIUS, pair

REPO_URL = "https://github.com/ezurinho/wraith"
NAV = (
    ("dashboard", "Dashboard", "dashboard"),
    ("queue", "Queue", "queue"),
    ("brawlers", "Brawlers", "brawler"),
    ("playstyles", "Playstyles", "playstyle"),
    ("history", "History", "history"),
    ("logs", "Logs", "logs"),
    ("settings", "Settings", "settings"),
)
PAGE_META = {
    "dashboard": ("Dashboard", "One screen-only brain, every mode."),
    "queue": ("Queue", "Twenty modes as data: the same brain reads each win condition."),
    "brawlers": ("Brawlers", "The auto pick reads the mode, then picks. No screen, no stall."),
    "playstyles": ("Playstyles", "The file that decides, sandboxed and swappable."),
    "history": ("History", "Every session is recorded frame by frame."),
    "logs": ("Logs", "What the engine says while it runs."),
    "settings": ("Settings", "Session, engine and where the data lives."),
}

UI = T.FONT
MONO = T.MONO

# ---------------------------------------------------------------- helpers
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
    return "\u2014" if value is None else "%d/3" % round(value * 3)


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
    seconds = int(max(0, seconds))
    if seconds >= 3600:
        return "%dh %02dm" % (seconds // 3600, seconds % 3600 // 60)
    if seconds >= 60:
        return "%dm %02ds" % (seconds // 60, seconds % 60)
    return "%ds" % seconds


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
    """The field: what the bot sees, and where it is looking."""

    def __init__(self, master, width=520, height=300):
        super().__init__(master, width=width, height=height, bg="#0C0F13",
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
        s = min((self.w - 14) / FIELD_W, (self.h - 14) / FIELD_H)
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
        T.rounded(self, ox, oy, ox + w, oy + h, 10,
                  fill="#0E1217", outline=T.LINE)
        self.create_rectangle(ox, oy, ox + w, oy + h, outline="")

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

        for x1, y1, x2, y2 in BUSHES:
            a, b = pt((x1, y1)), pt((x2, y2))
            self.create_rectangle(a[0], a[1], b[0], b[1], fill="#101A14",
                                  outline="#1A261D")
        for x1, y1, x2, y2 in WALLS:
            a, b = pt((x1, y1)), pt((x2, y2))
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
                self.create_rectangle(*track, fill="#2C1B1E", outline="#3A2427",
                                      tags="enemy_hp_track")
                self.create_rectangle(*fill, fill=T.BAD, outline="", tags="enemy_hp")
        if snap.get("player"):
            x, y = pt(snap["player"])
            mx, my = snap.get("move", (0.0, 0.0))
            mag = math.hypot(mx, my) or 1.0
            self.create_oval(x - 17, y - 17, x + 17, y + 17, fill="#1A1309",
                             outline="")
            ball = snap.get("ball")
            if ball:
                px, py = snap["player"]
                if (px - ball[0]) ** 2 + (py - ball[1]) ** 2 < 3600:
                    self.create_oval(x - 12, y - 12, x + 12, y + 12,
                                     outline=T.mix(T.ACCENT, "#FFFFFF", 0.45))
            self.create_line(x, y, x + mx / mag * 22, y + my / mag * 22,
                             fill=T.mix("#0E1217", T.ACCENT, 0.55), width=1.5)
            self.create_oval(x - 7, y - 7, x + 7, y + 7, fill=T.ACCENT, outline="")
            aim = snap.get("aim")
            if aim:
                ax, ay = pt(aim)
                self.create_line(x, y, ax, ay, fill=T.mix("#0E1217", T.ACCENT, 0.30),
                                 width=1, dash=(2, 3), tags="aim")
                self.create_oval(ax - 3, ay - 3, ax + 3, ay + 3,
                                 outline=T.mix("#0E1217", T.ACCENT, 0.55),
                                 tags="aim")

        if self.goal_alpha > 0.01:
            self.create_text(self.w / 2, 26, text="GOAL",
                             fill=T.mix("#0E1217", T.ACCENT, self.goal_alpha),
                             font=(MONO, 12, "bold"))

    def _idle_overlay(self):
        markart.draw(self, 46, self.w / 2 - 23, self.h / 2 - 52, color="#1C222B")
        self.create_text(self.w / 2, self.h / 2 + 8, text="No session yet",
                         fill=T.MUTED, font=(UI, 11, "bold"))
        self.create_text(self.w / 2, self.h / 2 + 30,
                         text="Press start and the sandbox plays here",
                         fill=T.DIM, font=(UI, 8))


# ---------------------------------------------------------------- worker
class Runner(threading.Thread):
    def __init__(self, mode_id: str, playstyle_file: str, out: queue.Queue,
                 stop: threading.Event, *, record: bool = True, session: int = 0,
                 brawler: str = "bull"):
        super().__init__(daemon=True)
        self.mode_id = mode_id
        self.playstyle_file = playstyle_file
        self.out = out
        self.stop = stop
        self.record = record
        self.session = session
        self.brawler = brawler
        self.start_time = time.perf_counter()

    def _emit(self, kind, **payload):
        """Every message carries its session: a restart must not paint old frames."""
        payload["type"] = kind
        payload["session"] = self.session
        self.out.put(payload)

    def run(self):
        mode = get(self.mode_id)
        try:
            song, detector, bot = build(self.mode_id, self.playstyle_file,
                                        brawler=self.brawler)
        except Exception as exc:  # a broken playstyle must not kill the app
            self._emit("log", level="err", text="playstyle: %s" % exc)
            self._emit("stopped")
            return

        log = None
        if self.record:
            try:
                prefix = time.strftime("match_%Y%m%d_%H%M%S")
                log = MatchLogger(logs_dir(), self.mode_id, prefix=prefix)
                self._emit("log", level="dim", text="recording to %s" % log.path)
            except OSError as exc:
                self._emit("log", level="err", text="log file: %s" % exc)

        self._emit("log", level="ok",
                   text="session started \u00b7 %s \u00b7 %s" % (mode.name, song.name))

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
        match_len = MODE_SECONDS.get(self.mode_id, 150.0)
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
                self._emit("frame", **self._snapshot(bot, detector, movement,
                                                     elapsed, frame, match_len))
                last_report = now
                if bot.stats.exceptions:
                    self._emit("log", level="err",
                               text="playstyle error: %s" % bot.stats.last_error)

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
        self._emit("log", level="dim",
                   text="session stopped \u00b7 %d frames \u00b7 %d actions"
                        % (bot.stats.frames, bot.stats.actions))
        self._emit("stopped", summary=summary)

    def _snapshot(self, bot, detector, movement, elapsed, frame, match_len):
        world = bot.api.world
        player = world.player_pos
        objective = bot.api.objective_point
        distance = None
        if player and objective:
            distance = world.to_tiles(math.hypot(objective[0] - player[0],
                                                 objective[1] - player[1]))
        nearest = None
        if player:
            for enemy in world.enemies:
                gap = world.to_tiles(math.hypot(enemy.center[0] - player[0],
                                                enemy.center[1] - player[1]))
                nearest = gap if nearest is None else min(nearest, gap)
        threat = max(0.0, min(1.0, 1.0 - (nearest or 0.0) / 9.0)) if nearest is not None else 0.0
        hp = world.player_hp
        ammo = world.ammo
        pressure = round((1.0 - (hp if hp is not None else 1.0)) * 2.0 + threat, 1)
        return {
            "fps": frame / max(1e-6, elapsed),
            "brawler": bot.actions.get("brawler"),
            "frames": bot.stats.frames,
            "actions": bot.stats.actions,
            "errors": bot.stats.exceptions,
            "uptime": elapsed,
            "stage": bot.stage.stage.value,
            "player": player,
            "enemies": enemy_marks(world),
            "teammates": [m.center for m in world.teammates],
            "aim": bot.last_aim,
            "ball": world.ball,
            "gems": [g.center for g in world.gems],
            "safes": [s.center for s in world.safes],
            "zone": world.zones[0].center if world.zones else None,
            "objective": objective,
            "urgency": bot.api.objective_urgency,
            "distance": distance,
            "threat": threat,
            "pressure": pressure,
            "range": world.tile_px * 8.0,
            "move": movement,
            "goals": detector.goals,
            "gem_count": len(detector.gems),
            "hp": hp,
            "ammo": ammo,
            "super": world.super_charge,
            "clock": bot.api.time_left,
            "match_len": match_len,
        }


# ---------------------------------------------------------------- widgets
class CommandPill(tk.Canvas):
    def __init__(self, master, command):
        super().__init__(master, width=170, height=30, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: command())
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
                         font=(UI, 9))
        T.rounded(self, 118, 7, 163, 23, 5, fill=T.BG, outline=T.LINE)
        self.create_text(140, 15.5, text="Ctrl K", fill=T.DIM, font=(MONO, 7))


class SessionCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        self._note_shown = True
        b = self.body
        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SESSION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED)
        self.badge.pack(side="right")

        row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(6, 0))
        self.state = T.label(row, "Ready", size=20, weight="bold", fg=T.TEXT)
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

        card = T.Panel(b, fill=T.SURFACE2, border=T.LINE, radius=10, pad=8,
                       bg=T.SURFACE, height=52)
        card.pack(fill="x", pady=(8, 0))
        inner = card.body
        avatar = tk.Canvas(inner, width=36, height=36, bg=T.SURFACE2,
                           highlightthickness=0, bd=0)
        avatar.pack(side="left")
        T.rounded(avatar, 1, 1, 35, 35, 9, fill=T.ACCENT_TINT, outline="")
        markart.draw(avatar, 24, 6, 6, color=T.ACCENT)
        names = tk.Frame(inner, bg=T.SURFACE2)
        names.pack(side="left", padx=(10, 0), fill="y")
        self.brawler = tk.Label(names, text="Bull", bg=T.SURFACE2, fg=T.TEXT,
                                font=(UI, 11, "bold"), anchor="w")
        self.brawler.pack(anchor="w")
        self.playstyle = tk.Label(names, text="universal.pyla", bg=T.SURFACE2,
                                  fg=T.DIM, font=(UI, 8), anchor="w")
        self.playstyle.pack(anchor="w")
        goals = tk.Frame(inner, bg=T.SURFACE2)
        goals.pack(side="right")
        self.goals = tk.Label(goals, text="0", bg=T.SURFACE2, fg=T.TEXT,
                              font=(UI, 14, "bold"))
        self.goals.pack(side="left")
        tk.Label(goals, text="GOALS", bg=T.SURFACE2, fg=T.DIM,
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
        self.stop_btn = T.Button(self.buttons, "Stop", app.stop, variant="ghost",
                                 width=100, height=30, icon_name="stop",
                                 bg=T.SURFACE)
        self.stop_btn.pack(side="left", padx=(8, 0))
        tk.Label(self.buttons, text="space", bg=T.SURFACE, fg=T.DIM,
                 font=(MONO, 7)).pack(side="right")
        tk.Label(self.buttons, text="start / stop", bg=T.SURFACE, fg=T.DIM,
                 font=(UI, 7)).pack(side="right", padx=(0, 4))
        self.bind("<Configure>", self._fit_note)

    def _fit_note(self, event):
        """The sandbox note is the first thing to go on a short screen."""
        want = event.height >= 276
        if want == self._note_shown:
            return
        self._note_shown = want
        if want:
            self.note.pack(side="bottom", fill="x", pady=(5, 0),
                           before=self.buttons)
        else:
            self.note.pack_forget()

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
        self.state.configure(text="Running" if live else "Ready")
        self.badge.set("LIVE" if live else "IDLE",
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        self.start_btn.set_enabled(not live)
        self.stop_btn.set_enabled(live)


class SituationCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=12)
        self.app = app
        self._footer_shown = True
        b = self.body
        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "SITUATION", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right")

        mid = tk.Frame(b, bg=T.SURFACE)
        mid.pack(fill="x", pady=(4, 2))
        left = tk.Frame(mid, bg=T.SURFACE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text="OBJECTIVE", bg=T.SURFACE, fg=T.MUTED,
                 font=(UI, 8), anchor="w").pack(anchor="w", pady=(6, 0))
        self.big = tk.Label(left, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                            font=(UI, 22, "bold"), anchor="w")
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

        self.footer = tk.Label(b, text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0",
                               bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
        self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        self.bind("<Configure>", self._fit_footer)

    def _fit_footer(self, event):
        want = event.height >= 268
        if want == self._footer_shown:
            return
        self._footer_shown = want
        if want:
            self.footer.pack(side="bottom", fill="x", pady=(4, 0))
        else:
            self.footer.pack_forget()

    def set_idle(self):
        self.badge.set("IDLE", tone=T.MUTED)
        self.big.configure(text="\u2014")
        self.big_note.configure(text="waiting for a frame")
        for key, meter in self.meters.items():
            meter.set(0.0, "\u2014")
        self.radar.set_state({})
        self.footer.configure(text="Health \u2014  \u00b7  Ammo \u2014  \u00b7  Pressure 0.0")

    def update_from(self, msg):
        self.badge.set("Thinking" if msg.get("stage") == "match" else
                       (msg.get("stage") or "idle").title(), tone=T.OK)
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
        hp = msg.get("hp")
        self.meters["health"].set(hp or 0.0, fmt_pct(hp))
        sup = msg.get("super")
        self.meters["super"].set(sup or 0.0, fmt_pct(sup))
        self.radar.set_state({
            "live": True,
            "player": msg.get("player"),
            "enemies": [e[:2] for e in msg.get("enemies") or []],
            "teammates": msg.get("teammates") or [],
            "ball": msg.get("ball"),
            "objective": msg.get("objective"),
            "range": msg.get("range") or 300.0,
        })
        self.footer.configure(text="Health %s  \u00b7  Ammo %s  \u00b7  Pressure %.1f"
                                   % (fmt_pct(hp), fmt_ammo(msg.get("ammo")),
                                      msg.get("pressure") or 0.0))


class LiveCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master, pad=16)
        self.app = app
        b = self.body
        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x", pady=(0, 10))
        T.label(head, "LIVE FIELD", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.hint = tk.Label(head, text="simulator", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7))
        self.hint.pack(side="right")
        self.badge = T.Pill(head, "IDLE", tone=T.MUTED, size=7)
        self.badge.pack(side="right", padx=(0, 8))
        self.pitch = Pitch(b)
        self.pitch.pack(fill="both", expand=True)

    def set_live(self, live: bool, fps=None):
        self.badge.set("LIVE" if live else "IDLE", tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2)
        self.hint.configure(text="%d fps" % round(fps) if (live and fps) else
                            ("simulator" if not live else "warming up"))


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
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _):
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
        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x", pady=(0, 8))
        T.label(head, "QUEUE", size=7, weight="bold", fg=T.DIM).pack(side="left")
        T.Button(head, "Edit", lambda: app.show_page("queue"), variant="quiet",
                 width=54, height=24, font_size=8, bg=T.SURFACE).pack(side="right")

        self.minis = []
        for _ in range(self.ROWS):
            mini = ModeMini(b, app)
            mini.pack(fill="x")
            self.minis.append(mini)

        self.more = tk.Label(b, text="", bg=T.SURFACE, fg=T.ACCENT,
                             font=(UI, 7, "bold"), anchor="w", cursor="hand2")
        self.more.pack(side="bottom", fill="x", pady=(6, 0))
        self.more.bind("<Button-1>", lambda e: app.show_page("queue"))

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
        """The active-mode note only appears when the card has room for it."""
        want = event.height >= 330
        if want and not self._detail_shown:
            self.detail.pack(side="bottom", fill="x", pady=(8, 0))
            self._detail_shown = True
        elif not want and self._detail_shown:
            self.detail.pack_forget()
            self._detail_shown = False

    def refresh(self):
        active = get(self.app.mode_id)
        order = [active] + [m for m in MODES.values() if m.id != active.id]
        for mini, mode in zip(self.minis, order[:self.ROWS]):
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

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _):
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

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _click(self, _):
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


class HistoryRow(tk.Canvas):
    H = 54

    def __init__(self, master):
        super().__init__(master, bg=T.BG, height=self.H, highlightthickness=0, bd=0)
        self.entry = None
        self.bind("<Configure>", lambda e: self._draw())

    def set_entry(self, entry):
        self.entry = entry
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=T.SURFACE, outline=T.LINE_SOFT)
        self.create_text(14, 18, text=self.entry["day"], anchor="w", fill=T.DIM,
                         font=(UI, 7, "bold"))
        self.create_text(14, 35, text=self.entry["time"], anchor="w", fill=T.MUTED,
                         font=(MONO, 8))
        self.create_text(84, 19, text=self.entry["mode"], anchor="w", fill=T.TEXT,
                         font=(UI, 10, "bold"))
        self.create_text(84, 36, text="%s frames  \u00b7  %s" %
                         ("{:,}".format(self.entry["frames"]), fmt_size(self.entry["size"])),
                         anchor="w", fill=T.DIM, font=(MONO, 7))
        self.create_text(w - 90, 19, text=fmt_duration(self.entry["seconds"]),
                         anchor="e", fill=T.TEXT, font=(MONO, 9))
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
        super().__init__(app, bg=T.SURFACE, highlightthickness=1,
                         highlightbackground=T.LINE)
        self.app = app
        self.commands = []
        self.visible_rows = []
        self.selected = 0

        head = tk.Frame(self, bg=T.SURFACE, height=52)
        head.pack(fill="x")
        head.pack_propagate(False)
        search = tk.Canvas(head, width=18, height=18, bg=T.SURFACE,
                           highlightthickness=0)
        search.pack(side="left", padx=(18, 0))
        T.icon(search, "search", 9, 9, size=15, color=T.MUTED)
        self.entry = tk.Entry(head, bg=T.SURFACE, fg=T.TEXT, insertbackground=T.ACCENT,
                              relief="flat", bd=0, highlightthickness=0,
                              font=(UI, 11))
        self.entry.pack(side="left", fill="both", expand=True, padx=(10, 14), pady=12)
        self.entry.bind("<KeyRelease>", self._refresh)
        self.entry.bind("<Return>", self._run_selected)
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Escape>", lambda e: app.close_palette())
        tk.Frame(self, bg=T.LINE_SOFT, height=1).pack(fill="x")

        self.list = tk.Frame(self, bg=T.SURFACE)
        self.list.pack(fill="both", expand=True, pady=6)
        self.hint = tk.Label(self, text="Type to filter  \u00b7  \u2191\u2193 to move  \u00b7  "
                                        "Enter to run  \u00b7  Esc to close",
                             bg=T.SURFACE, fg=T.DIM, font=(UI, 7), anchor="w")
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

    def open(self):
        self.build_commands()
        self.entry.delete(0, "end")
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
                        font=(UI, 9), anchor="w")
        text.pack(side="left", padx=(12, 0))
        tag = tk.Label(row, text=hint, bg=row.cget("bg"), fg=T.DIM,
                       font=(MONO, 7), anchor="e")
        tag.pack(side="right", padx=12)
        for widget in (row, text, tag):
            widget.bind("<Button-1>", lambda e, r=run: self._run(r))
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


# ---------------------------------------------------------------- pages
class DashboardPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        self.grid_columnconfigure(0, weight=5, uniform="dash")
        self.grid_columnconfigure(1, weight=3, uniform="dash")
        pad = 12
        self.grid_rowconfigure(0, minsize=256, weight=1)
        self.grid_rowconfigure(1, minsize=76)
        self.grid_rowconfigure(2, weight=2, minsize=256)

        self.session = SessionCard(self, app)
        self.session.grid(row=0, column=0, sticky="nsew", padx=(pad, 6), pady=(pad, 0))
        app.session_card = self.session

        self.situation = SituationCard(self, app)
        self.situation.grid(row=0, column=1, sticky="nsew", padx=(6, pad), pady=(pad, 0))
        app.situation_card = self.situation

        stats = tk.Frame(self, bg=T.BG)
        stats.grid(row=1, column=0, columnspan=2, sticky="nsew",
                   padx=(pad, pad), pady=(8, 0))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1, uniform="stat")
        self.fps = T.StatCard(stats, "Frame rate", "0", spark=True)
        self.frames = T.StatCard(stats, "Frames", "0")
        self.actions = T.StatCard(stats, "Actions", "0")
        self.errors = T.StatCard(stats, "Errors", "0")
        stats.grid_rowconfigure(0, weight=1)
        for i, card in enumerate((self.fps, self.frames, self.actions, self.errors)):
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
        app.stat_cards = (self.fps, self.frames, self.actions, self.errors)

        self.live = LiveCard(self, app)
        self.live.grid(row=2, column=0, sticky="nsew", padx=(pad, 6), pady=(8, pad))
        app.pitch = self.live.pitch
        app.live_card = self.live

        self.queue = QueueCard(self, app)
        self.queue.grid(row=2, column=1, sticky="nsew", padx=(6, pad), pady=(8, pad))
        app.queue_card = self.queue
        self.queue.refresh()


class QueuePage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self, bg=T.BG)
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=pad, pady=(pad, 4))
        left = tk.Frame(head, bg=T.BG)
        left.pack(side="left")
        T.label(left, "MODES", size=7, weight="bold", fg=T.DIM).pack(anchor="w")
        T.label(left, "Pick the win condition. The brain is the same file.",
                size=9, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        self.count = T.Pill(head, "%d modes" % len(MODES), tone=T.MUTED)
        self.count.pack(side="right", pady=(4, 0))

        grid = tk.Frame(self, bg=T.BG)
        grid.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=pad, pady=(6, pad))
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1, uniform="modes")
        for i in range(10):
            grid.grid_rowconfigure(i, weight=1, uniform="modes")
        self.rows = []
        items = list(MODES.values())
        for index, mode in enumerate(items):
            row = ModeRow(grid, app)
            row.grid(row=index % 10, column=index // 10, sticky="nsew",
                     padx=(0, 5) if index // 10 == 0 else (5, 0), pady=3)
            row.set_mode(mode, mode.id == app.mode_id)
            self.rows.append(row)

    def refresh(self):
        for row in self.rows:
            if row.mode is not None:
                row.set_mode(row.mode, row.mode.id == self.app.mode_id)


class PlaystylesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self, bg=T.BG)
        head.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad, 4))
        left = tk.Frame(head, bg=T.BG)
        left.pack(side="left")
        T.label(left, "FILES", size=7, weight="bold", fg=T.DIM).pack(anchor="w")
        T.label(left, "The active file is loaded once, at the start of a session.",
                size=9, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        T.Button(head, "Reload", app.reload_playstyles, variant="ghost", width=96,
                 height=30, icon_name="refresh", font_size=8).pack(side="right",
                                                                  pady=(4, 0))
        T.Button(head, "Open folder", app.open_playstyles, variant="quiet", width=102,
                 height=30, icon_name="folder", font_size=8).pack(side="right",
                                                                  pady=(4, 0))

        self.list = tk.Frame(self, bg=T.BG)
        self.list.grid(row=1, column=0, sticky="nsew", padx=pad, pady=(4, 0))
        self.note = tk.Label(self, text="", bg=T.BG, fg=T.DIM, font=(UI, 7),
                             anchor="w", justify="left")
        self.note.grid(row=2, column=0, sticky="ew", padx=pad, pady=(8, pad))
        self.note.bind("<Configure>", self._wrap_note)
        self.rows = []

    def _wrap_note(self, event):
        width = max(200, event.width - 4)
        if int(self.note.cget("wraplength")) != width:
            self.note.configure(wraplength=width)

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries = list_playstyles()
        active = os.path.abspath(self.app.playstyle_file)
        for entry in entries:
            row = PlaystyleRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry, os.path.abspath(entry["path"]) == active)
            self.rows.append(row)
        bundled = playstyles_dirs()[0]
        self.note.configure(
            text="Sandboxed: no imports, no files, no network. Drop a .pyla in "
                 "%s and hit reload. Bundled files live in %s."
                 % (playstyles_dirs()[1], bundled))


class HistoryPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        head = tk.Frame(self, bg=T.BG)
        head.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad, 4))
        left = tk.Frame(head, bg=T.BG)
        left.pack(side="left")
        T.label(left, "RECORDINGS", size=7, weight="bold", fg=T.DIM).pack(anchor="w")
        T.label(left, "One JSONL file per session, every third frame.",
                size=9, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        T.Button(head, "Open folder", app.open_logs, variant="ghost", width=108,
                 height=30, icon_name="folder", font_size=8).pack(side="right",
                                                                  pady=(4, 0))

        self.summary = tk.Frame(self, bg=T.BG)
        self.summary.grid(row=1, column=0, sticky="ew", padx=pad, pady=(10, 6))
        self.summary_labels = {}
        for key, label_text in (("sessions", "SESSIONS"), ("time", "RECORDED"),
                                ("frames", "FRAMES"), ("disk", "ON DISK")):
            block = tk.Frame(self.summary, bg=T.BG)
            block.pack(side="left", padx=(0, 34))
            value = tk.Label(block, text="\u2014", bg=T.BG, fg=T.TEXT,
                             font=(UI, 18, "bold"), anchor="w")
            value.pack(anchor="w")
            T.label(block, label_text, size=7, weight="bold", fg=T.DIM).pack(anchor="w")
            self.summary_labels[key] = value

        self.list = tk.Frame(self, bg=T.BG)
        self.list.grid(row=2, column=0, sticky="nsew", padx=pad, pady=(0, 6))
        self.empty = tk.Label(self, text="No sessions recorded yet \u2014 press Start "
                                         "on the dashboard.",
                              bg=T.BG, fg=T.MUTED, font=(UI, 9))
        self.rows = []

    def on_show(self):
        self.reload()

    def reload(self):
        for row in self.rows:
            row.destroy()
        self.rows = []
        entries, totals = scan_history(limit=7)
        self.summary_labels["sessions"].configure(text=str(totals["sessions"]))
        self.summary_labels["time"].configure(text=fmt_duration(totals["seconds"]))
        self.summary_labels["frames"].configure(
            text="{:,.0f}".format(totals["frames"]).replace(",", " "))
        self.summary_labels["disk"].configure(text=fmt_size(totals["size"]))
        if not entries:
            self.empty.pack(in_=self.list, pady=24)
        else:
            self.empty.pack_forget()
        for entry in entries:
            row = HistoryRow(self.list)
            row.pack(fill="x", pady=2)
            row.set_entry(entry)
            self.rows.append(row)


class LogsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self, bg=T.BG)
        head.grid(row=0, column=0, sticky="ew", padx=pad, pady=(pad, 8))
        left = tk.Frame(head, bg=T.BG)
        left.pack(side="left")
        T.label(left, "SESSION LOG", size=7, weight="bold", fg=T.DIM).pack(anchor="w")
        T.label(left, "Written while the engine runs, newest at the bottom.",
                size=9, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        T.Button(head, "Clear", app.clear_log, variant="quiet", width=72, height=30,
                 font_size=8).pack(side="right", pady=(4, 0))
        T.Button(head, "Open folder", app.open_logs, variant="ghost", width=108,
                 height=30, icon_name="folder", font_size=8).pack(side="right",
                                                                  pady=(4, 0))

        wrap = tk.Frame(self, bg=T.BG)
        wrap.grid(row=1, column=0, sticky="nsew", padx=pad, pady=(0, pad))
        panel = T.Panel(wrap, pad=2)
        panel.pack(fill="both", expand=True)
        self.text = tk.Text(panel.body, bg=T.SURFACE, fg=T.MUTED, bd=0, relief="flat",
                            highlightthickness=0, font=(MONO, 9), padx=14, pady=12,
                            wrap="word", insertbackground=T.BG, state="disabled",
                            selectbackground=T.SURFACE3)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("ok", foreground=T.OK)
        self.text.tag_configure("err", foreground=T.BAD)
        self.text.tag_configure("dim", foreground=T.DIM)
        self.text.tag_configure("txt", foreground=T.MUTED)


class BrawlerCard(tk.Canvas):
    """One roster cell: role tint, name, match and the pin mark."""

    def __init__(self, master, brawler, app):
        super().__init__(master, width=118, height=58, bg=T.BG,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.brawler = brawler
        self.app = app
        self.match = 0
        self.best = False
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: app.set_pinned(brawler.id))

    def _enter(self, _event):
        self._hover = True
        self._draw()

    def _leave(self, _event):
        self._hover = False
        self._draw()

    def set_match(self, match, best=False):
        self.match = int(match)
        self.best = bool(best)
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
        fill = T.mix(T.SURFACE, color, 0.13) if current else (
            T.SURFACE2 if self._hover else T.SURFACE)
        border = color if current else (T.LINE if self._hover else T.LINE_SOFT)
        T.rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 10, fill=fill, outline=border)
        T.rounded(self, 9, h / 2 - 15, 39, h / 2 + 15, 9,
                  fill=T.mix(T.SURFACE2, color, 0.22), outline="")
        self.create_text(24, h / 2, text=self.brawler.initials, fill=color,
                         font=(UI, 9, "bold"))
        self.create_text(48, h / 2 - 12, text=fit(self.brawler.name, w - 84, 9,
                                                  "bold"),
                         anchor="w", fill=T.TEXT, font=(UI, 9, "bold"))
        self.create_text(w - 11, h / 2 - 12,
                         text=("%d%%" % self.match) if self.match else "\u2014",
                         anchor="e",
                         fill=T.ACCENT if self.best else T.MUTED,
                         font=(MONO, 7, "bold"))
        self.create_text(48, h / 2 + 3, text=ROLE_LABEL[role],
                         anchor="w", fill=T.MUTED, font=(UI, 7))
        bar_w = 42
        x0 = w - 11 - bar_w
        T.rounded(self, x0, h / 2 + 12, w - 11, h / 2 + 16, 2,
                  fill=T.SURFACE3, outline="")
        if self.match:
            T.rounded(self, x0, h / 2 + 12, x0 + bar_w * self.match / 100.0,
                      h / 2 + 16, 2, fill=color, outline="")
        if pinned:
            self.create_oval(34, 8, 42, 16, fill=T.SURFACE, outline="")
            T.icon(self, "star", 38, 12, size=8, color=T.ACCENT, width=1.1)


class BrawlersPage(tk.Frame):
    """The pick, why it won, and the whole roster as one tap-away grid."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.hero = T.Panel(self, pad=16)
        self.hero.pack(fill="x", padx=pad, pady=(pad, 6))
        b = self.hero.body

        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, "AUTO PICK", size=7, weight="bold", fg=T.DIM).pack(side="left")
        self.toggle = T.Toggle(head, app.autopick, app.set_autopick)
        self.toggle.pack(side="right")
        self.badge = T.Pill(head, "AUTO", tone=T.OK)
        self.badge.pack(side="right", padx=(0, 10))
        self.unpin = T.Button(head, "Unpin", lambda: app.set_pinned(""),
                              variant="ghost", width=64, height=24,
                              font_size=7, bg=T.SURFACE)

        row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(7, 0))
        self.tile = tk.Canvas(row, width=58, height=58, bg=T.SURFACE,
                              highlightthickness=0, bd=0)
        self.tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(12, 0), fill="y")
        self.name = tk.Label(names, text="", bg=T.SURFACE, fg=T.TEXT,
                             font=(UI, 19, "bold"), anchor="w")
        self.name.pack(anchor="w")
        self.role = tk.Label(names, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=(UI, 8), anchor="w")
        self.role.pack(anchor="w")
        self.why = tk.Label(names, text="", bg=T.SURFACE, fg=T.DIM,
                            font=(UI, 8), anchor="w")
        self.why.pack(anchor="w", pady=(2, 0))
        right = tk.Frame(row, bg=T.SURFACE)
        right.pack(side="right")
        self.match = tk.Label(right, text="", bg=T.SURFACE, fg=T.ACCENT,
                              font=(UI, 26, "bold"), anchor="e")
        self.match.pack(anchor="e")
        self.fit_note = tk.Label(right, text="", bg=T.SURFACE, fg=T.MUTED,
                                 font=(UI, 8), anchor="e")
        self.fit_note.pack(anchor="e")
        self.next = tk.Label(right, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="e")
        self.next.pack(anchor="e", pady=(2, 0))

        self.hint = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="w")
        self.hint.pack(fill="x", pady=(7, 0))
        self.note = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=(UI, 7), anchor="w")
        self.note.pack(fill="x", pady=(2, 0))
        # A packed Panel sizes from its canvas: without this the hero is 1 px.
        self.hero.fit()

        self.roster = tk.Frame(self, bg=T.BG)
        self.roster.pack(fill="x", padx=pad, pady=(6, pad))
        for index in range(6):
            self.roster.grid_columnconfigure(index, weight=1, uniform="col")
            self.roster.grid_rowconfigure(index, weight=0, minsize=58)
        self.cards = []
        self.by_id = {}
        for brawler in app.picker.roster:
            card = BrawlerCard(self.roster, brawler, app)
            self.cards.append(card)
            self.by_id[brawler.id] = card
        self._pad = pad
        self._row_h = 0
        self.bind("<Configure>", self._resize)
        self.refresh()

    def _resize(self, event):
        """Keep the grid a readable width and height on a large monitor."""
        pad = max(18, (event.width - 1200) // 2)
        if pad != self._pad:
            self._pad = pad
            self.hero.pack_configure(padx=pad)
            self.roster.pack_configure(padx=pad)
        hero_h = self.hero.winfo_height()
        if hero_h <= 1:
            hero_h = self.hero.winfo_reqheight()
        available = max(0, event.height - hero_h - 44)
        row_h = max(56, min(92, (available - 30) // 6))
        if row_h != self._row_h:
            self._row_h = row_h
            for index in range(6):
                self.roster.grid_rowconfigure(index, weight=0, minsize=row_h)

    def refresh(self):
        pick = self.app.pick
        mode = get(self.app.mode_id)
        color = ROLE_COLOR[pick.brawler.role]
        self.name.configure(text=pick.name)
        self.role.configure(text="%s  \u00b7  %s"
                            % (ROLE_LABEL[pick.brawler.role],
                               REACH_LABEL[pick.brawler.reach]))
        self.why.configure(text=("Why: " + pick.why) if pick.why else "")
        self.match.configure(text="%d%%" % pick.match)
        self.fit_note.configure(
            text="%s for %s" % ("match" if pick.confident else "closest match",
                                mode.name))
        alternatives = self.app.picker.alternatives(mode.id, 2, skip=pick.id)
        self.next.configure(text="Next   " + "   ".join(
            "%s %d%%" % (brawler.name, match)
            for match, _score, brawler in alternatives))
        if pick.pinned:
            self.badge.set("PINNED", tone=T.ACCENT,
                           fill=T.ACCENT_TINT, border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.unpin.pack(side="right", padx=(0, 8), before=self.badge)
        elif pick.manual:
            self.badge.set("MANUAL", tone=T.MUTED, fill=T.SURFACE2, border=T.LINE)
            self.unpin.pack_forget()
        else:
            self.badge.set("BEST FIT" if pick.confident else "BEST AVAILABLE",
                           tone=T.OK if pick.confident else T.MUTED,
                           fill=T.mix(T.SURFACE, T.OK, 0.10)
                           if pick.confident else T.SURFACE2,
                           border=T.mix(T.LINE, T.OK, 0.35)
                           if pick.confident else T.LINE)
            self.unpin.pack_forget()
        if not self.app.autopick:
            hint = ("Auto pick is off  \u00b7  Bull plays  \u00b7  tap a brawler "
                    "to turn it back on")
        elif pick.pinned:
            hint = ("Pinned for every mode  \u00b7  tap the same brawler to go "
                    "back to auto")
        else:
            hint = ("Tap a brawler to pin it everywhere  \u00b7  tap it again "
                    "to let the mode choose")
        self.hint.configure(text=hint)
        self.note.configure(
            text="share of this mode's needs, not a win chance  \u00b7  "
                 "sandbox only: the game lobby is not touched")
        self.toggle.set(self.app.autopick)
        self._draw_tile(color)
        for index, (match, _score, brawler) in enumerate(
                self.app.picker.ranked(self.app.mode_id)):
            card = self.by_id[brawler.id]
            card.grid(row=index // 6, column=index % 6, sticky="nsew",
                      padx=3, pady=3)
            card.set_match(match, best=index == 0)

    def _draw_tile(self, color):
        self.tile.delete("all")
        T.rounded(self.tile, 0.5, 0.5, 57.5, 57.5, 12,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        self.tile.create_text(29, 29, text=self.app.pick.brawler.initials,
                              fill=color, font=(UI, 16, "bold"))


class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.BG)
        self.app = app
        pad = 18
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(0, weight=1)

        left = self.left = tk.Frame(self, bg=T.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(pad, 6), pady=(pad, pad))
        right = self.right = tk.Frame(self, bg=T.BG)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, pad), pady=(pad, pad))

        session = T.Panel(left, pad=18)
        session.pack(fill="x")
        self._title(session.body, "SESSION")
        self.record = SettingRow(session.body, "Record every session",
                                 "JSONL in the data folder")
        self.record.attach(T.Toggle(self.record, app.recording, app.set_recording))
        self.brawler_row = SettingRow(session.body, "Brawler", "Auto pick")
        self.brawler_row.attach(T.Button(self.brawler_row, "Change",
                                         lambda: app.show_page("brawlers"),
                                         variant="ghost", width=78, height=28,
                                         font_size=8, bg=T.SURFACE))
        self.mode_row = SettingRow(session.body, "Default mode", "")
        self.mode_row.attach(T.Button(self.mode_row, "Change",
                                      lambda: app.show_page("queue"),
                                      variant="ghost", width=78, height=28,
                                      font_size=8, bg=T.SURFACE))
        self.playstyle_row = SettingRow(session.body, "Active playstyle", "")
        self.playstyle_row.attach(T.Button(self.playstyle_row, "Change",
                                           lambda: app.show_page("playstyles"),
                                           variant="ghost", width=78, height=28,
                                           font_size=8, bg=T.SURFACE))

        playstyle = T.Panel(left, pad=18)
        playstyle.pack(fill="x", pady=(12, 0))
        self._title(playstyle.body, "PLAY FILE")
        self.play_name = tk.Label(playstyle.body, text="", bg=T.SURFACE, fg=T.TEXT,
                                  font=(UI, 11, "bold"), anchor="w")
        self.play_name.pack(anchor="w")
        self.play_desc = T.label(playstyle.body, "", size=8, fg=T.MUTED,
                                 wraplength=410)
        self.play_desc.pack(anchor="w", pady=(2, 0))
        T.label(playstyle.body, "Sandboxed: no imports, no files, no network. Loaded "
                               "once at session start.", size=7, fg=T.DIM).pack(
            anchor="w", pady=(6, 0))
        play_row = tk.Frame(playstyle.body, bg=T.SURFACE)
        play_row.pack(fill="x", pady=(10, 0))
        T.Button(play_row, "Open folder", app.open_playstyles, variant="ghost",
                 width=106, height=28, font_size=8, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(play_row, "Change", lambda: app.show_page("playstyles"),
                 variant="quiet", width=80, height=28, font_size=8,
                 bg=T.SURFACE).pack(side="left", padx=(6, 0))

        shortcuts = T.Panel(left, pad=18)
        shortcuts.pack(fill="x", pady=(12, 0))
        self._title(shortcuts.body, "SHORTCUTS")
        for keys, action in (("Space", "start / stop the session"),
                             ("Ctrl K", "commands, pages and every mode"),
                             ("Esc", "close the command palette")):
            row = tk.Frame(shortcuts.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=keys, bg=T.SURFACE2, fg=T.MUTED,
                     font=(MONO, 7), padx=7, pady=2).pack(side="left")
            T.label(row, action, size=8, fg=T.MUTED).pack(side="left", padx=(10, 0))

        engine = T.Panel(right, pad=18)
        engine.pack(fill="x")
        self._title(engine.body, "ENGINE")
        self.engine_rows = {}
        for key, label_text in (("simulator", "Simulator"),
                                ("capture", "Screen capture"),
                                ("detector", "Detector model"),
                                ("device", "Device")):
            row = tk.Frame(engine.body, bg=T.SURFACE)
            row.pack(fill="x", pady=4)
            self.engine_rows[key] = T.label(row, label_text, size=9, fg=T.MUTED)
            self.engine_rows[key].pack(side="left")
            self.engine_rows[key + "_state"] = T.label(row, "\u2014", size=8,
                                                       fg=T.DIM)
            self.engine_rows[key + "_state"].pack(side="right")

        data = T.Panel(right, pad=18)
        data.pack(fill="x", pady=(12, 0))
        self._title(data.body, "DATA")
        self.logs_path = T.label(data.body, logs_dir(), size=8, fg=T.MUTED,
                                 wraplength=400)
        self.logs_path.pack(anchor="w", pady=(2, 0))
        row = tk.Frame(data.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(10, 0))
        T.Button(row, "Open logs", app.open_logs, variant="ghost", width=96,
                 height=28, font_size=8, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(row, "Open data", app.open_data, variant="quiet", width=92,
                 height=28, font_size=8, bg=T.SURFACE).pack(side="left", padx=(6, 0))

        about = T.Panel(right, pad=18)
        about.pack(fill="x", pady=(12, 0))
        self._title(about.body, "ABOUT")
        tk.Label(about.body, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=(UI, 11, "bold"), anchor="w").pack(anchor="w")
        T.label(about.body, "MIT licensed \u00b7 screen only \u00b7 no game files modified",
                size=8, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        T.label(about.body, "Automating Brawl Stars breaks Supercell's terms and can "
                           "get the account banned. Use an account you can lose.",
                size=7, fg=T.DIM, wraplength=400).pack(anchor="w", pady=(6, 0))
        T.Button(about.body, "GitHub", app.open_repo, variant="quiet", width=84,
                 height=28, font_size=8, icon_name="code",
                 bg=T.SURFACE).pack(anchor="w", pady=(8, 0))

        for panel in (session, playstyle, shortcuts, engine, data, about):
            panel.fit()

    @staticmethod
    def _title(parent, text):
        T.label(parent, text, size=7, weight="bold", fg=T.DIM).pack(anchor="w",
                                                                    pady=(0, 4))

    def on_show(self):
        mode = get(self.app.mode_id)
        self.mode_row.set("%s \u00b7 %s" % (mode.name, mode.team))
        self.playstyle_row.set(os.path.basename(self.app.playstyle_file))
        try:
            meta, _code = read_meta(self.app.playstyle_file)
        except OSError:
            meta = {}
        self.play_name.configure(text=str(meta.get("name") or
                                          os.path.basename(self.app.playstyle_file)))
        description = str(meta.get("description") or "No description in the header.")
        self.play_desc.configure(text=fit(description, 400, 8))
        self.record.control.set(self.app.recording)
        pick = self.app.pick
        state = ("Pinned" if pick.pinned
                 else ("Auto" if self.app.autopick else "Manual"))
        self.brawler_row.set("%s \u00b7 %s \u00b7 %d%% match"
                             % (state, pick.name, pick.match))
        self.logs_path.configure(text=logs_dir())
        states = engine_status()
        for key, (ok, value) in states.items():
            self.engine_rows[key + "_state"].configure(
                text=value, fg=T.OK if ok else T.DIM)


# ---------------------------------------------------------------- app
class App(tk.Tk):
    def __init__(self, mode_id: str | None = None, *, persist: bool = True,
                 hidden: bool = False):
        super().__init__()
        if hidden:
            # Withdraw before the first update: building the shell calls
            # update_idletasks, which would map a visible window for a moment.
            self.withdraw()
        dpi_aware()
        self.title(APP_NAME)
        self.geometry("1320x860")
        self.minsize(1120, 700)
        self.configure(bg=T.BG)
        dark_title_bar(self)

        self._persist = persist
        self.settings = load_settings()
        override = mode_id is not None
        chosen = mode_id or self.settings.get("mode") or DEFAULT_MODE
        self.mode_id = chosen if chosen in MODES else DEFAULT_MODE
        self.playstyle_file = resolve_playstyle(self.settings.get("playstyle", ""))
        self.recording = bool(self.settings.get("record", True))
        self.picker = Picker()
        self.autopick = bool(self.settings.get("autopick", True))
        self.pinned = str(self.settings.get("pinned") or "") if self.autopick else ""
        if self.pinned not in BY_ID:
            self.pinned = ""
        # Do not keep a pin in the file that the running app is ignoring.
        self.settings["pinned"] = self.pinned
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick)

        self.events: queue.Queue = queue.Queue()
        self.runner: Runner | None = None
        self.session = 0
        self.snaps: list = []
        self.view: dict = {}
        self.trail: list = []
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.goal_at = -10.0
        self.goals = 0
        self.draws = 0
        self.palette_open = False
        self._summarized = False
        self._ui_at = 0.0
        self._pulse_at = 0.0
        self._ticks = 0
        self._stop_event = threading.Event()

        self._build_shell()
        self._build_pages()
        self.show_page("dashboard")
        self._apply_mode(self.mode_id, restart=False, save=not override)
        self.palette = CommandPalette(self)

        icon = asset_path("assets", "icon.png")
        if os.path.exists(icon):
            try:
                self._icon = tk.PhotoImage(file=icon)
                self.iconphoto(True, self._icon)
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<space>", self._space)
        self.bind_all("<Control-k>", lambda e: self.toggle_palette())
        self.bind("<Escape>", lambda e: self.palette_open and self.close_palette())
        self._poll_job = self.after(60, self._poll)
        self._tick_job = self.after(16, self._tick)

    # ---------- shell ----------
    def _build_shell(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        rail = tk.Frame(self, bg=T.RAIL, width=238)
        rail.grid(row=0, column=0, sticky="ns")
        rail.grid_propagate(False)
        rail.pack_propagate(False)   # its children are packed: keep 238 px
        tk.Frame(self, bg=T.LINE, width=1).grid(row=0, column=0, sticky="nse")

        brand = tk.Frame(rail, bg=T.RAIL)
        brand.pack(fill="x", padx=18, pady=(18, 12))
        mark = tk.Canvas(brand, width=40, height=40, bg=T.RAIL, highlightthickness=0)
        mark.pack(side="left")
        T.rounded(mark, 1, 1, 39, 39, 10, fill=T.ACCENT_TINT, outline=T.LINE)
        markart.draw(mark, 26, 7, 7, color=T.ACCENT)
        names = tk.Frame(brand, bg=T.RAIL)
        names.pack(side="left", padx=(10, 0))
        tk.Label(names, text=APP_NAME, bg=T.RAIL, fg=T.TEXT,
                 font=(UI, 14, "bold"), anchor="w").pack(anchor="w")
        tk.Label(names, text="Brawl Stars", bg=T.RAIL, fg=T.DIM,
                 font=(UI, 8), anchor="w").pack(anchor="w")

        T.label(rail, "WORKSPACE", size=7, weight="bold", fg=T.DIM).pack(
            anchor="w", padx=22, pady=(10, 6))
        self.nav = {}
        for key, label_text, icon_name in NAV:
            badge = ""
            if key == "queue":
                badge = str(len(MODES))
            item = T.NavItem(rail, icon_name, label_text,
                             lambda k=key: self.show_page(k), badge=badge)
            item.pack(fill="x", padx=10, pady=1)
            self.nav[key] = item

        bottom = tk.Frame(rail, bg=T.RAIL)
        bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 12))
        card = T.Panel(bottom, fill=T.SURFACE, border=T.LINE, radius=11, pad=11,
                       bg=T.RAIL, height=58)
        card.pack(fill="x")
        inner = card.body
        tiny = tk.Canvas(inner, width=26, height=26, bg=T.SURFACE,
                         highlightthickness=0)
        tiny.pack(side="left")
        markart.draw(tiny, 26, 0, 0, color=T.ACCENT)
        copy = tk.Frame(inner, bg=T.SURFACE)
        copy.pack(side="left", padx=(8, 0))
        tk.Label(copy, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=(UI, 8, "bold"), anchor="w").pack(anchor="w")
        self.rail_state = tk.Label(copy, text="Idle", bg=T.SURFACE, fg=T.MUTED,
                                   font=(UI, 7), anchor="w")
        self.rail_state.pack(anchor="w")
        self.rail_dot = tk.Canvas(inner, width=12, height=12, bg=T.SURFACE,
                                  highlightthickness=0)
        self.rail_dot.pack(side="right")
        self.rail_dot.create_oval(3, 3, 9, 9, fill=T.MUTED, outline="",
                                  tags="dot")

        self._link(bottom, "code", "Source code", self.open_repo).pack(fill="x",
                                                                      pady=(10, 2))
        self._link(bottom, "external", "MIT license",
                   lambda: self._open("https://opensource.org/license/mit")).pack(fill="x")

        main = tk.Frame(self, bg=T.BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        top = tk.Frame(main, bg=T.BG, height=60)
        top.grid(row=0, column=0, sticky="ew")
        top.pack_propagate(False)
        top.grid_columnconfigure(0, weight=1)
        titles = tk.Frame(top, bg=T.BG)
        titles.grid(row=0, column=0, sticky="w", padx=22, pady=(9, 0))
        self.title_lbl = tk.Label(titles, text="Dashboard", bg=T.BG, fg=T.TEXT,
                                  font=(UI, 17, "bold"), anchor="w")
        self.title_lbl.pack(anchor="w")
        self.sub_lbl = tk.Label(titles, text="", bg=T.BG, fg=T.MUTED,
                                font=(UI, 8), anchor="w")
        self.sub_lbl.pack(anchor="w")

        actions = tk.Frame(top, bg=T.BG)
        actions.grid(row=0, column=1, sticky="e", padx=18, pady=(14, 0))
        CommandPill(actions, self.toggle_palette).pack(side="left", padx=(0, 10))
        self.status_pill = T.Pill(actions, "Idle", tone=T.MUTED, dot=False)
        self.status_pill.pack(side="left", padx=(0, 6))
        self.live_dot = tk.Canvas(actions, width=14, height=14, bg=T.BG,
                                  highlightthickness=0)
        self.live_dot.pack(side="left", padx=(0, 12))
        self.live_dot.create_oval(4, 4, 10, 10, fill=T.MUTED, outline="", tags="dot")
        T.IconButton(actions, "power", self.toggle, size=32).pack(side="left")
        tk.Frame(main, bg=T.LINE_SOFT, height=1).grid(row=0, column=0, sticky="sew")

        self.content = tk.Frame(main, bg=T.BG)
        self.content.grid(row=1, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

    def _link(self, parent, icon_name, text, command):
        row = tk.Frame(parent, bg=T.RAIL, cursor="hand2")
        cv = tk.Canvas(row, width=18, height=18, bg=T.RAIL, highlightthickness=0)
        cv.pack(side="left")
        T.icon(cv, icon_name, 9, 9, size=13, color=T.DIM, width=1.4)
        label = tk.Label(row, text=text, bg=T.RAIL, fg=T.DIM, font=(UI, 8),
                         anchor="w")
        label.pack(side="left", padx=(8, 0))
        holder = [cv, label]

        def enter(_):
            T.icon(cv, icon_name, 9, 9, size=13, color=T.MUTED, width=1.4)
            label.configure(fg=T.MUTED)

        def leave(_):
            T.icon(cv, icon_name, 9, 9, size=13, color=T.DIM, width=1.4)
            label.configure(fg=T.DIM)

        for widget in (row, cv, label):
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)
            widget.bind("<Button-1>", lambda e: command())
        return row

    def _build_pages(self):
        self.pages = {
            "dashboard": DashboardPage(self.content, self),
            "queue": QueuePage(self.content, self),
            "brawlers": BrawlersPage(self.content, self),
            "playstyles": PlaystylesPage(self.content, self),
            "history": HistoryPage(self.content, self),
            "logs": LogsPage(self.content, self),
            "settings": SettingsPage(self.content, self),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def show_page(self, key: str):
        if key not in self.pages:
            return
        page = self.pages[key]
        page.tkraise()
        self.current_page = key
        title, sub = PAGE_META[key]
        self.title_lbl.configure(text=title)
        self.sub_lbl.configure(text=sub)
        for name, item in self.nav.items():
            item.set_active(name == key)
        if hasattr(page, "on_show"):
            page.on_show()

    # ---------- actions ----------
    def _space(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle()

    def toggle(self):
        if self.runner:
            self.stop()
        else:
            self.start()

    def start(self):
        if self.runner:
            return
        mode = get(self.mode_id)
        self.session += 1
        self._summarized = False
        self.goals = 0
        self.trail = []
        self.snaps = []
        self.view = {}
        self.shown = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.targets = {"fps": 0.0, "frames": 0.0, "actions": 0.0}
        self.stat_cards[0].set("0")
        self.stat_cards[0].set_label("Frame rate")
        self.stat_cards[1].set("0")
        self.stat_cards[2].set("0")
        self.stat_cards[3].set("0", tone=T.TEXT)
        self.stat_cards[0].spark.clear()
        self.session_card.set_goals(0)
        self.session_card.set_clock("0:00", 0.0)
        self.situation_card.set_idle()
        self._refresh_pick()
        self._log("sandbox \u00b7 no device attached, nothing reaches the game", "dim")
        self._log("starting simulator \u00b7 %s" % mode.name, "dim")
        self._log("%s \u00b7 %s \u00b7 %d%% match"
                  % ("pinned pick" if self.pick.pinned
                     else ("manual pick" if self.pick.manual else "auto pick"),
                     self.pick.name, self.pick.match), "ok")
        stop = threading.Event()
        self._stop_event = stop
        self.runner = Runner(self.mode_id, self.playstyle_file, self.events, stop,
                             record=self.recording, session=self.session,
                             brawler=self.pick.id)
        self.runner.start()
        self._live_ui(True)

    def stop(self):
        if not self.runner:
            return
        self._stop_event.set()
        runner = self.runner
        runner.join(timeout=2.0)
        self.runner = None
        self._live_ui(False)
        self.live_card.set_live(False)

    def _live_ui(self, live: bool):
        self.session_card.set_live(live)
        self.status_pill.set("Running" if live else "Idle",
                             tone=T.OK if live else T.MUTED,
                             fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                             border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        self.rail_state.configure(text="Running" if live else "Idle",
                                  fg=T.MUTED if not live else T.TEXT)
        self.rail_dot.itemconfigure("dot", fill=T.OK if live else T.MUTED)
        self.live_card.set_live(live)
        if not live:
            self.session_card.state.configure(text="Ready")

    def _apply_mode(self, mode_id, restart=True, save=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        self.session_card.set_mode(mode)
        self._refresh_pick()
        self.session_card.set_playstyle(os.path.basename(self.playstyle_file))
        self.queue_card.refresh()
        if hasattr(self, "pages"):
            self.pages["queue"].refresh()
        if save:
            self.settings["mode"] = mode_id
            self._save()
        if restart and self.runner:
            self.stop()
            self.start()

    def set_mode(self, mode_id):
        if mode_id not in MODES:
            return
        self._apply_mode(mode_id)
        if self.current_page == "settings":
            self.pages["settings"].on_show()

    def set_playstyle(self, path):
        if not os.path.isfile(path):
            return
        self.playstyle_file = path
        bundled = os.path.dirname(os.path.abspath(path)) == os.path.abspath(
            playstyles_dirs()[0])
        self.settings["playstyle"] = os.path.basename(path) if bundled else path
        self.session_card.set_playstyle(os.path.basename(path))
        self._save()
        self._log("playstyle set to %s" % os.path.basename(path), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def reload_playstyles(self):
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload()
        self._log("playstyles reloaded", "dim")

    def set_recording(self, value):
        self.recording = bool(value)
        self.settings["record"] = self.recording
        self._save()
        self._log("recording %s" % ("on" if value else "off"), "dim")

    # ---------- auto pick ----------
    def _refresh_pick(self):
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick)
        if hasattr(self, "session_card"):
            self.session_card.set_brawler(self.pick.name)
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None:
            page.refresh()

    def _pick_changed(self):
        """One owner for the side effects of changing the pin or the mode."""
        self.settings["autopick"] = self.autopick
        self.settings["pinned"] = self.pinned
        self._save()
        self._refresh_pick()
        if self.current_page == "settings":
            self.pages["settings"].on_show()
        if self.runner:
            self.stop()
            self.start()

    def set_pinned(self, brawler_id):
        """Pin a brawler for every mode; the same one again clears the pin."""
        brawler_id = str(brawler_id or "")
        if brawler_id and brawler_id not in BY_ID:
            return
        if brawler_id and not self.autopick:
            self.autopick = True          # a tap is a deliberate choice
        self.pinned = "" if self.pinned == brawler_id else brawler_id
        self._pick_changed()
        self._log("pin cleared \u00b7 auto picks again" if not self.pinned
                  else "pinned %s \u00b7 %d%% match" % (self.pick.name,
                                                       self.pick.match), "dim")

    def set_autopick(self, value):
        self.autopick = bool(value)
        if not self.autopick:
            self.pinned = ""
        self._log("auto pick %s" % ("on" if value else "off \u00b7 Bull plays"),
                  "dim")
        self._pick_changed()

    def _save(self):
        if self._persist:
            save_settings(self.settings)

    # ---------- data ----------
    def _poll(self):
        try:
            while True:
                msg = self.events.get_nowait()
                if msg.get("session") not in (None, self.session):
                    continue            # the tail of a session we already replaced
                try:
                    self._handle(msg)
                except Exception as exc:  # one bad frame must not stop the app
                    self._log("ui error: %r" % (exc,), "err")
        except queue.Empty:
            pass
        self._poll_job = self.after(50, self._poll)

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "frame":
            self._frame(msg)
        elif kind == "log":
            self._log(msg.get("text", ""), msg.get("level", "txt"))
        elif kind == "stopped":
            self._finish(msg.get("summary"), msg.get("session"))

    def _frame(self, msg):
        msg["_at"] = time.perf_counter()
        self.snaps.append(msg)
        if len(self.snaps) > 2:
            self.snaps.pop(0)

        self.targets["fps"] = msg["fps"]
        self.targets["frames"] = msg["frames"]
        self.targets["actions"] = msg["actions"]
        self.stat_cards[3].set(msg["errors"],
                               tone=T.BAD if msg["errors"] else T.TEXT)
        self.stat_cards[0].push(msg["fps"])
        self.live_card.set_live(True, msg["fps"])
        self.session_card.set_goals(msg.get("goals", 0))
        clock = msg.get("clock")
        span = msg.get("match_len") or 150.0
        if clock is not None:
            self.session_card.set_clock(fmt_time(clock), 1.0 - clock / span)
        else:
            self.session_card.set_clock(fmt_time(msg.get("uptime")), 0.0)
        clock_note = "of %s" % fmt_time(span) if clock is not None else "session"
        self.session_card.clock_note.configure(text=clock_note)

        now = time.perf_counter()
        if now - self._ui_at >= 0.05:
            self._ui_at = now
            self.situation_card.update_from(msg)

        goals = msg.get("goals", 0)
        if goals != self.goals:
            if goals > self.goals:
                self.goal_at = now
                self._log("goal \u00b7 %d" % goals, "ok")
            self.goals = goals

        ball = msg.get("ball")
        if not ball:
            self.trail = []
        else:
            jump = 0.0
            if self.trail:
                jump = abs(ball[0] - self.trail[-1][0]) + abs(ball[1] - self.trail[-1][1])
            if jump > 120:
                self.trail = [ball]
            elif not self.trail or jump > 10:
                self.trail.append(ball)
                if len(self.trail) > 6:
                    self.trail.pop(0)

    def _finish(self, summary, session=None):
        if session is not None and session != self.session:
            return
        self.runner = None
        self._live_ui(False)
        self.session_card.state.configure(text="Ready")
        if not summary:
            self._log("session ended", "dim")
            return
        if self._summarized:
            return
        self._summarized = True
        frames = summary.get("frames", 0)
        actions = summary.get("actions", 0)
        goals = summary.get("goals", 0)
        avg = summary.get("avg_fps", 0.0)
        self.stat_cards[0].set("%d" % round(avg))
        self.stat_cards[0].set_label("Avg fps")
        self.stat_cards[1].set("{:,}".format(frames))
        self.stat_cards[2].set("{:,}".format(actions))
        self._log("summary \u00b7 %d goal%s \u00b7 %s frames \u00b7 %s actions "
                  "\u00b7 %d avg fps"
                  % (goals, "" if goals == 1 else "s", "{:,}".format(frames),
                     "{:,}".format(actions), round(avg)), "ok")
        if self.current_page == "history":
            self.pages["history"].on_show()

    # ---------- animation ----------
    def _tick(self):
        # Frozen when no session runs: the last drawn frame stays on screen.
        # One bad frame must not stop the animation for the rest of the run.
        try:
            self._ticks += 1
            if self.runner and self.snaps:
                self._ease_view(self.snaps[-1])
                alpha = max(0.0, 1.0 - (time.perf_counter() - self.goal_at) / 1.4)
                self.pitch.set_view(self.view or None, list(self.trail), alpha)
                self.draws += 1
                self._ease_stats()
                if self._ticks % 2 == 0:
                    self.situation_card.radar.rotate(0.09)
                if time.perf_counter() - self._pulse_at > 0.08:
                    self._pulse_at = time.perf_counter()
                    self._pulse()
        finally:
            self._tick_job = self.after(16, self._tick)

    def _ease_view(self, snap):
        keys = ("player", "enemies", "ball", "gems", "safes", "zone",
                "teammates", "aim", "objective")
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

        v["enemies"] = ease_enemies(v.get("enemies") or [],
                                    snap.get("enemies") or [], k=k)

        ball = snap.get("ball")
        if ball and v.get("ball"):
            v["ball"] = glide(v["ball"], ball)
        else:
            v["ball"] = ball

        for key in ("gems", "safes", "zone", "teammates", "aim", "objective"):
            v[key] = snap.get(key)
        v["move"] = snap.get("move", (0.0, 0.0))

    def _ease_stats(self):
        for key, card in (("fps", self.stat_cards[0]), ("frames", self.stat_cards[1]),
                          ("actions", self.stat_cards[2])):
            self.shown[key] += (self.targets[key] - self.shown[key]) * 0.28
            value = int(round(self.shown[key]))
            card.set("{:,}".format(value) if key != "fps" else str(value))

    def _pulse(self):
        if not self.runner:
            return
        wave = 0.5 + 0.5 * math.sin(time.perf_counter() * 4.0)
        self.live_dot.itemconfigure("dot", fill=T.mix(T.MUTED, T.OK, 0.35 + 0.65 * wave))

    # ---------- logging ----------
    def _log(self, text, level="txt"):
        stamp = time.strftime("%H:%M:%S")
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        widget.insert("end", "%s  %s\n" % (stamp, text), level)
        widget.see("end")
        widget.configure(state="disabled")

    def clear_log(self):
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")

    # ---------- folders and links ----------
    def _open(self, path):
        try:
            os.startfile(path)  # noqa: S606 - Explorer for the user's own folder
        except (AttributeError, OSError):
            webbrowser.open(path)

    def open_logs(self):
        self._open(logs_dir())

    def open_data(self):
        self._open(os.path.dirname(settings_path()))

    def open_playstyles(self):
        self._open(playstyles_dirs()[1])

    def open_repo(self):
        webbrowser.open(REPO_URL)

    # ---------- command palette ----------
    def toggle_palette(self):
        if self.palette_open:
            self.close_palette()
        else:
            self.palette.open()

    def close_palette(self):
        self.palette.close()

    def destroy(self):
        for job in (getattr(self, "_poll_job", None),
                    getattr(self, "_tick_job", None)):
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        super().destroy()

    def _close(self):
        if self.runner:
            self._stop_event.set()
            self.runner.join(timeout=1.5)
        self._save()
        self.destroy()


# ---------------------------------------------------------------- support
def engine_status() -> dict:
    """What the app can actually reach, checked instead of promised."""
    status = {}
    status["simulator"] = (True, "active")
    try:
        import mss  # noqa: F401
        status["capture"] = (True, "ready")
    except Exception:
        status["capture"] = (False, "mss not installed")
    models = glob.glob(asset_path("models", "*.onnx"))
    try:
        import onnxruntime  # noqa: F401
        runtime = True
    except Exception:
        runtime = False
    if models and runtime:
        status["detector"] = (True, "%d model(s) on disk" % len(models))
    else:
        status["detector"] = (True, "built-in sim")
    status["device"] = (False, "none \u00b7 sandbox only")
    return status


def list_playstyles() -> list:
    entries = []
    seen = set()
    for folder in playstyles_dirs():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".pyla") or name in seen:
                continue
            path = os.path.join(folder, name)
            try:
                meta, _code = read_meta(path)
                size = os.path.getsize(path)
            except OSError:
                continue
            seen.add(name)
            entries.append({
                "path": path,
                "name": str(meta.get("name") or name[:-5]),
                "description": str(meta.get("description") or ""),
                "author": str(meta.get("author") or "unknown"),
                "date": str(meta.get("date") or ""),
                "size": size,
            })
    return entries


def scan_history(limit: int = 8):
    """Sessions on disk, newest first, plus the totals for the header."""
    files = sorted(glob.glob(os.path.join(logs_dir(), "*.jsonl")),
                   key=lambda p: os.path.getmtime(p), reverse=True)
    totals = {"sessions": len(files), "seconds": 0.0, "frames": 0, "size": 0}
    entries = []
    for path in files[:120]:
        frames = 0
        first = last = None
        mode = None
        try:
            size = os.path.getsize(path)
            for record in read_log(path):
                frames += 1
                stamp = record.get("t")
                if stamp is not None:
                    first = stamp if first is None else first
                    last = stamp
                if mode is None:
                    mode = record.get("mode")
        except (OSError, ValueError):
            continue
        totals["frames"] += frames
        totals["size"] += size
        seconds = (last - first) if (first and last) else 0.0
        totals["seconds"] += seconds
        if len(entries) >= limit:
            continue
        when = time.localtime(os.path.getmtime(path))
        if not mode:
            stem = os.path.basename(path)[:-6]
            parts = stem.split("_", 3)
            mode = parts[3] if len(parts) > 3 else stem
        entries.append({
            "path": path,
            "mode": get(str(mode)).name,
            "day": time.strftime("%b %d", when).upper(),
            "time": time.strftime("%H:%M", when),
            "frames": frames,
            "seconds": seconds,
            "size": size,
        })
    return entries, totals


def run_ui(mode_id: str | None = None, background: bool = False) -> int:
    previous = 0
    if background:
        try:
            previous = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            previous = 0

    app = App(mode_id, hidden=background)
    if background:
        # The window was built withdrawn, so nothing has been on screen yet.
        # Show it minimised without activating, then hand the focus back.
        app.attributes("-alpha", 0.0)
        app.update()
        try:
            hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
            if not hwnd:
                raise OSError("no window frame")
            ctypes.windll.user32.ShowWindow(hwnd, 7)   # SW_SHOWMINNOACTIVE
        except Exception:
            app.deiconify()
            app.iconify()
        app.attributes("-alpha", 1.0)
        if previous:
            try:
                ctypes.windll.user32.SetForegroundWindow(previous)
            except Exception:
                pass
    app.mainloop()
    return 0


# ---------------------------------------------------------------- selftest
def selftest_ui(out_path: str = "ui-selftest.txt") -> int:
    """Build every page headlessly, run a session, write the result."""
    lines = []
    ok = True
    try:
        app = App(DEFAULT_MODE, persist=False, hidden=True)
        app.update_idletasks()
        app.update()
        lines.append("requested: %s" % app.geometry().split("+")[0])
        lines.append("pages: %d  (%s)" % (len(app.pages), ", ".join(app.pages)))
        lines.append("nav items: %d" % len(app.nav))
        if len(app.pages) != 7 or len(app.nav) != 7:
            ok = False
            lines.append("FAIL: a page or a nav item is missing")

        app.show_page("brawlers")
        app.update()
        page = app.pages["brawlers"]
        match, _score, best = app.picker.best("brawl_ball")
        lines.append("brawler cards: %d  pick: %s %d%% match  why: %s"
                     % (len(page.cards), app.pick.name, app.pick.match,
                        app.pick.why))
        if len(page.cards) != len(ROSTER) or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: the brawler grid or the auto pick is not ready")
        app.set_pinned("bull")
        app.update()
        lines.append("pinned: %s  session card: %s"
                     % (app.pick.name, app.session_card.brawler.cget("text")))
        if (not app.pick.pinned or app.pick.id != "bull"
                or app.session_card.brawler.cget("text") != "Bull"):
            ok = False
            lines.append("FAIL: pinning did not reach the pick or the session card")
        app.set_pinned("bull")
        app.update()
        if app.pick.pinned or app.pick.id != best.id:
            ok = False
            lines.append("FAIL: unpinning did not return to the mode's best fit")
        app.show_page("dashboard")
        app.update()

        app.show_page("queue")
        app.update()
        lines.append("queue title: %s  rows: %d"
                     % (app.title_lbl.cget("text"), len(app.pages["queue"].rows)))
        if app.title_lbl.cget("text") != "Queue" or len(app.pages["queue"].rows) != len(MODES):
            ok = False
            lines.append("FAIL: the queue page did not open with one row per mode")
        app.show_page("dashboard")
        app.update()

        # The command palette must filter and run a command.
        app.palette.open()
        app.update()
        app.palette.entry.insert(0, "gem grab")
        app.palette._refresh()
        app.palette._run_selected()
        app.update()
        lines.append("palette mode: %s" % app.mode_id)
        if app.mode_id != "gem_grab" or app.palette_open:
            ok = False
            lines.append("FAIL: the command palette did not select Gem Grab and close")
        app.set_mode("brawl_ball")
        app.update()

        app.start()
        for _ in range(150):
            app.update()
            time.sleep(0.02)
            if app.stat_cards[1].value.cget("text") != "0":
                break
        frames = app.stat_cards[1].value.cget("text")
        lines.append("frames after start: %s" % frames)
        lines.append("session state: %s" % app.session_card.state.cget("text"))
        lines.append("top status: %s" % app.status_pill.text)
        lines.append("situation: objective %s  health %s"
                     % (app.situation_card.big.cget("text"),
                        app.situation_card.meters["health"]._text))
        if frames == "0" or app.session_card.state.cget("text") != "Running":
            ok = False
            lines.append("FAIL: the session did not start")
        lines.append("session brawler: %s" % app.runner.brawler)
        if app.runner.brawler != app.pick.id:
            ok = False
            lines.append("FAIL: the session did not start with the picked brawler")
        if not app.snaps or app.snaps[-1].get("brawler") != app.pick.id:
            ok = False
            lines.append("FAIL: the frame does not carry the picked brawler")
        if app.status_pill.text != "Running":
            ok = False
            lines.append("FAIL: the status pill still says idle")
        if app.situation_card.radar.state.get("player") is None:
            ok = False
            lines.append("FAIL: the radar has no player")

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

        pitch.set_view({"player": (450.0, 400.0), "teammates": [(520.0, 380.0)],
                        "aim": (600.0, 400.0)}, [], 0.0)
        pitch.update_idletasks()
        mates = len(pitch.find_withtag("mate"))
        aims = len(pitch.find_withtag("aim"))
        lines.append("teammate marks: %d  aim marks: %d" % (mates, aims))
        if mates != 2 or aims < 2:
            ok = False
            lines.append("FAIL: the ally or the aim point is not drawn")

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

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(700.0, 350.0, 0.75), (400.0, 300.0, 0.25)]})
        held = [m[2] for m in app.view["enemies"]]
        lines.append("health after reorder: %s" % held)
        if held != [0.25, 0.75]:
            ok = False
            lines.append("FAIL: health followed the index, not the enemy")

        app.view = {"enemies": [(400.0, 300.0, 0.25), (700.0, 350.0, 0.75)]}
        app._ease_view({"enemies": [(404.0, 300.0, 0.25)]})
        rest = app.view["enemies"]
        lines.append("one enemy leaves: %d at x=%.1f"
                     % (len(rest), rest[0][0] if rest else -1.0))
        if len(rest) != 1 or rest[0][2] != 0.25 or rest[0][0] > 402.0:
            ok = False
            lines.append("FAIL: a count change teleported the survivors")

        app.stop()
        app.update()
        lines.append("stop state: %s  top status: %s"
                     % (app.session_card.state.cget("text"), app.status_pill.text))
        if app.session_card.state.cget("text") != "Ready" or app.status_pill.text != "Idle":
            ok = False
            lines.append("FAIL: stopping did not return the app to idle")

        # Pages that read the disk must build with the real folders.
        for page in ("playstyles", "history", "settings", "logs"):
            app.show_page(page)
            app.update()
        lines.append("playstyle rows: %d" % len(app.pages["playstyles"].rows))
        lines.append("history rows: %d" % len(app.pages["history"].rows))
        lines.append("engine: %s" % {k: v[1] for k, v in engine_status().items()})
        if not app.pages["playstyles"].rows:
            ok = False
            lines.append("FAIL: no playstyle was listed")
        if not app.pages["logs"].text.get("1.0", "end").strip():
            ok = False
            lines.append("FAIL: the session wrote nothing to the log page")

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
