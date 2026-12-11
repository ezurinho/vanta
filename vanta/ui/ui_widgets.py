"""The cards, the rows and the pitch: every reading the app draws."""
from __future__ import annotations

import math
import os
import re
import time
import tkinter as tk
import tkinter.font as tkfont

from ..core import mapdata
from ..core.brawlers import BY_ID, ROLE_COLOR
from ..core.format import ammo_pips
from ..core.modes import MODES, get
from ..core.sim import BUSHES, FIELD_H, FIELD_W, WALLS
from . import mark as markart
from . import theme as T
from .map_sizes import MINI_SIZE, ROW_SIZE
from .ui_map import MapThumb
from .ui_tokens import (
    ARENA,
    BAR_TRACK,
    BAR_TRACK_EDGE,
    BODY_HALO,
    CORE_R,
    ENEMY_NUMBER,
    HALO_R,
    PIP_EMPTY,
    STAGE_TONE,
    bar_boxes,
    enemy_tone,
    fit,
    fmt_ammo,
    fmt_count,
    fmt_duration,
    fmt_pct,
    fmt_size,
    fmt_time,
    held_style,
    held_tone,
    hp_tone,
    local_description,
    local_reasons,
    local_role,
    normalise_snap,
)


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

    def __init__(self, master, width=420, height=160, app=None):
        self.app = app
        super().__init__(master, width=width, height=height, bg=T.SURFACE,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.snap = None
        self.trail = []
        self.goal_alpha = 0.0
        # Filled by the live card from the i18n; empty draws nothing.
        self.idle_title = ""
        self.idle_hint = ""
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

        # The arena is one flat surface: the fill and its 1 px edge.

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

        # The blocks are flat: a 1 px outline, no contact shadow.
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
                             fill="", outline=T.mix(ARENA, T.BAD, 0.45),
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
            self.create_text(self.w / 2, 26,
                             text=self.app.t("live.goal") if self.app else "goal",
                             fill=T.mix("#0E1217", T.ACCENT, self.goal_alpha),
                             font=T.font(T.TITLE, "bold", face=T.MONO))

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
                                fill=ENEMY_NUMBER, font=T.font(T.EYEBROW, face=T.MONO),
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
        # The idle field owns its edges: four quiet corner marks say the
        # arena is waiting, not that the canvas failed to paint. They stay
        # inside the rounded arena and scale with it, not with the card.
        s, ox, oy = self._scale()
        if s > 0:
            tone = T.mix(ARENA, T.LINE, 0.55)
            arm = 14 * s
            right = ox + FIELD_W * s - 16
            bottom = oy + FIELD_H * s - 16
            for x, y, dx, dy in ((ox + 16, oy + 16, 1, 1),
                                  (right, oy + 16, -1, 1),
                                  (ox + 16, bottom, 1, -1),
                                  (right, bottom, -1, -1)):
                self.create_line(x, y, x + dx * arm, y, fill=tone)
                self.create_line(x, y, x, y + dy * arm, fill=tone)
        markart.draw(self, 46, self.w / 2 - 23, self.h / 2 - 52, color="#1C222B")
        self.create_text(self.w / 2, self.h / 2 + 8, text=self.idle_title,
                         fill=T.MUTED, font=T.font(T.LABEL, "bold"))
        self.create_text(self.w / 2, self.h / 2 + 30, text=self.idle_hint,
                         fill=T.DIM, font=T.font(T.SMALL))


class _OrphanImageTk:
    def call(self, *args, **kwargs):
        return ""


_ORPHAN_IMAGE_TK = _OrphanImageTk()


class SessionCard(T.Panel):
    # The row's widths: Start is the card's one primary action and the two
    # ghosts beside it are peers, so Pause and Stop share one width. It
    # lives on the card, not in the shared tokens: only this row uses it.
    GHOST_W = 100

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self._note_shown = True
        self._sub_shown = True
        self._map_shown = True
        self._live = False
        self._paused = False
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.card_heading(head, app.t("card.session"), side="left")

        self.badge = T.Pill(head, app.t("badge.idle"), tone=T.MUTED)
        self.badge.pack(side="right")
        # The map is part of the session, not a row that appears only on a
        # tall card: a 30x30 map belongs in the header, beside the badge,
        # so the dashboard always shows where the match is played.
        self.header_map = MapThumb(
            head, app, size=MINI_SIZE, bg=T.SURFACE,
            fill=T.SURFACE2, outline=T.mix(T.LINE, T.ACCENT, 0.25),
            command=app.next_map)
        self.header_map.pack(side="right", padx=(0, 7))

        row = self.row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(6, 0))
        self.state = T.label(row, app.t("home.ready"), size=T.METRIC,
                              weight="bold", fg=T.TEXT)
        self.state.pack(side="left", anchor="s")
        clock = tk.Frame(row, bg=T.SURFACE)
        clock.pack(side="right", anchor="s")
        self.clock = tk.Label(clock, text="0:00", bg=T.SURFACE, fg=T.TEXT,
                              font=T.font(T.DISPLAY, "bold", face=T.MONO), anchor="e")
        self.clock.pack(anchor="e")
        self.clock_note = tk.Label(clock, text=app.t("session.clock"), bg=T.SURFACE,
                                   fg=T.DIM, font=T.font(T.EYEBROW), anchor="e")
        self.clock_note.pack(anchor="e")

        self.sub = T.label(b, "", size=T.SMALL, fg=T.MUTED)
        self.sub.pack(fill="x", pady=(2, 0))
        self._clock_shown = True

        # The header chip already carries the map, so this row keeps the
        # map's name and no second copy of the same picture. A stream reads
        # where the match is played once, not twice on one card.
        self.map_name = tk.Label(b, text="", bg=T.SURFACE,
                                  fg=T.DIM, font=T.font(T.EYEBROW), anchor="w",
                                  cursor="hand2")
        self.map_name.pack(fill="x", pady=(4, 0))
        self.map_name.bind("<Button-1>", lambda e: self.app.next_map())
        self.map_row = self.map_name
        self._map_id = ""

        # A raised pick row on the session card: one clear fill step, no
        # outline, so it reads as an inset instead of a second box.
        mini_fill = T.RAISED
        # The pick's inset sizes from its two lines, not from a guessed
        # constant: at 150% the name is 30 px and the file's line 23, so a
        # fixed 54 cut five pixels off the file and a fixed 56 still cut
        # three. The height follows the two fonts it carries.
        name_line = T.font(T.LABEL, "bold").metrics("linespace") + 2
        file_line = T.font(T.SMALL).metrics("linespace") + 2
        card = self.mini_card = T.Panel(
            b, fill=mini_fill, border=None, radius=T.RADIUS_INSET, pad=4,
            bg=T.SURFACE, height=max(54, 8 + name_line + file_line + 2))
        card.pack(fill="x", pady=(8, 0))
        inner = card.body
        avatar = self.avatar = tk.Canvas(inner, width=36, height=36,
                                        bg=mini_fill, highlightthickness=0,
                                        bd=0)
        avatar.pack(side="left")
        # The pick's own face, not the app's mark: a card that says «Darryl»
        # over the brand reads as a mock-up. The mark stays when the art is
        # missing, so a slot is never blank.
        self._face = None
        self._face_id = ""
        self._draw_face()
        names = tk.Frame(inner, bg=mini_fill)
        names.pack(side="left", padx=(10, 0), fill="y")
        self.brawler = tk.Label(names, text=app.pick.name, bg=mini_fill,
                                fg=T.TEXT,
                                font=T.font(T.LABEL, "bold"), anchor="w")
        self.brawler.pack(anchor="w")
        self.playstyle = tk.Label(names, text=os.path.basename(app.playstyle_file),
                                  bg=mini_fill, fg=T.DIM, font=T.font(T.SMALL),
                                  anchor="w")
        self.playstyle.pack(anchor="w")
        self._playstyle_shown = True
        inner.bind("<Configure>", self._fit_playstyle)
        goals = tk.Frame(inner, bg=mini_fill)
        goals.pack(side="right")
        self.goals = tk.Label(goals, text="0", bg=mini_fill, fg=T.TEXT,
                              font=T.font(T.TITLE, "bold"))
        self.goals.pack(side="left")
        self.goal_word = tk.Label(goals, text=app.t("session.goals"),
                                  bg=mini_fill, fg=T.DIM,
                                  font=T.font(T.EYEBROW, "bold"))
        self.goal_word.pack(side="left", padx=(5, 0))

        # width=1: the card's width decides, not the canvas default.
        self.progress = tk.Canvas(b, height=4, width=1, bg=T.SURFACE,
                                  highlightthickness=0, bd=0)
        self.progress.pack(fill="x", pady=(4, 0))
        self.progress.bind("<Configure>", lambda e: self._draw_progress())
        self._progress = 0.0
        self._progress_now = 0.0
        self._progress_job = None

        self.note = tk.Label(b, text=app.t("session.note"),
                             bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.note.pack(side="bottom", fill="x", pady=(5, 0))
        self.buttons = tk.Frame(b, bg=T.SURFACE)
        self.buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.start_btn = T.Button(self.buttons, app.t("home.start"), app.start,
                                  width=116,
                                  height=T.BUTTON_H, icon_name="play",
                                  bg=T.SURFACE)
        self.start_btn.pack(side="left")
        # The two ghost actions are peers: one width, so the row reads as
        # Start and two equal alternatives instead of three sizes.
        self.pause_btn = T.Button(self.buttons, app.t("action.pause"),
                                  app.toggle_pause, variant="ghost",
                                  width=self.GHOST_W, height=T.BUTTON_H,
                                  icon_name="pause", bg=T.SURFACE)
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = T.Button(self.buttons, app.t("home.stop"),
                                 self._stop_or_close, variant="ghost",
                                 width=self.GHOST_W, height=T.BUTTON_H,
                                 icon_name="stop", bg=T.SURFACE)
        self.stop_btn.pack(side="left", padx=(8, 0))
        # The key is an inset like the one on Home, not a lowercase word:
        # the two shortcuts are the same control and read the same way.
        self.space_hint = tk.Label(
            self.buttons, text=app.t("session.space_hint"), bg=T.SURFACE,
            fg=T.DIM, font=T.font(T.EYEBROW))
        # The key is a control and keeps its own size; the sentence beside
        # it is prose and goes when the row cannot hold both. The key is
        # packed first, so the packer reserves its width instead of cutting
        # the last widget in the row.
        self.space_key = T.Keycap(
            self.buttons, app.t("session.space").lower(),
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.space_key.pack(side="right", pady=(2, 0))
        self.space_hint.pack(side="right", padx=(0, 4), pady=(2, 0))
        self._hint_shown = True
        self.buttons.bind("<Configure>", self._fit_shortcut)
        self.bind("<Configure>", self._fit_note)
        # The first paint is an idle shell too: Pause and Stop are built for
        # a session that does not exist yet, so the card starts them off.
        self.set_live(False)

    def _stop_or_close(self):
        """Stop a live run; close the app when the run cannot be stopped."""
        if not self.app.primary_action():
            self.app.stop()

    def _fit_playstyle(self, event):
        """The file name goes before it is cut through the middle."""
        # The name keeps its own line, so the file keeps its own line: a
        # three-quarter share was enough to show it and not to fit it.
        room = event.height - self.brawler.winfo_reqheight()
        want = room >= self.playstyle.winfo_reqheight()
        if want == self._playstyle_shown:
            return
        self._playstyle_shown = want
        if want:
            self.playstyle.pack(anchor="w")
        else:
            self.playstyle.pack_forget()

    def _fit_shortcut(self, event=None):
        """The key stays whole; the sentence beside it goes without room.

        At 150 % in Spanish the row is 11 px short. The key used to be the
        last widget packed, so the packer cut ESPACIO itself; the key is
        packed first now, and the prose is the one that gives way.
        """
        try:
            room = self.buttons.winfo_width()
            need = (self.start_btn.winfo_reqwidth()
                    + self.pause_btn.winfo_reqwidth()
                    + self.stop_btn.winfo_reqwidth() + 16
                    + self.space_key.winfo_reqwidth() + 4
                    + self.space_hint.winfo_reqwidth())
        except tk.TclError:
            return
        want = room >= need
        if want == self._hint_shown:
            return
        self._hint_shown = want
        if want:
            self.space_hint.pack(side="right", padx=(0, 4), pady=(2, 0))
        else:
            self.space_hint.pack_forget()

    def _fit_note(self, event):
        """The card folds its prose before the packer cuts a control.

        From the quietest line down: the clock's caption, the map's name,
        the note and the mode line. The buttons are never folded: at the
        1120x700 minimum at 150 % the packer used to cut their 30 px to
        26, and the card gives that room back by dropping a caption.
        """
        body = event.height - 2 * self.pad
        # The body's own lines first: the head, the state and the clock,
        # the pick, the progress and the buttons, with their gaps.
        row_h = max(self.state.winfo_reqheight(),
                    self.clock.winfo_reqheight())
        clock_h = max(self.state.winfo_reqheight(),
                      self.clock.winfo_reqheight()
                      + self.clock_note.winfo_reqheight())
        need = (self.head.winfo_reqheight() + 6 + row_h
                + 8 + self.mini_card.winfo_reqheight() + 4
                + self.progress.winfo_reqheight() + 6
                + self.buttons.winfo_reqheight())
        want_clock = body >= need + (clock_h - row_h)
        if want_clock != self._clock_shown:
            self._clock_shown = want_clock
            if want_clock:
                self.clock_note.pack(anchor="e")
            else:
                self.clock_note.pack_forget()
        if want_clock:
            need += clock_h - row_h
        map_h = self.map_row.winfo_reqheight() + 4
        want_map = body >= need + map_h
        if want_map != self._map_shown:
            self._map_shown = want_map
            if want_map:
                self.map_row.pack(fill="x", pady=(4, 0), before=self.mini_card)
            else:
                self.map_row.pack_forget()
        if want_map:
            need += map_h
        note_h = self.note.winfo_reqheight() + 5
        want = body >= need + note_h
        if want != self._note_shown:
            self._note_shown = want
            if want:
                self.note.pack(side="bottom", fill="x", pady=(5, 0),
                               before=self.buttons)
            else:
                self.note.pack_forget()
        if want:
            need += note_h
        # A mode line on the last pixels reads as a cut: the buttons need
        # breathing room under it, not only the space the line itself takes.
        sub_h = self.sub.winfo_reqheight() + 2
        want_sub = body >= need + sub_h + 8
        if want_sub != self._sub_shown:
            self._sub_shown = want_sub
            if want_sub:
                self.sub.pack(fill="x", pady=(2, 0), before=self.mini_card)
            else:
                self.sub.pack_forget()

    def _draw_face(self):
        """The pick's portrait on its tint, or the mark when it is missing."""
        avatar = self.avatar
        avatar.delete("all")
        T.rounded(avatar, 1, 1, 35, 35, 9, fill=T.ACCENT_TINT, outline="")
        if self._face is not None:
            avatar.create_image(18, 18, image=self._face)
        else:
            markart.draw(avatar, 24, 6, 6, color=markart.GOLD)

    def _name_state(self, text, tone):
        """Name a state at once and let its colour settle.

        The label is the session's primary state, so its words cannot wait
        for a fade; only the ink moves. A plain Tk root says no, and then
        the label takes the colour in one frame.
        """
        self.state.configure(text=text)
        fade = getattr(self, "_state_fade", None)
        if fade is None:
            current = self.state.cget("fg")
            fade = self._state_fade = T.ColorFade(current, current, current)
            self._state_job = None
            self.bind("<Destroy>", self._stop_state_fade, add="+")
        fade.to(tone, tone, tone)
        if not getattr(self.app, "animations", False):
            fade.finish()
            self.state.configure(fg=tone)
            return
        if self._state_job is None:
            self._state_job = self.after(16, self._state_step)

    def _state_step(self):
        self._state_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        fade = getattr(self, "_state_fade", None)
        if not alive or fade is None:
            return
        if fade.step():
            self.state.configure(fg=fade.shown[0])
        if fade.left and self._state_job is None:
            self._state_job = self.after(16, self._state_step)

    def _stop_state_fade(self, _event=None):
        job, self._state_job = getattr(self, "_state_job", None), None
        T.cancel(self, job)
        fade = getattr(self, "_state_fade", None)
        if fade is not None:
            fade.finish()
        clock, self._progress_job = getattr(self, "_progress_job", None), None
        T.cancel(self, clock)

    def set_state(self, key, tone=None):
        """The status line in the app's words; `tone` colours it."""
        self._name_state(self.app.t(key), tone or T.TEXT)

    def set_badge(self, key, tone=None, fill=None, border=None):
        """The badge through its key, so no call site writes a literal."""
        self.badge.set(self.app.t(key), tone=tone or T.MUTED, fill=fill,
                       border=border)

    def set_mode(self, mode):
        # The win condition in the reader's words: a card that says
        # «mode.brawl_ball.win» is showing its translation key.
        self.sub.configure(text=fit("%s \u00b7 %s" % (
            mode.name, self.app.t(mode.win)), 540, T.SMALL))

    def set_brawler(self, pick):
        """The pick's name and its face: the card shows who plays."""
        self.brawler.configure(text=pick.name)
        if pick.id == self._face_id:
            return
        self._face_id = pick.id
        self._face = self.app.portrait(pick.id, 34)
        self._draw_face()

    def set_map(self, map_id):
        """The real map of this session, its render and its name."""
        if map_id == self._map_id:
            return
        self._map_id = map_id or ""
        self.header_map.set_map(self._map_id)
        name = ""
        if self._map_id:
            found = mapdata.by_id(self._map_id)
            name = found.name if found is not None else self._map_id
        self.map_name.configure(text=fit(name, 300, T.EYEBROW))

    def set_playstyle(self, label):
        self.playstyle.configure(text=fit(label, 240, T.SMALL))

    def set_clock(self, text, fraction):
        """The clock names the second, its bar eases to it."""
        self.clock.configure(text=text)
        self._progress = max(0.0, min(1.0, fraction))
        if not getattr(self.app, "animations", False):
            self._progress_now = self._progress
            clock, self._progress_job = self._progress_job, None
            T.cancel(self, clock)
            self._draw_progress()
            return
        if self._progress_job is None:
            self._progress_job = self.after(16, self._glide_progress)

    def _glide_progress(self):
        self._progress_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            return
        gap = self._progress - self._progress_now
        if abs(gap) < 0.003:
            self._progress_now = self._progress
        else:
            self._progress_now += gap * 0.28
        self._draw_progress()
        if self._progress_now != self._progress and self._progress_job is None:
            self._progress_job = self.after(16, self._glide_progress)

    def set_goals(self, goals):
        self.goals.configure(text=str(goals))
        self.goal_word.configure(
            text=self.app.t("session.goal" if goals == 1 else "session.goals"))

    def _draw_progress(self):
        cv = self.progress
        cv.delete("all")
        w = cv.winfo_width()
        if w <= 2:
            return
        T.rounded(cv, 0, 1, w, 5, 2, fill=T.SURFACE3, outline="")
        if self._progress_now > 0.01:
            T.rounded(cv, 0, 1, max(3, w * self._progress_now), 5, 2,
                      fill=T.ACCENT, outline="")

    def set_stopping(self):
        """The session is leaving: one state on the card, like the pill."""
        self._name_state(self.app.t("state.stopping"), T.ACCENT)
        self.badge.set(self.app.t("badge.stopping"), tone=T.ACCENT,
                       fill=T.ACCENT_TINT,
                       border=T.mix(T.LINE, T.ACCENT, 0.4))
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)

    def set_live(self, live: bool):
        self._live = bool(live)
        if live:
            self.note.configure(text=self.app.t("session.note"), fg=T.DIM)
        # P has nothing to hold before the session starts: the card names
        # the one key an idle shell answers, and both pages agree.
        self.space_hint.configure(
            text=self.app.t("home.space" if live
                             else "session.space_hint"))
        if not live:
            self._paused = False
        self._name_state(self.app.t("home.running") if live
                        else self.app.t("home.ready"), T.TEXT)
        self.badge.set(self.app.t("badge.live") if live
                       else self.app.t("badge.idle"),
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The card's badge repeats the top pill while there is no session:
        # Ready is the card's one word for an idle shell, so the badge
        # returns with the session it names.
        if live:
            if not self.badge.winfo_manager():
                self.badge.pack(side="right")
        else:
            self.badge.pack_forget()
        self.start_btn.set_enabled(not live)
        self.stop_btn.set_enabled(live)
        self.pause_btn.set_enabled(live)
        if live:
            self.stop_btn.set_label(self.app.t("home.stop"), "stop")
        if not live:
            self.pause_btn.set_label(self.app.t("action.pause"), "pause")
        elif self._paused:
            # A tick must not relabel a held clock as running.
            self.set_paused(True)

    def set_result(self, result: str, ended: bool = False, pending: bool = False,
                   failed: bool = False, summary: dict | None = None):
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
            row = (self.app.t("state.retrying") if pending
                   else self.app.t("state.failed"),
                   T.ACCENT if pending else T.BAD,
                   self.app.t("badge.retry") if pending
                   else self.app.t("badge.fail"),
                   T.ACCENT if pending else T.BAD,
                   T.ACCENT_TINT if pending else T.mix(T.SURFACE, T.BAD, 0.10),
                   (T.mix(T.LINE, T.ACCENT, 0.4) if pending
                    else T.mix(T.LINE, T.BAD, 0.35)))
        elif result == "open" and not ended:
            # An early Stop returns to Ready; an engine failure with auto-next
            # on is a Retry, and the same Stop button cancels the wait.
            row = (self.app.t("state.retrying") if pending
                   else self.app.t("home.ready"),
                   T.ACCENT if pending else T.TEXT,
                   self.app.t("badge.retry") if pending
                   else self.app.t("badge.idle"),
                   T.ACCENT if pending else T.MUTED,
                   T.ACCENT_TINT if pending else T.SURFACE2,
                   T.mix(T.LINE, T.ACCENT, 0.4) if pending else T.LINE)
        elif result == "open":
            row = (self.app.t("state.open"), T.MUTED, self.app.t("badge.open"),
                   T.MUTED, T.SURFACE2, T.LINE)
        else:
            color = T.OK if result == "win" else T.BAD
            row = (self.app.t("state.won") if result == "win"
                   else self.app.t("state.lost"), color,
                   self.app.t("badge.win") if result == "win"
                   else self.app.t("badge.loss"), color,
                   T.mix(T.SURFACE, color, 0.10),
                   T.mix(T.LINE, color, 0.35))
        text, fg, badge, tone, fill, border = row
        self._name_state(text, fg)
        self.badge.set(badge, tone=tone, fill=fill, border=border)
        numbers = record_numbers(self.app, summary or {})
        self.note.configure(text=numbers or self.app.t("session.note"),
                            fg=T.DIM)
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)
        self.pause_btn.set_label(self.app.t("action.pause"), "pause")
        self.set_pending_next(pending)

    def set_pending_next(self, pending: bool):
        """During the auto-next wait, Stop means cancel the next match."""
        if pending:
            self.stop_btn.set_enabled(True)
            self.stop_btn.set_label(self.app.t("action.cancel"), "stop")
        elif not self._live:
            self.stop_btn.set_enabled(False)
            self.stop_btn.set_label(self.app.t("home.stop"), "stop")

    def set_paused(self, paused: bool):
        """Pause is a state, not a second stop: the world holds its clock."""
        if not self._live:
            return
        self._paused = bool(paused)
        if paused:
            self._name_state(self.app.t("home.paused"), T.ACCENT)
            self.badge.set(self.app.t("badge.paused"), tone=T.ACCENT,
                           fill=T.ACCENT_TINT,
                           border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.pause_btn.set_label(self.app.t("action.resume"), "play")
        else:
            self._name_state(self.app.t("home.running"), T.TEXT)
            self.badge.set(self.app.t("badge.live"), tone=T.OK,
                           fill=T.mix(T.SURFACE, T.OK, 0.10),
                           border=T.mix(T.LINE, T.OK, 0.35))
            self.pause_btn.set_label(self.app.t("action.pause"), "pause")


class SituationCard(T.Panel):
    def __init__(self, master, app):
        # Same inset as SessionCard beside it, so both eyebrows start on one line.
        super().__init__(master)
        self.app = app
        self._footer_shown = True
        self._meters_shown = ()
        self._big_note_shown = True
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.card_heading(head, app.t("card.situation"), side="left")
        self.badge = T.Pill(head, app.t("badge.idle"), tone=T.MUTED,
                            size=T.EYEBROW)
        self.badge.pack(side="right")

        mid = self.mid = tk.Frame(b, bg=T.SURFACE)
        # The card keeps its four meters when the page header is fixed: the
        # three pixels between the header and the radar are the cheapest
        # room in the card, and no reading loses its name for them.
        mid.pack(fill="x", pady=(0, 0))
        left = tk.Frame(mid, bg=T.SURFACE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text=app.t("situation.objective"), bg=T.SURFACE, fg=T.MUTED,
                 font=T.font(T.SMALL), anchor="w").pack(anchor="w", pady=(3, 0))
        self.big = tk.Label(left, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                            font=T.font(T.METRIC, "bold"), anchor="w")
        self.big.pack(anchor="w")
        self.big_note = tk.Label(left, text=app.t("situation.waiting"), bg=T.SURFACE,
                                 fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.big_note.pack(anchor="w")
        self.radar = T.Radar(mid, size=64, bg=T.SURFACE)
        self.radar.pack(side="right", padx=(6, 0))

        self.meters = {}
        for key, label_text, color in (("objective", app.t("situation.objective"), T.ACCENT),
                                       ("threat", app.t("situation.threat"), T.BAD),
                                       ("health", app.t("situation.health"), T.OK),
                                       ("super", app.t("situation.super"), T.INFO)):
            # A meter is a hairline, not a row: at 150% four full bars and
            # the footer are one pixel taller than the card body, so the
            # compact bar is what keeps all four readings and the foot.
            meter = T.Meter(b, label_text, bg=T.SURFACE, color=color, height=3)
            meter.pack(fill="x")
            self.meters[key] = meter
        self._meters_shown = tuple(self.meters)

        self.footer = tk.Label(b, text=app.t("situation.meters")
                               % ("\u2014", "\u2014", "\u2014", ""),
                               bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.footer.pack(side="bottom", fill="x", pady=(2, 0))
        self.bind("<Configure>", self._fit_footer)
        # Rings before the first frame: an empty canvas read as a broken
        # instrument, not as a radar waiting for a session.
        self.radar.set_state({})
        # The first frame is idle too: one owner for its badge and foot,
        # like the Stop path that calls set_idle later.
        self.set_idle()
        self._mid_full_req = self.mid.winfo_reqheight()

    # What a short card gives up, in order. Health is the reading a player
    # acts on, so it outlives Threat and Super; Objective is the plan.
    METER_DROP = ("super", "threat")

    def _fit_footer(self, event):
        # A meter keeps its full height: a meter goes before its scale loses
        # its name. The meters keep the footer's room when they can, and a
        # short card keeps the reading a player acts on (Health) before
        # Threat and Super; the slack is two pixels, the price of a border.
        body = event.height - 2 * self.pad
        meters = self.meters
        if self._mid_full_req <= 1:
            # The first Configure is the first time Tk has measured the
            # packed objective block; the constructor's request is still 1.
            self._mid_full_req = self.mid.winfo_reqheight()
        # The objective's note is the first line to go: at 150% the head,
        # the big figure and the note ask for 197 px in a 205 px body, and
        # the packer cut the label above them to keep the note. The note is
        # secondary; the objective and its figure stay whole.
        want_note = (body >= (self.head.winfo_reqheight() + 2
                              + self._mid_full_req + 16)
                     and not (T.is_scaled(self) and body < 240))
        if want_note != self._big_note_shown:
            self._big_note_shown = want_note
            if want_note:
                self.big_note.pack(anchor="w")
            else:
                self.big_note.pack_forget()
        head = self.head.winfo_reqheight() + 2 + self.mid.winfo_reqheight()
        footer = self.footer.winfo_reqheight() + 1
        # One pixel is the price of a border, not a reason to hide a meter:
        # the drop below and the footer above have to give it the same
        # slack, or the card kept Super off for want of one pixel.
        slack = 2
        # At 200% the objective meter and Health together are 44 px taller
        # than the 46 px the card has left; Health is the one reading a
        # player acts on, so the objective bar is the third to go there.
        drop = (("super", "threat", "objective")
                if T.is_scaled(self) else self.METER_DROP)
        hidden = set()
        while len(hidden) < len(drop):
            total = head + sum(m.winfo_reqheight()
                               for key, m in meters.items() if key not in hidden)
            if body + slack >= total + footer:
                break
            hidden.add(drop[len(hidden)])
        shown = tuple(key for key in meters if key not in hidden)
        if shown != self._meters_shown:
            self._meters_shown = shown
            for meter in meters.values():
                meter.pack_forget()
            for key in shown:
                meters[key].pack(fill="x")
        # The footer only returns when every meter and the footer fit.
        need = head + sum(m.winfo_reqheight() for m in meters.values()) + footer
        want = len(shown) == len(meters) and body + slack >= need
        if want == self._footer_shown:
            return
        self._footer_shown = want
        if want:
            self.footer.pack(side="bottom", fill="x", pady=(2, 0))
        else:
            self.footer.pack_forget()

    def set_idle(self):
        self.badge.set(self.app.t("badge.idle"), tone=T.MUTED, fill=T.SURFACE2,
                       border=T.LINE)
        # The card's big dash and its note already say waiting: the badge
        # would be the third word for a state the page has not entered.
        self.badge.pack_forget()
        self.big.configure(text="\u2014")
        self.big_note.configure(text=self.app.t("situation.waiting"))
        for meter in self.meters.values():
            meter.set(0.0, "\u2014")
            # A session that ended while a reading was held must not leave the
            # card looking held into the next idle.
            meter.val.configure(fg=T.TEXT)
        self.radar.set_state({})
        self._readout()

    def _readout(self, msg=None):
        """One owner for the reading foot, live and idle alike.

        An unknown reading is the dash the field draws, never a 0.0 that
        reads like a measurement: Start clears the card through `set_idle`,
        so that path and `_update_readings` must format the foot the same.
        """
        msg = msg or {}
        held = msg.get("stale") or ()
        suffix = ("  \u00b7  " + self.app.t("situation.held") % ", ".join(held)
                  if held else "")
        pressure = msg.get("pressure")
        self.footer.configure(
            text=self.app.t("situation.meters")
            % (fmt_pct(msg.get("hp")), fmt_ammo(msg.get("ammo")),
               "\u2014" if pressure is None else "%d%%" % round(pressure * 100),
               suffix))

    def update_from(self, msg):
        # The chip says which stage the bot is in, so its colour must mean that
        # and not "a session is running": green is a live match, copper is a
        # decided one, blue is the lobby, and nothing else is grey.
        if not self.badge.winfo_manager():
            self.badge.pack(side="right")
        stage = msg.get("stage")
        tone = STAGE_TONE.get(stage, T.MUTED)
        self.badge.set(self.app.t("stage.%s" % (stage or "idle")), tone=tone,
                       fill=T.mix(T.SURFACE, tone, 0.10),
                       border=T.mix(T.LINE, tone, 0.35))
        urgency = msg.get("urgency")
        if urgency is not None:
            self.big.configure(text="%d%%" % round(urgency * 100))
        distance = msg.get("distance")
        self.big_note.configure(
            text="\u2014" if distance is None
            else self.app.t("situation.tiles") % distance)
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
        self._readout(msg)


class LiveStatsCard(T.Panel):
    """The live run at a glance: fps, clock, goal, result and last actions.

    The numbers come from the child process's own JSONL, not from a guess in
    the window: fps is a frame delta, the clock is time in a real match and
    the actions are the taps the input gate actually sent.
    """

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        root = self.body
        row = tk.Frame(root, bg=T.SURFACE)
        row.pack(fill="x")
        values = tk.Frame(row, bg=T.SURFACE)
        values.pack(side="left")
        self._values = {}
        for key, size in (("fps", T.TITLE), ("time", T.TITLE),
                          ("objective", T.BODY), ("result", T.BODY)):
            cell = tk.Frame(values, bg=T.SURFACE)
            cell.pack(side="left", padx=(0, T.GAP_CARD))
            T.label(cell, app.t("live.stats." + key), size=T.EYEBROW,
                    weight="bold", fg=T.DIM,
                    bg=T.SURFACE).pack(anchor="w")
            value = T.label(cell, "\u2014", size=size, weight="bold",
                            fg=T.TEXT, bg=T.SURFACE)
            value.pack(anchor="w")
            self._values[key] = value
        # The actions sit on the same line as the readings: the strip is one
        # row, so it takes no field area from the live card below it.
        self._actions = tk.Frame(row, bg=T.SURFACE)
        self._actions.pack(side="right")
        actions = self._actions
        self._pills = []
        for _ in range(4):
            pill = T.Pill(actions, "\u2014", tone=T.DIM, fill=T.SURFACE2,
                          border=T.LINE, dot=False, size=T.EYEBROW,
                          bg=T.SURFACE)
            pill.pack(side="left", padx=(0, T.GAP_CONTROL))
            self._pills.append(pill)
        # The child names why the run ended. The line exists only when it
        # wrote a reason; a result without one shows no motive, not a guess.
        self._reason = T.label(root, "", size=T.EYEBROW, fg=T.MUTED,
                               bg=T.SURFACE, anchor="w")
        self._divider = T.divider(root)
        self._divider.pack(fill="x", pady=(T.GAP_ROW, 0))
        self._compact = None
        self.fit()
        self.bind("<Configure>", self._fit, add="+")

    def _fit(self, event=None):
        """A narrow strip keeps the readings, not a clipped action row."""
        compact = self.winfo_width() < 500
        if compact == self._compact:
            return
        self._compact = compact
        if compact:
            self._actions.pack_forget()
        else:
            self._actions.pack(side="right")
        self.fit()

    def _set(self, key, text):
        self._values[key].configure(text=str(text))

    def _result_text(self, outcome):
        key = "live.result.%s" % (outcome or "ended")
        text = self.app.t(key)
        return text if text != key else str(outcome or "\u2014")

    def _action_text(self, kind):
        key = "live.action.%s" % kind
        text = self.app.t(key)
        return text if text != key else str(kind)

    # The child's own words. These are the exact codes LiveSession writes;
    # an unknown code is shown as it came, lowercased and short.
    REASON_CODES = {
        "time": "time",
        "stopped": "stopped",
        "result screen": "result",
        "esc pressed": "stopped",
        "player lost": "lost",
        "frame size changed": "frame",
    }
    REASON_LIMIT = 28

    def _reason_text(self, reason):
        """The short motive the child wrote, in the window's language."""
        raw = " ".join(str(reason or "").split()).lower()
        if not raw:
            return ""
        for prefix, code in (("capture:", "connection"),
                             ("device:", "connection"),
                             ("engine:", "engine")):
            if raw.startswith(prefix):
                return self.app.t("live.reason." + code)
        code = self.REASON_CODES.get(raw)
        if code is not None:
            key = "live.reason.%s" % code
            text = self.app.t(key)
            if text != key:
                return text
        # The child may append a path to an error. Never put an account name
        # in the window; the rest of the sentence is still the child's.
        raw = re.sub(r"((?:[a-z]:)?[\\/]users[\\/])[^\\/\s]+", "\\1…", raw)
        raw = re.sub(r"(/home/)[^/\s]+", "\\1…", raw)
        if len(raw) > self.REASON_LIMIT:
            return raw[:self.REASON_LIMIT - 1].rstrip() + "\u2026"
        return raw

    def _set_reason(self, reason):
        text = self._reason_text(reason)
        if not text:
            self._reason.configure(text="")
            if self._reason.winfo_manager():
                self._reason.pack_forget()
            return
        self._reason.configure(text="%s \u00b7 %s"
                              % (self.app.t("live.stats.reason"), text))
        if not self._reason.winfo_manager():
            self._reason.pack(anchor="w", pady=(2, 0),
                              before=self._divider)

    def set_idle(self, objective=""):
        self._set("fps", "\u2014")
        self._set("time", "00:00")
        self._set("objective", objective or "\u2014")
        self._set("result", "\u2014")
        # A new run must not inherit the green or red of the last result.
        self._values["result"].configure(fg=T.TEXT)
        self._set_reason("")
        for pill in self._pills:
            pill.set("\u2014", tone=T.DIM, fill=T.SURFACE2, border=T.LINE,
                     dot=False)

    def set_telemetry(self, data):
        fps = float(data.get("fps") or 0.0)
        self._set("fps", "%.1f" % fps if fps else "\u2014")
        self._set("time", fmt_time(data.get("match_s") or 0.0))
        self._set("objective", str(data.get("objective") or "").lower()
                  or "\u2014")
        outcome = data.get("outcome")
        self._set("result", self._result_text(outcome) if outcome else "\u2014")
        tone = {"victory": T.OK, "defeat": T.BAD,
                "draw": T.ACCENT}.get(str(outcome), T.MUTED
                if outcome else T.TEXT)
        self._values["result"].configure(fg=tone)
        self._set_reason(data.get("reason"))
        actions = list(data.get("actions") or [])
        for index, pill in enumerate(self._pills):
            if index < len(actions):
                kind = str(actions[index].get("kind") or "")
                pill.set(self._action_text(kind), tone=T.TEXT,
                         fill=T.SURFACE3, border=T.CONTROL, dot=False)
                if not pill.winfo_manager():
                    pill.pack(side="left", padx=(0, T.GAP_CONTROL))
            else:
                # One pill per action sent: an empty slot would look like a
                # fifth kind the child never reported.
                pill.pack_forget()

    def set_finished(self, data, *, stopped=False):
        data = dict(data or {})
        if not data.get("outcome"):
            data["outcome"] = "stopped" if stopped else "ended"
        self.set_telemetry(data)


class LiveCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 10))
        T.card_heading(self.head, app.t("card.live"), side="left")
        self.hint = tk.Label(self.head, text=app.t("live.sandbox"), bg=T.SURFACE,
                               fg=T.DIM,
                             font=T.font(T.EYEBROW))
        self.hint.pack(side="right")
        self.badge = T.Pill(self.head, app.t("badge.idle"), tone=T.MUTED,
                            size=T.EYEBROW)
        self.badge.pack(side="right", padx=(0, 8))
        # The field is 16:9 and the card is not: the key can sit under the
        # field (full width, one row less height) or beside it (full height,
        # one column less width). Which one leaves a bigger arena depends on
        # the card, so the card measures both and picks the winner.
        self.pitch = Pitch(b, app=app)
        self.pitch.idle_title = app.t("live.idle.title")
        self.pitch.idle_hint = app.t("live.idle.hint")
        self.legend = tk.Label(b, text=app.t("live.legend"), bg=T.SURFACE,
                               fg=T.DIM, font=T.font(T.EYEBROW), justify="left",
                               anchor="nw")
        self._legend_beside = None
        self._legend_shown = True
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
        beside_h = self._key_metrics(140)[1]
        bottom_h = self._key_metrics(event.width)[1]
        head = self.head.winfo_reqheight() + 10
        space = event.height - head
        # A key taller than the card is not a key: at 150% it was 230 px in
        # a 135 px card and the field lost half its height to a clipped
        # legend. The field is the reading; the key gives way.
        if beside_h > space and bottom_h > space:
            self._hide_legend()
            return
        if not self._legend_shown:
            self._legend_shown = True
            self._legend_beside = None
        # The body loses a few pixels before pack hands the rest over.
        inside = 6
        bottom = (Pitch.arena_size(event.width,
                                   event.height - head - bottom_h - inside)
                  if bottom_h <= space else (0, 0))
        beside = (Pitch.arena_size(event.width - key_w,
                                   event.height - head - inside)
                  if beside_h <= space else (0, 0))
        self._place_legend(beside[0] * beside[1] > bottom[0] * bottom[1])

    def _hide_legend(self):
        if not self._legend_shown:
            return
        self._legend_shown = False
        self.legend.pack_forget()
        self.pitch.pack_forget()
        self.pitch.pack(fill="both", expand=True)

    def _place_legend(self, beside):
        if beside == self._legend_beside:
            if not beside:
                T.rewrap(self.legend, self.body.winfo_width() - 4, 120)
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
        self.badge.set(self.app.t("badge.live") if live
                       else self.app.t("badge.idle"),
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The frame rate lives on the stat card above, once and at one size.
        # This line says where the field comes from, which that card cannot.
        self.hint.configure(text=self.app.t("live.field" if live
                                           else "live.sandbox"))


class ModeMini(tk.Canvas, T.HoverMotion):
    H = 36

    def __init__(self, master, app):
        # The row is two lines of type: at 150% a literal 36 clipped them
        # into each other, so the height and the lines come from the fonts.
        self.name_line = T.font(T.BODY).metrics("linespace")
        self.sub_line = T.font(T.EYEBROW).metrics("linespace")
        self.H = max(self.H, self.name_line + self.sub_line + 2)
        self._top = max(0, (self.H - (self.name_line + self.sub_line)) // 2)
        super().__init__(master, bg=T.SURFACE, height=self.H, width=1,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        # One 30x30 map, not the old 40x20 landscape tile that could only
        # show a vertical strip of a portrait render.
        self.map_thumb = MapThumb(
            self, app, size=MINI_SIZE, bg=T.SURFACE,
            fill=T.SURFACE2, outline=T.LINE_SOFT, command=self._click)
        self.map_thumb.place(x=8, y=max(0, (self.H - MINI_SIZE) // 2))
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=7)
        self._draw()

    def _click(self, _event=None):
        if self.mode is not None:
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active: bool):
        self.mode = mode
        self.active = active
        entry = mapdata.default(mode.id) if mode is not None else None
        self.map_thumb.set_map(entry.id if entry is not None else "")
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        if self.active:
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.30))
        elif lift > 0.01:
            fill = T.mix(T.SURFACE, T.SURFACE2, lift)
            outline = T.mix(T.LINE_SOFT,
                            T.mix(T.LINE, T.ACCENT, 0.24), lift)
            if self._pressed:
                fill = T.mix(fill, T.BG, 0.18)
                outline = T.mix(outline, T.BG, 0.16)
            T.rounded(self, 1, 2, w - 1, self.H - 2, 8,
                      fill=fill, outline=outline)
        name = fit(self.mode.name, w - 112, T.BODY,
                   "bold" if self.active else "normal")
        name_y = self._top + self.name_line / 2
        self.create_text(44, name_y, text=name, anchor="w",
                         fill=T.TEXT if self.active
                         else T.mix(T.MUTED, T.TEXT, 0.20 * lift),
                         font=T.font(T.BODY, "bold" if self.active else "normal"))
        # The mode card used to end in a technical "Objective 0.7" bar. A
        # player needs the team shape and the win line, not the brain's
        # internal weight. Keep one short sentence and no meter.
        win = self.app.t("mode.%s.win" % self.mode.id)
        self.create_text(44, self._top + self.name_line + self.sub_line / 2,
                         text=fit(win, max(80, w - 64), T.EYEBROW),
                         anchor="w", fill=T.DIM, font=T.font(T.EYEBROW))
        T.draw_ring(self, w, self.H, 7)


class WeightsStrip(tk.Canvas):
    """The mode's four drives as tiny bars: data the brain really reads."""

    def __init__(self, master, app):
        self.app = app
        # One line over its bar, twice: the strip grows with the type
        # instead of pinning the four cells to 48 px.
        self.line = T.font(T.EYEBROW, "bold").metrics("linespace")
        self.cell_h = max(24, self.line + 9)
        self.bar_y = max(15, self.line + 2)
        # width=1: the card's width decides, not the canvas default.
        super().__init__(master, height=2 * self.cell_h, width=1, bg=T.SURFACE,
                         highlightthickness=0, bd=0)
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
        items = tuple((key, self.app.t("weights." + key), color) for key, color
                       in (("objective", T.ACCENT), ("fight", T.BAD),
                           ("defend", T.OK), ("survive", T.INFO)))
        cell_w = w / 2.0
        for index, (key, text, color) in enumerate(items):
            x = (index % 2) * cell_w
            y = (index // 2) * self.cell_h
            value = max(0.0, min(1.0, float(self.weights.get(key, 0.0))))
            self.create_text(x, y, text=text, anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, "bold"))
            self.create_text(x + cell_w - 14, y, text="%d%%" % round(value * 100),
                             anchor="ne", fill=T.MUTED,
                             font=T.font(T.EYEBROW, face=T.MONO))
            bar = cell_w - 14
            bar_y = y + self.bar_y
            T.rounded(self, x, bar_y, x + bar, bar_y + 4, 2, fill=T.SURFACE3,
                      outline="")
            if value > 0.01:
                T.rounded(self, x, bar_y, x + max(2, bar * value), bar_y + 4, 2,
                          fill=color, outline="")


class QueueCard(T.Panel):
    ROWS = 5

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 8))
        T.card_heading(self.head, app.t("card.queue"), side="left")
        T.Button(self.head, app.t("queue.edit"), lambda: app.show_page("queue"),
                 variant="quiet", width=54, height=T.BUTTON_H_TINY,
                 font_size=T.SMALL, bg=T.SURFACE).pack(side="right")

        self.minis = []
        for _ in range(self.ROWS):
            mini = ModeMini(b, app)
            mini.pack(fill="x")
            self.minis.append(mini)

        self.more = tk.Label(b, text="", bg=T.SURFACE, fg=T.ACCENT,
                             font=T.font(T.EYEBROW, "bold"), anchor="w", cursor="hand2")
        self.more.pack(side="bottom", fill="x", pady=(6, 0))
        self.more.bind("<Button-1>", lambda e: app.show_page("queue"))
        self._more_shown = True
        self._slots = self.ROWS

        self.detail = tk.Frame(b, bg=T.SURFACE)
        self.detail_name = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.TEXT,
                                    font=T.font(T.BODY, "bold"), anchor="w")
        self.detail_name.pack(fill="x")
        self.detail_win = tk.Label(self.detail, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=T.font(T.EYEBROW), anchor="w", justify="left",
                                   wraplength=290)
        self.detail_win.pack(fill="x", pady=(2, 0))
        self.weights = WeightsStrip(self.detail, app)
        self.weights.pack(fill="x", pady=(8, 0))
        self._detail_shown = False
        self.bind("<Configure>", self._fit_detail)

    def _fit_detail(self, event=None):
        """The note and the last modes only appear when they truly fit."""
        # event.height is the card's; the pack cavity is inside the padding.
        # The note is a name, its line and the four bars: showing it costs
        # two modes, and a strip cut in half explains nothing. So the card
        # gives up the last modes to keep the note whole, and only falls
        # back to the modes when even the shortest list cannot hold it.
        height = self.winfo_height() if event is None else event.height
        body_h = height - 2 * self.pad
        # The note is a sentence on the card's own width: a fixed 290
        # wrap left half of the card empty as soon as the type grew.
        T.rewrap(self.detail_win, self.body.winfo_width() - 2 * self.pad, 120)
        room_for = body_h - self.head.winfo_reqheight() - 8
        row_h = self.minis[0].H
        capacity = max(1, min(self.ROWS, int(room_for // row_h)))
        more = self.more.winfo_reqheight()
        # The footer (its gap and the 10 px that keep it off the bars) and
        # the note under it: what the two pack rows take from the modes.
        # An unmapped detail frame reports a placeholder height, so the cost
        # is the sum of the parts it will show, not its request while hidden.
        note_h = (self.detail_name.winfo_reqheight() + 2
                  + self.detail_win.winfo_reqheight() + 8
                  + self.weights.winfo_reqheight())
        note_cost = more + 6 + note_h + 8
        slots, want_detail = capacity, False
        for candidate in range(capacity, 2, -1):
            room = room_for - candidate * row_h
            if room >= more + 10 and room >= note_cost:
                slots, want_detail = candidate, True
                break
        want_more = room_for - slots * row_h >= more + 10
        if slots != self._slots:
            self._slots = slots
            for mini in self.minis:
                mini.pack_forget()
            for mini in self.minis[:slots]:
                mini.pack(fill="x")
        if want_more != self._more_shown:
            self._more_shown = want_more
            if want_more:
                self.more.pack(side="bottom", fill="x", pady=(6, 0))
            else:
                self.more.pack_forget()
        if want_detail and not self._detail_shown:
            self.detail.pack(side="bottom", fill="x", pady=(8, 0))
            self._detail_shown = True
        elif not want_detail and self._detail_shown:
            self.detail.pack_forget()
            self._detail_shown = False

    def refresh(self):
        active = get(self.app.mode_id)
        order = [active] + [m for m in MODES.values() if m.id != active.id]
        for mini, mode in zip(self.minis, order[:self.ROWS], strict=False):
            mini.set_mode(mode, mode.id == active.id)
        self.detail_name.configure(text=active.name)
        self.detail_win.configure(text=self.app.t(active.win))
        self.weights.set_weights(active.weights)
        rest = len(MODES) - self.ROWS
        self.more.configure(text=self.app.t("queue.more") % max(0, rest))
        # The labels were empty when the first Configure ran; their real
        # height decides how many modes the note can take. Re-run once they
        # have text, or the strip is packed into a box that is too short.
        self.after_idle(self._fit_detail)


class ModeRow(tk.Canvas, T.HoverMotion):
    # Ten rows and their gaps have to fit the 1120x700 minimum under the
    # header, and 48 px still holds the name, the map and the win line.
    H = 48
    # The Home's rail draws five cards in one row: a compact card keeps
    # the map and trades the list's second line (the win text, the team
    # and the weight number) for the objective's own bar, so it is the
    # same reading at a fifth of the width, not a second design.
    COMPACT_H = 50
    # A raw canvas asks Tk for 378 px times the scaling; one pixel lets the
    # grid decide, like Panel, and the drawing reads the real width.

    def __init__(self, master, app, *, compact=False):
        self.compact = bool(compact)
        self._scaled = T.is_scaled(master)
        # At 150% the queue's two lines do not fit ten times under the
        # header. The name stays; the win line and the team are the fold.
        self.H = (self.COMPACT_H if self.compact
                  else (44 if self._scaled else 50))
        super().__init__(master, bg=T.STAGE, height=self.H, width=1,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.app = app
        self.mode = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        # The queue row holds a 44x44 map, not the old 44x30 tile that
        # squeezed the portrait art into a strip. The rail takes the 30 px
        # face: its card is the queue's preview, and the list is the full
        # reading of the same mode.
        size = MINI_SIZE if self.compact else ROW_SIZE
        inset = 8 if self.compact else 10
        self.map_thumb = MapThumb(
            self, app, size=size, bg=T.STAGE,
            fill=T.SURFACE2, outline=T.LINE_SOFT, command=self._click)
        self.map_thumb.place(x=inset, y=max(0, (self.H - size) // 2))
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=9)

    def _click(self, _event=None):
        if self.mode is not None and not self.active:
            # The app mirrors the Home from `set_mode`: a rail press paints
            # its strip, band and rail on the one path, not a page callback.
            self.app.set_mode(self.mode.id)

    def set_mode(self, mode, active):
        # A repaint-ready row that already shows this reading is left alone:
        # the Home syncs its rail on every state change, and five canvases
        # redrawn on a state that did not change is work nobody sees.
        # The rail is a preview of what comes after the mode, and the strip
        # right above already names that mode: a compact card never marks
        # itself as the one in play.
        active = bool(active) and not self.compact
        same = mode is self.mode or (
            mode is not None and self.mode is not None
            and mode.id == self.mode.id)
        if same and active == self.active:
            return
        self.mode = mode
        self.active = active
        entry = mapdata.default(mode.id) if mode is not None else None
        self.map_thumb.set_map(entry.id if entry is not None else "")
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.mode is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        radius = 9 if self.compact else 10
        self._draw_card(w, h, radius)
        if self.compact:
            self._draw_compact(w, h, radius)
        else:
            self._draw_row(w, h)

    def _draw_card(self, w, h, radius):
        """The body under the reading: its state's fill, or none at rest."""
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        if self.active:
            T.rounded(self, 1, 1, w - 1, h - 1, radius, fill=T.ACCENT_TINT,
                      outline=T.mix(T.LINE, T.ACCENT, 0.35))
            T.rounded(self, 0, 14, 2.5, h - 14, 1.2, fill=T.ACCENT, outline="")
        elif lift > 0.01:
            fill = T.mix(T.STAGE, T.SURFACE, lift)
            outline = T.mix(T.LINE_SOFT,
                            T.mix(T.LINE, T.ACCENT, 0.24), lift)
            if self._pressed:
                fill = T.mix(fill, T.BG, 0.18)
                outline = T.mix(outline, T.BG, 0.16)
            T.rounded(self, 1, 1, w - 1, h - 1, radius,
                      fill=fill, outline=outline)

    def _draw_compact(self, w, h, radius):
        """The rail's card: the name over the format, never a weight meter."""
        room = max(40, w - 46 - 10)
        self.create_text(46, 17,
                         text=fit(self.mode.name, room, T.SMALL, "bold"),
                         anchor="w", fill=T.TEXT,
                         font=T.font(T.SMALL, "bold"))
        self.create_text(46, 35, text=self.mode.team, anchor="w",
                         fill=T.DIM, font=T.font(T.EYEBROW))
        T.draw_ring(self, w, h, radius)

    def _draw_row(self, w, h):
        """The queue's row: the name, the win sentence and the team.

        The internal objective weight stayed out of the player-facing list.
        A player reads what the mode asks for, not the brain's 0.7.
        """
        self.create_text(62, 2, text=fit(self.mode.name, max(80, w - 150),
                                          T.LABEL, "bold"),
                         anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        if not self._scaled:
            # Two lines are the 100% reading. At 150% the second line would
            # overlap the first in a row ten times taller than the page.
            self.create_text(62, 27, text=fit(self.app.t(self.mode.win),
                                              max(80, w - 150), T.EYEBROW),
                             anchor="nw", fill=T.MUTED,
                             font=T.font(T.EYEBROW))
            self.create_text(w - 14, 2, text=self.mode.team, anchor="ne",
                             fill=T.MUTED, font=T.font(T.SMALL, face=T.MONO))
        T.draw_ring(self, w, h, 9)


class PlaystyleRow(tk.Canvas, T.HoverMotion):
    H = 78

    def __init__(self, master, app):
        self._scaled = T.is_scaled(master)
        super().__init__(master, bg=T.STAGE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self.active = False
        self._hover_setup()
        self._press_setup(self._click)
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._click, self._draw, radius=11)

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
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        fill = T.SURFACE if self.active else T.mix(T.STAGE, T.SURFACE, lift)
        outline = (T.mix(T.LINE, T.ACCENT, 0.35) if self.active
                   else T.mix(T.LINE_SOFT,
                              T.mix(T.LINE, T.ACCENT, 0.24), lift))
        if self._pressed and not self.active:
            fill = T.mix(fill, T.BG, 0.16)
            outline = T.mix(outline, T.BG, 0.14)
        T.rounded(self, 1, 1, w - 1, h - 1, 12, fill=fill, outline=outline)
        T.rounded(self, 14, 16, 56, h - 16, 10,
                  fill=T.ACCENT_TINT if self.active else T.SURFACE2, outline="")
        T.icon(self, "playstyle", 35, h / 2, size=22,
               color=T.ACCENT if self.active else T.MUTED)
        entry = self.entry
        name_line = T.font(T.LABEL, "bold").metrics("linespace")
        small_line = T.font(T.SMALL).metrics("linespace")
        self.create_text(70, 2, text=entry["name"], anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        # The description is its own line: the status sits in the top band,
        # so the sentence can use the row's width instead of stopping a
        # third of the way short with an ellipsis.
        self.create_text(70, 2 + name_line + 2, text=fit(
                             local_description(self.app, entry["path"],
                                               entry["description"],
                                               entry.get("bundled", False)),
                             w - 86, T.SMALL), anchor="nw", fill=T.MUTED,
                         font=T.font(T.SMALL))
        meta = "%s%s  \u00b7  %s" % (entry["author"], "  \u00b7  " + entry["date"]
                                      if entry["date"] else "", fmt_size(entry["size"]))
        if not self._scaled:
            self.create_text(70, 2 + name_line + small_line + 4, text=meta,
                             anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        status_h = max(20, T.font(T.EYEBROW, "bold").metrics("linespace") + 6)
        status_top, status_bottom = 2, 2 + status_h
        status_mid = (status_top + status_bottom) / 2.0
        if self.active:
            T.rounded(self, w - 86, status_top, w - 14, status_bottom, 9,
                      fill=T.mix(T.SURFACE, T.OK, 0.12),
                      outline=T.mix(T.LINE, T.OK, 0.35))
            self.create_text(w - 50, status_mid,
                             text=self.app.t("playstyles.active"),
                              fill=T.OK,
                             font=T.font(T.EYEBROW, "bold"))
        else:
            # The row is clickable as a whole, but the action reads as a
            # quiet capsule: plain text at the edge looked like a caption
            # that never got a control.
            T.rounded(self, w - 58, status_top, w - 14, status_bottom, 9,
                      fill=T.SURFACE2,
                      outline=T.LINE_SOFT)
            self.create_text(w - 36, status_mid, text=self.app.t("playstyles.use"),
                              anchor="center", fill=T.MUTED,
                             font=T.font(T.EYEBROW, "bold"))
        T.draw_ring(self, w, h, 11)


def record_numbers(app, entry) -> str:
    """The goals, kills, deaths and damage of a record, in the page's words."""
    parts = []
    for key in ("goals", "kills", "deaths"):
        count = entry.get(key) or 0
        if count:
            parts.append(app.t("history." + key, count=fmt_count(count),
                               es="" if count == 1 else "es",
                               s="" if count == 1 else "s"))
    if entry.get("damage"):
        parts.append(app.t("history.damage", count=fmt_count(entry["damage"])))
    return "  \u00b7  ".join(parts)


class HistoryRow(tk.Canvas, T.HoverMotion):
    """One recorded session. It opens the file it stands for.

    A row is a record, so it is not a control with nothing to do: it is the
    only way to reach the JSONL that session wrote, and Space opens it the
    way a double click would.
    """

    H = 54

    def __init__(self, master, app):
        self._scaled = T.is_scaled(master)
        super().__init__(master, bg=T.STAGE, height=self.H, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.app = app
        self.entry = None
        self._hover_setup()
        self._press_setup(self._open)
        self.bind("<Configure>", lambda e: self._draw())
        T.focusable(self, self._open, self._draw, radius=10)

    def _open(self, _event=None):
        if self.entry is not None:
            self.app.open_session(self.entry.get("path"))

    def set_entry(self, entry):
        self.entry = entry
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 2 or self.entry is None:
            return
        h = min(self.H, max(1, self.winfo_height()))
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        fill = T.mix(T.SURFACE, T.SURFACE2, 0.5 * lift)
        outline = T.mix(T.LINE_SOFT,
                        T.mix(T.LINE, T.ACCENT, 0.24), 0.6 * lift)
        if self._pressed:
            fill = T.mix(fill, T.BG, 0.18)
            outline = T.mix(outline, T.BG, 0.16)
        T.rounded(self, 1, 1, w - 1, h - 1, 10, fill=fill, outline=outline)
        when = self.entry["when"]
        if isinstance(when, (int, float)):
            when = time.localtime(when)
        day = "%02d %s" % (when.tm_mday,
                           self.app.t("month.%d" % when.tm_mon).lower())
        eyebrow_line = T.font(T.EYEBROW).metrics("linespace")
        name_line = T.font(T.LABEL, "bold").metrics("linespace")
        self.create_text(14, 2, text=day, anchor="nw", fill=T.DIM,
                         font=T.font(T.EYEBROW, "bold"))
        if not self._scaled:
            self.create_text(14, 2 + eyebrow_line + 2, text=self.entry["time"],
                             anchor="nw", fill=T.MUTED,
                             font=T.font(T.SMALL, face=T.MONO))
        mode = self.entry["mode"]
        if self.entry.get("brawler"):
            known = BY_ID.get(self.entry["brawler"])
            name = known.name if known else self.entry["brawler"]
            mode = "%s  ·  %s" % (mode, name)
        self.create_text(84, 2, text=mode, anchor="nw", fill=T.TEXT,
                         font=T.font(T.LABEL, "bold"))
        frames = (self.app.t("history.one_frame")
                  if self.entry["frames"] == 1
                  else self.app.t("history.n_frames",
                                  count=fmt_count(self.entry["frames"])))
        meta = self.app.t("history.row_meta") % (frames, fmt_size(self.entry["size"]))
        numbers = record_numbers(self.app, self.entry)
        if numbers:
            meta = "%s  \u00b7  %s" % (meta, numbers)
        if not self._scaled:
            self.create_text(84, 2 + name_line + 2, text=meta,
                             anchor="nw", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        result = self.entry.get("result")
        if self.entry.get("failed"):
            # A broken session is not a silent stop: the row says so.
            result = "fail"
        if result in ("win", "loss", "fail", "open"):
            color = T.BAD if result == "loss" else (
                T.OK if result == "win" else T.MUTED)
            badge_h = max(20, eyebrow_line + 6)
            T.rounded(self, w - 268, 2, w - 204, 2 + badge_h, 9,
                      fill=T.mix(color, T.BG, 0.82), outline="")
            self.create_text(w - 236, 2 + badge_h / 2,
                             text=self.app.t("badge." + result),
                             anchor="center", fill=color,
                             font=T.font(T.EYEBROW, "bold"))
        self.create_text(w - 90, 2, text=fmt_duration(self.entry["seconds"]),
                         anchor="ne", fill=T.TEXT,
                         font=T.font(T.BODY, face=T.MONO))
        T.draw_ring(self, w, h, 9)
        self.create_text(w - 16, 2, text="rec", anchor="ne", fill=T.DIM,
                         font=T.font(T.EYEBROW, "bold"))
        bar_y = h - 4
        T.rounded(self, w - 90, bar_y, w - 16, bar_y + 4, 2,
                  fill=T.SURFACE3, outline="")
        share = min(1.0, self.entry["seconds"] / 210.0)
        if share > 0.01:
            T.rounded(self, w - 90, bar_y, w - 90 + 74 * share, bar_y + 4, 2,
                      fill=T.ACCENT, outline="")


class SettingRow(tk.Frame):
    def __init__(self, master, label_text, value=""):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=6)
        self.left = tk.Frame(self, bg=T.SURFACE)
        self.left.pack(side="left", fill="x", expand=True)
        self.name = T.label(self.left, label_text, size=T.BODY, fg=T.TEXT)
        self.name.pack(anchor="w")
        self.value = T.label(self.left, value, size=T.EYEBROW, fg=T.DIM)
        self.value.pack(anchor="w")
        # A hint is prose: at a scaled display it wraps inside the row's
        # label column instead of running under the control and clipping.
        self.left.bind("<Configure>", self._fit_value, add="+")
        self.after_idle(self._wrap_value)
        self.control = None

    def _fit_value(self, event):
        if event.width > 1:
            width = max(80, event.width - 4)
            T.rewrap(self.name, width, 80)
            T.rewrap(self.value, width, 80)

    def _wrap_value(self):
        if not self.winfo_exists():
            return
        width = self.left.winfo_width()
        if width > 1:
            width = max(80, width - 4)
            T.rewrap(self.name, width, 80)
            T.rewrap(self.value, width, 80)

    def attach(self, control):
        """Pack the control before the labels, or the expanding half eats it."""
        control.pack(side="right", before=self.left)
        self.control = control
        return control

    def set(self, value):
        self.value.configure(text=value)
        self.after_idle(self._wrap_value)


class ReadingRow(tk.Frame):
    """A name on the left and what it reads on the right.

    Settings and Debug both show what the app is doing as lines of a table:
    a name and the value it has now. The row keeps the pair, so a report is
    a join over those pairs instead of a walk over the widget tree, and a
    value wider than its row is cut to the room the row leaves.
    """

    def __init__(self, master, label_text, value="\u2014", cut=False,
                 floor=60, size=T.BODY, pady=3):
        super().__init__(master, bg=T.SURFACE)
        self.pack(fill="x", pady=pady)
        self.name = T.label(self, label_text, size, fg=T.MUTED)
        self.name.pack(side="left")
        self.reading = T.label(self, value, T.SMALL, fg=T.DIM)
        self.reading.pack(side="right")
        self.full = value
        self.floor = floor
        self.cut = cut
        if cut:
            self.bind("<Configure>", lambda event: self.fit())

    def set(self, value):
        """Keep the full text, paint it and cut it to its row again."""
        self.full = value
        T.set_if_changed(self.reading, text=value)
        if self.cut:
            self.fit()

    def fit(self):
        """The reading is one line: cut to the room its row leaves."""
        if not self.full:
            return
        room = self.winfo_width() - self.name.winfo_reqwidth() - 12
        T.set_if_changed(self.reading,
                         text=fit(self.full, max(self.floor, room), T.SMALL))


class BrawlerCard(tk.Canvas):
    """One roster cell: role tint, name, match and the pin mark."""

    def __init__(self, master, brawler, app):
        super().__init__(master, width=118, height=58, bg=T.STAGE,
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
        self._match_key = None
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

    def set_brawler(self, brawler, load=True):
        """A grid slot takes another brawler without being re-laid out."""
        if brawler.id == self.brawler.id:
            return
        self.brawler = brawler
        # A visible slot takes the app's cached face at once; a hidden page
        # leaves the decode for the same idle loader the grid already has.
        self._photo = (self.app.cached_portrait(brawler.id, 34)
                       if load else None)
        self._photo_loaded = self._photo is not None
        self._match_key = None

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
        T.cancel(self, self._hover_job)
        self._hover_job = None

    def set_match(self, match, best=False, form=False, learned=0, reasons=()):
        pick = self.app.pick
        current = pick.id == self.brawler.id
        key = (int(match), bool(best), bool(form), int(learned or 0),
               tuple(reasons or ()), current,
               current and bool(pick.pinned),
               current and bool(pick.manual))
        if key == self._match_key:
            # A refresh that carries the same numbers must not repaint 109
            # canvases: pinning and autopick changed one card, not the grid.
            return
        self._match_key = key
        self.match = int(match)
        self.best = bool(best)
        self.form = bool(form)
        self.learned = int(learned or 0)
        self.reasons = tuple(reasons or ())
        self._draw()

    def _draw(self):
        # Another page owns the window: its first idle pass must not spend a
        # second painting 109 cells the user cannot see.
        if getattr(self.app, "current_page", None) != "brawlers":
            return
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
                             font=T.font(T.LABEL, "bold"), tags="initials")
        name_w = w - 82
        self.create_text(46, h / 2 - 2,
                         text=fit(self.brawler.name, name_w, T.SMALL, "bold"),
                         anchor="sw", fill=T.TEXT,
                         font=T.font(T.SMALL, "bold"))
        self.create_text(w - 11, h / 2 - 2,
                         text=("%d%%" % self.match) if self.match else "\u2014",
                         anchor="se",
                         fill=T.ACCENT if self.best else (T.OK if self.form else T.MUTED),
                         font=T.font(T.EYEBROW, "bold", face=T.MONO))
        # Why this brawler fits the mode: the same line, in the same place,
        # on every card, so the grid can be read down a column as well as
        # across a row. The role is on the hero above; this is the reason.
        if self.reasons:
            why = local_reasons(self.app, self.reasons).replace("  \u00b7  ",
                                                                " \u00b7 ")
        else:
            why = local_role(self.app, role)
        label = fit(why, w - 52, T.EYEBROW)
        if label.endswith("…"):
            # A cell is narrower than the hero: a cut reason reads unfinished,
            # and the role alone is the honest short line.
            label = fit(local_role(self.app, role), w - 52, T.EYEBROW)
        self.create_text(46, h / 2 + 1, text=label,
                         anchor="nw", fill=T.MUTED, font=T.font(T.EYEBROW))
        if self.learned:
            # The coach's edge, under the match: a percentage it won or lost
            # by, not a second bar beside the one the bar already draws.
            self.create_text(w - 11, h / 2 + 1, text="%+d%%" % self.learned,
                             anchor="e", fill=T.OK,
                             font=T.font(T.EYEBROW, "bold", face=T.MONO))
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
        T.cancel(self, self._job)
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
        T.cancel(self, self._job)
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

    def __init__(self, master, app, *, bg=T.SURFACE, height=38):
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.app = app
        self._data = None
        self._value = 0.0
        self._target = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, rank, brawler, sessions, goals, wins, finished, rate,
            win_rate, fraction, use_wins):
        T.cancel(self, self._job)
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
        T.cancel(self, self._job)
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
                         fill=T.DIM, font=T.font(T.EYEBROW, face=T.MONO))
        T.rounded(self, 26, h / 2 - 12, 50, h / 2 + 12, 7,
                  fill=T.mix(T.SURFACE2, color, 0.20), outline="")
        self.create_text(38, h / 2, text=brawler.initials, fill=color,
                         font=T.font(T.SMALL, "bold"))
        self.create_text(58, h / 2 - 7, text=fit(brawler.name, w - 150, T.SMALL, "bold"),
                         anchor="w", fill=T.TEXT, font=T.font(T.SMALL, "bold"))
        one = "" if sessions == 1 else "es"
        if finished:
            sub = self.app.t("coach.sessions_record", sessions=sessions,
                             wins=wins, losses=finished - wins, es=one,
                             s="" if sessions == 1 else "s")
            value = "%d%%" % round(win_rate * 100)
        elif use_wins:
            sub = self.app.t("coach.sessions_open", sessions=sessions, es=one,
                             s="" if sessions == 1 else "s")
            value = "\u2014"
        else:
            sub = self.app.t("coach.sessions_goals", sessions=sessions, goals=goals,
                             es=one, s="" if sessions == 1 else "s",
                             es_g="" if goals == 1 else "es",
                             s_g="" if goals == 1 else "s")
            value = self.app.t("coach.rate", rate="%d" % round(rate))
        self.create_text(58, h / 2 + 5, text=sub,
                         anchor="w", fill=T.DIM, font=T.font(T.EYEBROW))
        self.create_text(w - 4, h / 2 - 6, text=value, anchor="e",
                         fill=T.ACCENT if (finished or rate) else T.MUTED,
                         font=T.font(T.SMALL, "bold", face=T.MONO))
        T.rounded(self, 58, h - 6, w - 4, h - 2, 2,
                  fill=T.SURFACE3, outline="")
        bar = (w - 4 - 58) * self._value
        if bar > 2:
            T.rounded(self, 58, h - 6, 58 + bar, h - 2, 2,
                      fill=color, outline="")
