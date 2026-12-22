"""The brawler card, the form strip and the coach row."""
from __future__ import annotations

import tkinter as tk

from ..core.brawlers import ROLE_COLOR
from . import theme as T
from .ui_tokens import (
    fit,
    local_reasons,
    local_role,
)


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

    def __init__(self, master, *, bg=None, height=30):
        bg = T.SURFACE if bg is None else bg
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

    def __init__(self, master, app, *, bg=None, height=38):
        bg = T.SURFACE if bg is None else bg
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.app = app
        self._data = None
        self._value = 0.0
        self._target = 0.0
        self._job = None
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, rank, brawler, sessions, goals, wins, finished, rate,
            win_rate, fraction, use_wins, *, block_done=0, block_size=5):
        T.cancel(self, self._job)
        self._job = None
        self._data = (rank, brawler, sessions, goals, wins, finished, rate,
                      win_rate, use_wins, block_done, block_size)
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
        (rank, brawler, sessions, goals, wins, finished, rate, win_rate,
         use_wins, block_done, block_size) = self._data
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
        if finished and block_size:
            self.create_text(w - 4, h / 2 + 8,
                             text="%d/%d" % (block_done, block_size),
                             anchor="e", fill=T.DIM,
                             font=T.font(T.EYEBROW, face=T.MONO))
        T.rounded(self, 58, h - 6, w - 4, h - 2, 2,
                  fill=T.SURFACE3, outline="")
        bar = (w - 4 - 58) * self._value
        if bar > 2:
            T.rounded(self, 58, h - 6, 58 + bar, h - 2, 2,
                      fill=color, outline="")
