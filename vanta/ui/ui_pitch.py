"""Pitch, the field canvas and the image guard."""
from __future__ import annotations

import math
import tkinter as tk

from ..core.format import ammo_pips
from ..core.sim import BUSHES, FIELD_H, FIELD_W, WALLS
from . import mark as markart
from . import theme as T
from .ui_tokens import (
    ARENA,
    BAR_TRACK,
    BAR_TRACK_EDGE,
    BODY_HALO,
    CORE_R,
    ENEMY_NUMBER,
    HALO_R,
    PIP_EMPTY,
    bar_boxes,
    enemy_tone,
    held_style,
    held_tone,
    hp_tone,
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

