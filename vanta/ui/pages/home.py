"""The first screen: the greeting, the mode, the button, the band and the queue.

The dashboard answers every question at once, which is what an operator
wants and what a new user cannot read. This page answers the only question
that matters first: what does pressing this do, and what is it doing now.

The shape is one hero, one strip, one band and the queue under it. The hero says how the session stands, without a name; the strip holds the
mode, the one button and the pause beside it, which an idle shell has
nothing to hold and starts switched off; the band says what it will play
and with which playstyle; the rail says which modes those are, the five
after the one now. Nothing is boxed twice: the old floating card put the
mode and the Start inside a card, and the state in a third one.
"""
from __future__ import annotations

import os
import time
import tkinter as tk

from ...core import panic
from ...core.brawlers import ROLE_COLOR
from ...core.goal import (
    goal_forecast,
    goal_minutes_text,
    goal_pace,
    goal_state,
    goal_streak,
    goal_week,
    next_goal,
    normalise_goal,
)
from ...core.guard import tilt_state
from ...core.history import week_brief
from ...core.limit import next_limit, normalise_limit
from ...core.modes import MODES, get
from ...core.trophygoal import goal_streak as trophy_goal_streak
from ...core.trophygoal import normalise_goal as normalise_trophy_goal
from .. import theme as T
from ..ui_hero import HeroStage, HomeBackdrop
from ..ui_jobs import PageJobs
from ..ui_tokens import HOME_STAGE_W, fit, greet
from ..ui_widgets import ModeRow

GREETING_STEPS = 6    # frames the hero's words take to arrive: about 96 ms
GREETING_MS = 16      # one of those frames
HERO_BAND_H = 200     # the hero's own height, so the strip cannot ride up
GREETING_WRAP = HOME_STAGE_W + 160   # the first guess: the copy column
WORDS_W = 240         # below this the words, not the stage, give way
RAIL_CARDS = 5   # the five modes the session plays after the one now


class WeekBrief(tk.Frame):
    """The last seven days in one quiet line under the ready pill.

    The first screen answers what the next press does. This line answers
    the other question a player asks before pressing: how did the week go?
    One cell is one day; a day with no decided match is a flat gap, not a
    loss. The record and the rate are words and numbers, so the strip is
    never the only way to read it.
    """

    CELLS = 7

    def __init__(self, master, app, *, reload):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self._reload = reload
        self._error = False
        self._data = None
        self._shown = None
        self.rule = tk.Frame(self, bg=T.LINE_SOFT, height=1)
        self.rule.pack(fill="x", pady=(0, T.GAP_CONTROL))
        row = tk.Frame(self, bg=T.STAGE)
        row.pack(fill="x")
        self.row = row
        self.labels = tk.Frame(row, bg=T.STAGE)
        self.labels.pack(side="left")
        self.eyebrow = T.label(self.labels, app.t("home.brief.label"),
                               size=T.EYEBROW, weight="bold", fg=T.DIM,
                               bg=T.STAGE)
        self.eyebrow.pack(side="left")
        self.strip = tk.Canvas(self.labels, width=self.CELLS * 11, height=12,
                               bg=T.STAGE, highlightthickness=0, bd=0)
        self.strip.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.rate = T.label(self.labels, "", size=T.TITLE, weight="bold",
                            fg=T.TEXT, bg=T.STAGE)
        self.rate.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.record = T.label(self.labels, "", size=T.SMALL, fg=T.MUTED,
                              bg=T.STAGE)
        self.record.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.net = T.label(self.labels, "", size=T.SMALL, fg=T.DIM,
                           bg=T.STAGE)
        self.net.pack(side="left", padx=(T.GAP_CONTROL, 0))
        # The sitting today, beside the week: wins, losses, rate and span.
        self.today = T.label(self.labels, "", size=T.SMALL, fg=T.DIM,
                             bg=T.STAGE)
        self.today.pack(side="left", padx=(T.GAP_CONTROL, 0))
        # The trophy goal for today, when one is set in Settings.
        self.goal = T.label(self.labels, "", size=T.SMALL, fg=T.DIM,
                            bg=T.STAGE)
        self.goal.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.link = T.Button(row, app.t("home.brief.history"), self._action,
                             variant="ghost", width=74,
                             height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
                             bg=T.STAGE)
        self.link.pack(side="right")
        self.bind("<Configure>", self._fit, add="+")
        self.set_loading()

    def _fit(self, event=None):
        """The strip and the secondary labels give way first in a narrow pane.

        The labels packed left and the history button packed right must fit
        the row: at the 1120x700 minimum the copy column is 508 px, so the
        strip goes first, then today's line, then the net and the record.
        The eyebrow, the rate and the goal stay.
        """
        width = event.width if event is not None else self.winfo_width()
        if width <= 1:
            return
        gap = T.GAP_CONTROL
        link_w = self.link.winfo_reqwidth()
        base = (self.eyebrow.winfo_reqwidth() + self.rate.winfo_reqwidth()
                + self.goal.winfo_reqwidth() + 2 * gap)
        room = width - link_w - base

        def need(widget):
            size = widget.winfo_reqwidth()
            return size + gap if size > 4 else 0

        items = [
            ("strip", need(self.strip) if width >= 420 else 0),
            ("today", need(self.today)),
            ("net", need(self.net)),
            ("record", need(self.record)),
        ]
        shown = {name: value > 0 for name, value in items}
        total = sum(value for _name, value in items)
        for name, value in items:
            if total <= room:
                break
            if shown[name]:
                shown[name] = False
                total -= value
        key = tuple(shown[name] for name, _value in items)
        if key == self._shown:
            return
        self._shown = key
        for child in (self.eyebrow, self.strip, self.rate, self.record,
                      self.net, self.today, self.goal):
            child.pack_forget()
        self.eyebrow.pack(side="left")
        if shown["strip"]:
            self.strip.pack(side="left", padx=(gap, 0))
        self.rate.pack(side="left", padx=(gap, 0))
        if shown["record"]:
            self.record.pack(side="left", padx=(gap, 0))
        if shown["net"]:
            self.net.pack(side="left", padx=(gap, 0))
        if shown["today"]:
            self.today.pack(side="left", padx=(gap, 0))
        self.goal.pack(side="left", padx=(gap, 0))

    def _draw_days(self, days):
        self.strip.delete("all")
        for index, day in enumerate(days[:self.CELLS]):
            if not day.get("matches"):
                fill = T.SURFACE3
            elif day.get("wins", 0) > day.get("losses", 0):
                fill = T.OK
            elif day.get("losses", 0) > day.get("wins", 0):
                fill = T.BAD
            else:
                fill = T.mix(T.SURFACE3, T.ACCENT, 0.25)
            x = index * 11.0
            T.rounded(self.strip, x, 2, x + 8, 10, 2, fill=fill, outline="")

    def set_loading(self):
        self._error = False
        self._data = None
        self.rate.configure(text="\u2026", fg=T.DIM)
        self.record.configure(text=self.app.t("home.brief.loading"), fg=T.MUTED)
        self.net.configure(text="", fg=T.DIM)
        self.today.configure(text="", fg=T.DIM)
        self.goal.configure(text="", fg=T.DIM)
        self.strip.delete("all")
        self.link.set_label(self.app.t("home.brief.history"))
        self.link.set_enabled(True)
        self.after_idle(self._fit)

    def set_brief(self, data):
        self._error = False
        self._data = data or {}
        self._draw_days(self._data.get("days") or [])
        if not self._data.get("matches"):
            self.rate.configure(text="\u2014", fg=T.DIM)
            self.record.configure(text=self.app.t("home.brief.empty"),
                                  fg=T.MUTED)
            self.net.configure(text="", fg=T.DIM)
        else:
            rate = int(round((self._data.get("rate") or 0.0) * 100))
            self.rate.configure(text="%d%%" % rate, fg=T.TEXT)
            self.record.configure(
                text=self.app.t("home.brief.record",
                                wins=self._data.get("wins", 0),
                                losses=self._data.get("losses", 0)),
                fg=T.MUTED)
            net = self._data.get("net")
            if net is None:
                self.net.configure(text="", fg=T.DIM)
            else:
                sign = "+" if net > 0 else ""
                tone = T.OK if net > 0 else (T.BAD if net < 0 else T.DIM)
                self.net.configure(
                    text=self.app.t("home.brief.net",
                                    value="%s%d" % (sign, net)),
                    fg=tone)
        self._paint_today()
        self._paint_goal()
        self.link.set_label(self.app.t("home.brief.history"))
        self.link.set_enabled(True)
        self.after_idle(self._fit)

    def _paint_goal(self):
        goal = normalise_trophy_goal(self.app.settings.get("trophy_goal", 0))
        if not goal:
            self.goal.configure(text="", fg=T.DIM)
            return
        data = self._data or {}
        net = data.get("today_trophies")
        streak = trophy_goal_streak(data.get("trophy_days") or [], goal)
        suffix = ""
        if streak["known"] and streak["days"]:
            suffix = " \u00b7 " + self.app.t("home.brief.goal_streak",
                                             days=streak["days"])
        if net is None:
            self.goal.configure(text=self.app.t("home.brief.goal_unknown") + suffix,
                                fg=T.DIM)
            return
        if net >= goal:
            self.goal.configure(
                text=self.app.t("home.brief.goal_reached", goal=goal) + suffix,
                fg=T.OK)
            return
        sign = "+" if net > 0 else ""
        self.goal.configure(
            text=self.app.t("home.brief.goal", value="%s%d" % (sign, net),
                            goal=goal) + suffix,
            fg=T.MUTED)

    def _paint_today(self):
        today = (self._data or {}).get("today") or {}
        if not int(today.get("matches") or 0):
            self.today.configure(text="", fg=T.DIM)
            return
        rate = int(round((today.get("rate") or 0.0) * 100))
        self.today.configure(
            text=self.app.t("home.brief.today",
                            wins=int(today.get("wins") or 0),
                            losses=int(today.get("losses") or 0),
                            rate=rate,
                            minutes=int(today.get("minutes") or 0)),
            fg=T.MUTED)

    def set_error(self):
        self._error = True
        self._data = None
        self.rate.configure(text="!", fg=T.BAD)
        self.record.configure(text=self.app.t("home.brief.error"), fg=T.MUTED)
        self.net.configure(text="", fg=T.DIM)
        self.today.configure(text="", fg=T.DIM)
        self.goal.configure(text="", fg=T.DIM)
        self.strip.delete("all")
        self.link.set_label(self.app.t("home.brief.retry"))
        self.link.set_enabled(True)
        self.after_idle(self._fit)

    def _action(self):
        if self._error:
            self._reload()
        else:
            self.app.show_page("history")


class GoalLine(tk.Frame):
    """Today's match goal inside the session card: one target, one bar.

    The line is part of the strip, not a second card: the target belongs to
    the session the button starts. The words carry the state; the flat bar
    is support only. A missing history read is a dash, never a zero.
    """

    def __init__(self, master, app, *, save):
        super().__init__(master, bg=T.SURFACE)
        self.app = app
        self._save = save
        self._matches = None
        self._days = None
        self._error = False
        self._ratio = 0.0
        self._minutes_left = None
        self._minutes_elapsed = None
        self._recent = None
        row = tk.Frame(self, bg=T.SURFACE)
        row.pack(fill="x")
        self.row = row
        self.label = T.label(row, app.t("home.goal.label"), size=T.EYEBROW,
                             weight="bold", fg=T.DIM, bg=T.SURFACE)
        self.label.pack(side="left")
        self.value = T.label(row, "\u2014", size=T.TITLE, weight="bold",
                             fg=T.TEXT, bg=T.SURFACE)
        self.value.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.note = T.label(row, "", size=T.SMALL, fg=T.MUTED, bg=T.SURFACE)
        self.note.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.streak = T.label(row, "", size=T.SMALL, fg=T.DIM, bg=T.SURFACE)
        self.streak.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.pace = T.label(row, "", size=T.SMALL, fg=T.DIM, bg=T.SURFACE)
        self.pace.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.button = T.Button(row, app.t("home.goal.off"), self._cycle,
                               variant="ghost", width=88,
                               height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
                               bg=T.SURFACE)
        self.button.pack(side="right")
        self.bar = tk.Canvas(self, height=4, bg=T.SURFACE,
                             highlightthickness=0, bd=0)
        self.bar.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        self.bar.bind("<Configure>", lambda _event: self._draw_bar())
        self.week_line = tk.Frame(self, bg=T.SURFACE)
        self.week = tk.Frame(self.week_line, bg=T.SURFACE)
        self.week.pack(side="left")
        self.week_cells = []
        for _ in range(7):
            cell = tk.Frame(self.week, width=14, height=6, bg=T.SURFACE3,
                            bd=0, highlightthickness=1,
                            highlightbackground=T.SURFACE3)
            cell.pack(side="left", padx=(0, 3))
            cell.pack_propagate(False)
            self.week_cells.append(cell)
        self.week_note = T.label(self.week_line, "", size=T.SMALL,
                                 fg=T.DIM, bg=T.SURFACE)
        self.week_note.pack(side="left", padx=(T.GAP_CONTROL, 0))
        # The tilt guard reads the newest decided matches, newest first:
        # a run inside one sitting, never losses added across two days.
        self.tilt = T.label(self.week_line, "", size=T.SMALL, fg=T.DIM,
                            bg=T.SURFACE)
        self.tilt.pack(side="left", padx=(T.GAP_CONTROL, 0))
        # The two guards that end a sitting: the time limit button and the
        # panic key that stops from any window. They sit at the right of the
        # same line, so the week, the tilt guard, the limit and the key read
        # as one row.
        self.limit_btn = T.Button(
            self.week_line, app.t("home.limit.off"), self._cycle_limit,
            variant="ghost", width=96, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.limit_btn.pack(side="right")
        self.panic_hint = T.label(self.week_line, app.t("home.panic.hint"),
                                  size=T.EYEBROW, fg=T.DIM, bg=T.SURFACE)
        self.panic_hint.pack(side="right", padx=(4, T.GAP_CONTROL))
        self.panic_key = T.Keycap(self.week_line, panic.label(panic.PANIC_KEY),
                                  font_size=T.EYEBROW, bg=T.SURFACE)
        self.panic_key.pack(side="right", pady=(2, 0))
        self.week_line.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        self.bind("<Configure>", self._fit, add="+")
        self.refresh()

    def _goal(self):
        return normalise_goal(self.app.settings.get("match_goal", 0))

    def _cycle(self):
        self.app.settings["match_goal"] = next_goal(self._goal())
        self._save()
        self.refresh()

    def _limit(self):
        return normalise_limit(self.app.settings.get("session_limit", 0))

    def _cycle_limit(self):
        self.app.settings["session_limit"] = next_limit(self._limit())
        self._save()
        self.refresh()

    def set_matches(self, matches):
        self._error = False
        self._matches = matches
        self.refresh()

    def set_days(self, days):
        """The saved seven days, newest last; a gap stops the streak."""
        self._days = list(days or [])
        self.refresh()

    def set_recent(self, rows):
        """The newest decided matches, newest first, for the tilt guard."""
        self._recent = list(rows or [])
        self.refresh()

    def snapshot(self):
        """The goal and its streak for the read-only setup screen."""
        state = goal_streak(self._days, self._goal())
        return {"goal": state["goal"], "days": state["days"],
                "known": state["known"]}

    def set_waiting(self):
        self._error = False
        self._matches = None
        self.refresh()

    def set_unknown(self):
        self._error = True
        self._matches = None
        self.refresh()

    def refresh(self):
        goal = self._goal()
        state = goal_state(self._matches, goal)
        self._ratio = state["ratio"]
        if self._error:
            value, note, tone = "\u2014", self.app.t("home.goal.unknown"), T.BAD
        elif state["missing"]:
            value, note, tone = "\u2014", self.app.t("home.goal.waiting"), T.DIM
        elif goal == 0:
            value = str(state["count"])
            note = self.app.t("home.goal.today")
            tone = T.TEXT if state["count"] else T.DIM
        elif state["count"] == 0:
            value = self.app.t("home.goal.value", done=0, goal=goal)
            note = self.app.t("home.goal.none")
            tone = T.MUTED
        elif state["reached"]:
            value = self.app.t("home.goal.value", done=goal, goal=goal)
            note = self.app.t("home.goal.reached")
            tone = T.OK
        else:
            value = self.app.t("home.goal.value", done=state["count"], goal=goal)
            note = self.app.t("home.goal.left", count=state["left"])
            tone = T.TEXT
        self.value.configure(text=value, fg=tone)
        self.note.configure(text=note)
        streak = goal_streak(self._days, goal)
        if streak["goal"] == 0 or not streak["known"]:
            self.streak.configure(text="")
        elif streak["days"]:
            self.streak.configure(
                text=self.app.t("home.goal.streak", days=streak["days"]),
                fg=T.OK if streak["days"] >= 2 else T.DIM)
        else:
            self.streak.configure(text=self.app.t("home.goal.streak.none"),
                                  fg=T.DIM)
        self.button.set_label(self.app.t("home.goal.set", goal=goal)
                              if goal else self.app.t("home.goal.off"))
        now = time.localtime()
        minutes = self._minutes_left
        if minutes is None:
            minutes = 24 * 60 - (now.tm_hour * 60 + now.tm_min)
        elapsed = self._minutes_elapsed
        if elapsed is None:
            elapsed = now.tm_hour * 60 + now.tm_min
        state = goal_pace(self._matches, goal, minutes)
        if state["state"] == "open":
            text = self.app.t("home.goal.pace.need",
                              rate="%.1f" % state["per_hour"])
            forecast = goal_forecast(self._matches, goal, minutes, elapsed)
            if forecast["state"] == "eta":
                text += " \u00b7 " + self.app.t(
                    "home.goal.eta",
                    time=goal_minutes_text(forecast["minutes"]))
        elif state["state"] == "late":
            text = self.app.t("home.goal.pace.late")
        else:
            text = ""
        self.pace.configure(text=text)
        week = goal_week(self._days, goal)
        if goal == 0 or not week["known"]:
            self.week_note.configure(text="")
            for cell in self.week_cells:
                cell.configure(bg=T.SURFACE, highlightbackground=T.SURFACE3)
                if cell.winfo_manager():
                    cell.pack_forget()
        else:
            self.week_note.configure(
                text=self.app.t("home.goal.week", met=week["met"],
                                total=len(week["cells"])))
            cells = week["cells"]
            for index, cell in enumerate(self.week_cells):
                if not cell.winfo_manager():
                    cell.pack(side="left", padx=(0, 3))
                if index < len(cells):
                    state = cells[index]["state"]
                    cell.configure(bg=T.OK if state == "met" else T.SURFACE3,
                                   highlightbackground=T.SURFACE3)
                else:
                    cell.configure(bg=T.SURFACE,
                                   highlightbackground=T.SURFACE3)
        limit = self._limit()
        self.limit_btn.set_label(
            self.app.t("home.limit.set", minutes=limit) if limit
            else self.app.t("home.limit.off"))
        tilt = tilt_state(self._recent, self.app.settings.get("tilt_guard", 0))
        if tilt["state"] == "break":
            self.tilt.configure(
                text=self.app.t("home.tilt.break", minutes=tilt["minutes"]),
                fg=T.BAD)
        elif tilt["state"] == "clear" and tilt["losses"] > 0:
            key = "home.tilt.line_one" if tilt["losses"] == 1 else "home.tilt.line"
            self.tilt.configure(
                text=self.app.t(key, losses=tilt["losses"], limit=tilt["threshold"]),
                fg=T.MUTED)
        else:
            self.tilt.configure(text="")
        self._draw_bar()

    def _draw_bar(self):
        self.bar.delete("all")
        width = max(1, self.bar.winfo_width())
        T.rounded(self.bar, 0, 0, width, 3, 2, fill=T.SURFACE3, outline="")
        if self._ratio > 0:
            fill = max(3, (width - 1) * self._ratio)
            T.rounded(self.bar, 0, 0, fill, 3, 2,
                      fill=T.OK if self._ratio >= 1.0 else T.ACCENT,
                      outline="")

    def _fit(self, event=None):
        """The bar and the note give way first; the number and button stay."""
        width = event.width if event is not None else self.winfo_width()
        if width <= 1:
            return
        if width < 420:
            if self.note.winfo_manager():
                self.note.pack_forget()
            if self.pace.winfo_manager():
                self.pace.pack_forget()
            if self.streak.winfo_manager():
                self.streak.pack_forget()
            if self.bar.winfo_manager():
                self.bar.pack_forget()
            if self.week_line.winfo_manager():
                self.week_line.pack_forget()
        else:
            if not self.note.winfo_manager():
                self.note.pack(side="left", padx=(T.GAP_CONTROL, 0),
                               before=self.button)
            if not self.streak.winfo_manager():
                self.streak.pack(side="left", padx=(T.GAP_CONTROL, 0),
                                 before=self.button)
            if not self.pace.winfo_manager():
                self.pace.pack(side="left", padx=(T.GAP_CONTROL, 0),
                               before=self.button)
            if not self.bar.winfo_manager():
                self.bar.pack(fill="x", pady=(T.GAP_CONTROL, 0))
            if not self.week_line.winfo_manager():
                self.week_line.pack(fill="x", pady=(T.GAP_CONTROL, 0))


class HomePage(tk.Frame):
    """The whole app in one screen: a greeting, a mode, one button and the queue.

    The page is four bands, so the eye reads it in one pass: the hero (the
    greeting on the left, the stage on the right), the strip (the mode switch,
    the pause and the one button), the band (what the session will play) and
    the rail (the modes after the one now). A fixed hero height keeps the
    strip from moving when the greeting is a long name instead of two words.
    """

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self._reveal_job = None
        self._compact = False
        self._narrow = False
        self._update_visible = False
        self._layout_job = None
        self._strip_job = None
        self.jobs = PageJobs(self)
        self.bind("<Map>", self._on_map, add="+")
        self.bind("<Destroy>", self._stop_reveal, add="+")
        self.bind("<Destroy>", self._stop_layout, add="+")
        self.bind("<Configure>", self._fit_layout, add="+")

        self.backdrop = HomeBackdrop(self)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)

        page = tk.Frame(self, bg=T.STAGE)
        page.pack(fill="both", expand=True, padx=T.PAD_PAGE_X,
                  pady=(T.PAD_PAGE, 0))
        self.page = page
        # The stack sits in the upper third: most of the spare height goes
        # under it, so a tall window does not float the hero in the middle.
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=7)
        tk.Frame(page, bg=T.STAGE).grid(row=0, column=0, sticky="nsew")
        self.stack = tk.Frame(page, bg=T.STAGE)
        self.stack.grid(row=1, column=0, sticky="ew")
        tk.Frame(page, bg=T.STAGE).grid(row=2, column=0, sticky="nsew")
        self._build_hero()
        self._build_strip()
        self._build_band()
        self._build_rail()

        self.sync()

    # -------------------------------------------------------------- hero
    def _build_hero(self):
        # The words keep the eye and the stage answers them: the greeting
        # is the one loud sentence on the page, and the mark is the theatre
        # beside it, as a photograph would be on another app's dashboard.
        hero = tk.Frame(self.stack, bg=T.STAGE, height=HERO_BAND_H)
        hero.pack(fill="x")
        hero.pack_propagate(False)
        self.hero = hero
        # The theatre is packed before the words, and the words wrap: a long
        # account takes its column's lines, never the stage's width.
        self.stage = HeroStage(hero, self.app, bg=T.STAGE)
        self.stage.pack(side="right", anchor="n", pady=(20, 0))

        copy = tk.Frame(hero, bg=T.STAGE)
        # fill="both" matters: a parcel that only grows sideways leaves the
        # default centre anchor free to centre the words instead of the left.
        copy.pack(side="left", fill="both", expand=True)
        self.copy = copy
        self.greeting = T.label(copy, "", size=T.GREETING, weight="bold",
                                fg=T.TEXT, bg=T.STAGE,
                                wraplength=GREETING_WRAP)
        self.greeting.pack(anchor="w", pady=(24, 0))
        self._tagline_text = self.app.t("home.tagline")
        self.tagline = T.label(copy, self._tagline_text, size=T.BODY,
                               fg=T.MUTED, bg=T.STAGE)
        self.tagline.pack(anchor="w", pady=(T.GAP_ROW, 0))
        # The copy column is narrower at 150% than the tagline: hide the
        # secondary line rather than cut it, and restore it when it fits.
        self.after_idle(self._fit_tagline)
        # The pill stays beside the greeting: a state is read before the
        # button that changes it, and the band is about the queue.
        self.status = T.Pill(copy, self.app.t("home.ready"), tone=T.MUTED,
                             bg=T.STAGE)
        self.status.pack(anchor="w", pady=(T.PAD_CARD, 0))
        self.brief = WeekBrief(copy, self.app, reload=self._refresh_brief)
        self.brief.pack(anchor="w", fill="x", pady=(T.PAD_CARD, 0))
        # A column that changes size re-wraps the words once. A label alone
        # does not clip: it would push the stage, so the width is a promise.
        copy.bind("<Configure>", self._wrap_greeting, add="+")

    # ------------------------------------------------------------- strip
    def _build_strip(self):
        # One panel, one row: the mode on the left and the pause beside the
        # button on the right. Every action is 56 px, so the two hands of
        # the page end on the same baseline at every scale.
        strip = tk.Frame(self.stack, bg=T.STAGE)
        strip.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        control = T.Panel(strip, fill=T.SURFACE,
                          border=T.mix(T.LINE, T.ACCENT, 0.26),
                          radius=T.RADIUS_CARD, pad=T.PAD_CARD, bg=T.STAGE)
        control.pack(fill="x")
        self.control = control
        body = control.body
        self.strip_body = body
        row = tk.Frame(body, bg=T.SURFACE)
        row.pack(fill="x")
        self.strip_row = row
        left = tk.Frame(row, bg=T.SURFACE)
        left.pack(side="left")
        self.strip_left = left
        T.label(left, self.app.t("home.mode"), size=T.EYEBROW,
                weight="bold", fg=T.DIM, bg=T.SURFACE).pack(anchor="w")
        switch = tk.Frame(left, bg=T.SURFACE)
        switch.pack(anchor="w", pady=(T.GAP_CONTROL, 0))
        T.IconButton(switch, "chevron_left", lambda: self.step_mode(-1),
                     size=30, bg=T.SURFACE).pack(side="left")
        self.mode_icon = tk.Canvas(switch, width=30, height=30, bg=T.SURFACE,
                                  highlightthickness=0, bd=0)
        self.mode_icon.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.mode_lbl = T.label(switch, "", size=T.TITLE, weight="bold",
                                fg=T.TEXT, bg=T.SURFACE)
        self.mode_lbl.pack(side="left", padx=T.GAP_ROW)
        T.IconButton(switch, "chevron", lambda: self.step_mode(1),
                     size=30, bg=T.SURFACE).pack(side="left")

        right = tk.Frame(row, bg=T.SURFACE)
        right.pack(side="right")
        self.strip_right = right
        actions = tk.Frame(right, bg=T.SURFACE)
        actions.pack()
        self.strip_actions = actions
        # The heart of the strip carries the update action as well: the
        # header pill is the app-wide entry, and this one is the same check
        # where the session starts, beside stop and start.
        self.update_pill = T.Pill(actions, self.app.t("updates.button"),
                                  tone=T.MUTED, dot=False, bg=T.SURFACE,
                                  command=self.app.update_button)
        self.update_pill.pack(side="left", padx=(0, T.GAP_CONTROL))
        # The pause is the dashboard's second action, not a Home invention:
        # a session that can be held says so here as well, and an idle shell
        # has nothing to hold, so the action starts switched off. It sits on
        # Start's own line, which leaves the strip the same height.
        self.pause = T.Button(actions, self.app.t("action.pause"),
                               self.app.toggle_pause, variant="ghost",
                               width=96, height=56, icon_name="pause",
                               font_size=T.LABEL, bg=T.SURFACE)
        self.pause.pack(side="left", padx=(0, T.GAP_CONTROL))
        self.button = T.Button(actions, self.app.t("home.start"), self._primary,
                               variant="primary", width=HOME_STAGE_W,
                               height=56, icon_name="play",
                               font_size=T.TITLE, bg=T.SURFACE)
        self.button.pack(side="left")
        self.goal = GoalLine(body, self.app, save=self._save_goal)
        self.goal.pack(fill="x", pady=(T.GAP_CARD, 0))
        # A full-width card keeps the canvas' own 1 px height until it is
        # asked for its content's: without the fit the strip is a line.
        control.fit()

    # -------------------------------------------------------------- band
    def _build_band(self):
        # One band, three readings: the brawler the mode picked, the queue it
        # belongs to and the playstyle it runs. The mode itself is the strip
        # right above, so the band does not print it a second time; one line
        # of labels with the value under each says what the next press does.
        band = T.Panel(self.stack, fill=T.SURFACE, border=T.LINE_SOFT,
                       radius=T.RADIUS_CARD, pad=T.PAD_CARD, bg=T.STAGE)
        band.pack(fill="x", pady=(T.GAP_CARD, 0))
        self.band = band
        grid = tk.Frame(band.body, bg=T.SURFACE)
        grid.pack(fill="x")
        self.band_grid = grid
        self._band_cells = []
        for column in range(2):
            grid.columnconfigure(column, weight=1)
        pick_cell, pick_caption = self._cell(
            grid, 0, self.app.t("home.band.pick"), None)[:2]
        avatar = tk.Frame(pick_cell, bg=T.SURFACE)
        avatar.pack(anchor="w", pady=(T.GAP_CONTROL, 0))
        self.pick_avatar = tk.Canvas(avatar, width=26, height=26,
                                     bg=T.SURFACE, highlightthickness=0,
                                     bd=0)
        self.pick_avatar.pack(side="left")
        self.pick_name = T.label(avatar, "", size=T.TITLE, weight="bold",
                                 fg=T.TEXT, bg=T.SURFACE)
        self.pick_name.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self._pick_photo = None
        style_cell, style_caption, self.band_playstyle = self._cell(
            grid, 1, self.app.t("home.band.playstyle"))
        self._band_cells = [(pick_cell, pick_caption),
                            (style_cell, style_caption)]
        self._bind_cell(pick_cell, pick_caption, "brawlers")
        self._bind_cell(style_cell, style_caption, "playstyles")
        # A full-width card keeps the canvas' own 1 px height until it is
        # asked for its content's: without the fit the band is a line.
        band.fit()

    # -------------------------------------------------------------- rail
    def _build_rail(self):
        """The queue the band counts, one mode at a time.

        The band says how many modes the session will play; the rail says
        which, in the brain's order: the five after the mode the session is
        on. It is the dashboard's queue card in one row, so a mode reads the
        same everywhere in the app, and it fills the page's foot that the
        three bands were leaving to the air alone.
        """
        rail = tk.Frame(self.stack, bg=T.STAGE)
        rail.pack(fill="x", pady=(T.GAP_SECTION, 0))
        self.rail = rail
        head = tk.Frame(rail, bg=T.STAGE)
        head.pack(fill="x")
        T.label(head, self.app.t("home.next"), size=T.EYEBROW,
                weight="bold", fg=T.DIM, bg=T.STAGE).pack(side="left")
        self.rail_pos = T.label(head, "", size=T.EYEBROW, fg=T.MUTED,
                                 bg=T.STAGE)
        self.rail_pos.pack(side="right")
        body = tk.Frame(rail, bg=T.STAGE)
        body.pack(fill="x", pady=(T.GAP_ROW, 0))
        self.rail_cards = []
        for column in range(RAIL_CARDS):
            body.columnconfigure(column, weight=1, uniform="rail")
            card = ModeRow(body, self.app, compact=True)
            # One padx on every column: the grid gives a column its own
            # padding, so the last card without it was 12 px wider than
            # the others, and the rail's cards did not share one width.
            card.grid(row=0, column=column, sticky="nsew",
                      padx=(0, T.GAP_CARD))
            self.rail_cards.append(card)

    def _cell(self, grid, column, caption, text=""):
        """One reading of the band: its small caption over its value.

        The pick has a face and a name instead of a line of text, and an
        empty value would push them below the other cells' values: it asks
        for no value at all.
        """
        cell = tk.Frame(grid, bg=T.SURFACE)
        cell.grid(row=0, column=column, sticky="nw", padx=(0, T.GAP_CARD))
        cap = T.label(cell, caption, size=T.EYEBROW, weight="bold", fg=T.DIM,
                      bg=T.SURFACE)
        cap.pack(anchor="w")
        if text is None:
            return cell, cap
        value = T.label(cell, text, size=T.TITLE, weight="bold", fg=T.TEXT,
                        bg=T.SURFACE)
        value.pack(anchor="w", pady=(T.GAP_CONTROL, 0))
        return cell, cap, value

    def _bind_cell(self, cell, caption, page):
        """A band reading opens the page that can change it.

        The band answers what the next press will play; clicking its pick or
        its playstyle is the shortest path to the page that owns that value.
        The caption answers the pointer and the keyboard, so the cell reads
        as a control without a second button on Home.
        """
        def open_page(_event=None):
            self.app.show_page(page)
            return "break"

        def mark(on):
            caption.configure(fg=T.ACCENT if on else T.DIM)

        cell.configure(takefocus=True, cursor="hand2")
        for widget in (cell, caption):
            widget.bind("<Button-1>", open_page)
            widget.bind("<Enter>", lambda e: mark(True))
            widget.bind("<Leave>", lambda e: mark(False))
        cell.bind("<FocusIn>", lambda e: mark(True))
        cell.bind("<FocusOut>", lambda e: mark(False))
        cell.bind("<space>", open_page)
        cell.bind("<Return>", open_page)
    # ------------------------------------------------------------ state
    def _greeting(self) -> str:
        return greet(self.app, time.localtime().tm_hour)

    def _primary(self):
        """Start, stop, or leave a source Python cannot kill.

        A blocked capture cannot be joined safely, so the only action that
        frees it is closing the app. The one button says that instead of
        staying disabled and leaving the user with no way out but the frame.
        """
        if not self.app.primary_action():
            self.app.toggle()

    def step_mode(self, delta: int):
        ids = [mode.id for mode in MODES.values()]
        try:
            index = ids.index(self.app.mode_id)
        except ValueError:
            index = 0
        # `set_mode` mirrors the Home from the app: the strip and the rail
        # hear about the change once, not on a second repaint here.
        self.app.set_mode(ids[(index + delta) % len(ids)])

    def _sync_rail(self):
        """The rail is what the session plays after the mode it is on.

        The mode itself is the strip right above, so the rail does not
        print it a second time: the first card is the next mode and the
        fifth is the one after that. Pressing a card is the same press as
        a row on the queue page. The order wraps, like the strip's arrows
        and the queue's grid: the last mode is followed by the first one.
        """
        ids = [mode.id for mode in MODES.values()]
        try:
            index = ids.index(self.app.mode_id)
        except ValueError:
            index = 0
        count = len(ids)
        first = (index + 1) % count
        self.rail_pos.configure(text=self.app.t("home.queue.position",
                                                i=first + 1, n=count))
        for column, card in enumerate(self.rail_cards):
            mode = get(ids[(first + column) % count])
            card.set_mode(mode, False)

    def _rail_visible(self) -> bool:
        """The rail paints for the Home on a window a person can see.

        Every page stays mapped behind the one in front, so ``ismapped``
        alone would let a mode change for another page decode the Home's
        five maps; the page in front decides, and the window must be up.
        """
        return (bool(self.rail_cards) and self.app.current_page == "home"
                and bool(self.app.winfo_ismapped()))

    def on_show(self):
        self.stage.resume()
        self.sync()
        self._start_reveal()
        self._refresh_brief()

    def on_hide(self):
        self.stage.pause()
        self._stop_reveal()
        self.jobs.stop()

    def _refresh_brief(self):
        """Read the week off the paint path and show the waiting line."""
        self.brief.set_loading()
        self.goal.set_waiting()
        self.jobs.submit(week_brief, apply=self._brief_loaded)

    def _brief_loaded(self, result, error):
        if error is not None or result is None:
            self.brief.set_error()
            self.goal.set_unknown()
        else:
            self.brief.set_brief(result)
            days = (result or {}).get("days") or []
            # A damaged last row is unknown, not zero: `.get` used to raise
            # when the newest entry was not a mapping.
            last = days[-1] if days else None
            today = last.get("matches", 0) if isinstance(last, dict) else (
                0 if not days else None)
            self.goal.set_days(days)
            self.goal.set_recent((result or {}).get("recent") or [])
            self.goal.set_matches(today)

    def _save_goal(self):
        """Save the goal through the same settings writer as every control."""
        self.app._save()

    # -------------------------------------------------------- the arrival
    def _on_map(self, _event=None):
        """The first screen arrives when its window is mapped.

        The page is built before the window is shown, so ``on_show`` runs
        with nothing to fade yet: the map is the app's first arrival.
        """
        self._start_reveal()
        # The first map is a real show of the Home: the rail takes its
        # five modes here, and a hidden window stays undecoded.
        if self._rail_visible():
            self._sync_rail()

    def _wrap_greeting(self, event):
        """A long account wraps inside its column, never under the stage."""
        width = event.width if hasattr(event, "width") else int(event)
        wrap = max(WORDS_W, width - 2)
        if int(self.greeting.cget("wraplength")) != wrap:
            self.greeting.configure(wraplength=wrap)
        tagline = fit(self._tagline_text, wrap, T.BODY)
        if str(self.tagline.cget("text")) != tagline:
            self.tagline.configure(text=tagline)
        self._fit_tagline()

    def _fit_tagline(self):
        """The tagline is secondary: hide it before it cuts a letter.

        At 150% the copy column is narrower than the phrase, and a label
        that does not fit its column loses its descenders. The greeting
        is the page's one loud line; the tagline gives way first.
        """
        if not self.tagline.winfo_exists() or self._compact:
            if self.tagline.winfo_ismapped():
                self.tagline.pack_forget()
            return
        room = self.tagline.master.winfo_width()
        if room <= 1:
            return
        if room < 520:
            self.tagline.pack_forget()
        elif not self.tagline.winfo_ismapped():
            self.tagline.pack(anchor="w", pady=(T.GAP_ROW, 0))

    # ----------------------------------------------------------- compact
    def _fit_layout(self, event=None):
        """Drop the theatre and the rail when the scaled page cannot hold them.

        At 150% on the 1120x700 minimum the six bands ask for 676 px in a
        588 px page, and below 600 px at any scale they cannot fit either.
        The greeting is the page's one loud line and keeps its 34 pt step;
        the stage and the five-mode rail are the parts that give way. The
        mode strip, Start and the band stay. At 1280x720 both are back.
        """
        if event is not None and event.widget is not self:
            return
        if self._layout_job is not None:
            return
        self._layout_job = self.after_idle(self._settle_layout)

    def _settle_layout(self):
        self._layout_job = None
        if not self.winfo_exists():
            return
        # A hidden test window is 1 px tall before it is mapped: compacting
        # there would hide the queue the test is about to press. Only a
        # window that is really on screen gives up its theatre and rail.
        width = self.winfo_width()
        narrow = width < 620
        compact = self.winfo_ismapped() and (
            self.winfo_height() < 600 or narrow)
        if (compact, narrow) != (self._compact, self._narrow):
            self._compact = compact
            self._narrow = narrow
            self.greeting.configure(text=self._greeting())
            if compact:
                self.stage.pack_forget()
                self.rail.pack_forget()
            else:
                self.stage.pack(side="right", anchor="n", pady=(20, 0),
                                before=self.copy)
                self.rail.pack(fill="x", pady=(T.GAP_SECTION, 0),
                               after=self.band)
            # A short or narrow page cannot hold the theatre's 200 px: the
            # words keep the band's top and the strip comes up under them.
            # At 360x640 there is no room for the greeting, the tagline,
            # the week strip, the goal and the band: the narrow page keeps
            # the greeting and the state, and the goal stays in the strip
            # area the dashboard and the setup screen already own.
            if narrow:
                self.tagline.pack_forget()
                self.brief.pack_forget()
                self.goal.pack_forget()
                # 30 px keeps "Good morning" on one line in the 246 px the
                # copy column keeps at 360; 40 wrapped and clipped.
                self.greeting.configure(font=T.font(30, "bold"))
            else:
                self.tagline.pack(anchor="w", pady=(T.GAP_ROW, 0),
                                  before=self.status)
                self.brief.pack(anchor="w", fill="x",
                                pady=(T.PAD_CARD, 0))
                self.goal.pack(fill="x", pady=(T.GAP_CARD, 0))
                self.greeting.configure(font=T.font(T.GREETING, "bold"))
            self.hero.configure(
                height=120 if (compact and not narrow) else
                (112 if narrow else HERO_BAND_H))
            self._apply_strip_layout(narrow)
            self._apply_band_layout(narrow)
            self._fit_tagline()
            self._wrap_greeting(self.copy.winfo_width())
        self._fit_tagline()
        if narrow or width < 1000:
            # The stacked or shortened body is only measurable after Tk has
            # laid it out.
            T.cancel(self, self._strip_job)
            self._strip_job = self.after_idle(self._size_strip)

    def set_update_visible(self, visible: bool, text: str = ""):
        """The strip's update chip only shows when a newer release exists."""
        self._update_visible = bool(visible)
        if text:
            self.update_pill.set(text, tone=T.ACCENT)
        self._apply_strip_layout(self._narrow)
        T.cancel(self, self._strip_job)
        self._strip_job = self.after_idle(self._size_strip)

    def _apply_strip_layout(self, narrow: bool):
        """One row on a wide page, a stack on a narrow one.

        The 340 px primary action and the pause beside it cannot share a
        360 px card: below 760 px the mode moves above the actions and the
        button takes the card's full width, with update and pause above it.
        """
        if narrow:
            self.strip_left.pack_forget()
            self.strip_right.pack_forget()
            self.strip_left.pack(fill="x", anchor="w")
            self.strip_right.pack(fill="x", anchor="w",
                                  pady=(T.GAP_CONTROL, 0))
            self.strip_actions.pack(fill="x")
            # The button takes a row of its own. Packing it by `bottom`
            # before the two chips keeps it out of the cavity they leave:
            # a later top-pack would be squeezed into 50 px beside them.
            self.button.pack_forget()
            self.update_pill.pack_forget()
            self.pause.pack_forget()
            self.button.pack(side="bottom", fill="x", pady=(T.GAP_ROW, 0))
            if self._update_visible:
                self.update_pill.pack(side="left", padx=(0, T.GAP_ROW))
            self.pause.pack(side="left", padx=(0, T.GAP_ROW))
        else:
            self.strip_left.pack_forget()
            self.strip_right.pack_forget()
            self.strip_left.pack(side="left")
            self.strip_right.pack(side="right")
            self.strip_actions.pack()
            # Forget first: pack() on an already-packed widget keeps its old
            # place, so a chip that was hidden would land after the button.
            self.update_pill.pack_forget()
            self.pause.pack_forget()
            self.button.pack_forget()
            if self._update_visible:
                self.update_pill.pack(side="left", padx=(0, T.GAP_CONTROL))
            self.pause.pack(side="left", padx=(0, T.GAP_CONTROL))
            self.button.pack(side="left")
            self.button.resize(HOME_STAGE_W)
        self.control.fit()

    def _size_strip(self):
        """Give the stacked button the card's width once Tk knows it."""
        self._strip_job = None
        if not self.button.winfo_exists():
            return
        if self._narrow:
            room = self.strip_actions.winfo_width()
        else:
            body = self.control.body.winfo_width()
            room = (body - self.strip_left.winfo_reqwidth()
                    - self.update_pill.winfo_reqwidth()
                    - self.pause.winfo_reqwidth() - 4 * T.GAP_CONTROL)
            room = min(room, HOME_STAGE_W)
        if room > 1:
            self.button.resize(room)
            self.control.fit()

    def _apply_band_layout(self, narrow: bool):
        """Two readings side by side, or one above the other at 360 px."""
        if narrow:
            for row, (cell, _caption) in enumerate(self._band_cells):
                cell.grid_configure(row=row, column=0, sticky="w",
                                    padx=0, pady=(0, T.GAP_CARD))
        else:
            for column, (cell, _caption) in enumerate(self._band_cells):
                cell.grid_configure(row=0, column=column, sticky="nw",
                                    padx=(0, T.GAP_CARD), pady=0)
        # The grid re-flows on the idle pass that follows the re-grid, so a
        # fit here would size the card to the row it no longer has: the
        # stacked card came out 7 px short of its own second cell at 360.
        self.band.fit()
        self.after_idle(self._fit_band)

    def _fit_band(self):
        """Size the band after the stacked rows have re-flowed."""
        if self.winfo_exists():
            self.band.fit()

    def _stop_layout(self, event=None):
        if event is not None and event.widget is not self:
            return
        job, self._layout_job = self._layout_job, None
        T.cancel(self, job)
        strip, self._strip_job = self._strip_job, None
        T.cancel(self, strip)

    def _start_reveal(self):
        """The hero arrives in six frames; a hidden window stays still.

        Only the words fade: a colour write does not re-fit the panel, so
        the page that opens a session does not pay for a layout it already
        has. Tests, the selftest and the README captures build the page
        with the animation off and read the final colours at once.
        """
        self._stop_reveal()
        if not self.app.animations or not self.winfo_ismapped():
            return
        # Start from the page's own floor, not from a sixth of the way: the
        # first frame is the fade's first frame, not a visible jump.
        self.greeting.configure(fg=T.STAGE)
        self.tagline.configure(fg=T.STAGE)
        self._reveal_job = self.after(GREETING_MS, self._reveal_step, 1)

    def _reveal_step(self, step):
        self._reveal_job = None
        if not self.winfo_exists() or not self.app.animations:
            return
        t = min(1.0, step / float(GREETING_STEPS))
        self.greeting.configure(fg=T.mix(T.STAGE, T.TEXT, t))
        self.tagline.configure(fg=T.mix(T.STAGE, T.MUTED, t))
        if step < GREETING_STEPS:
            self._reveal_job = self.after(GREETING_MS, self._reveal_step,
                                          step + 1)

    def _stop_reveal(self, _event=None):
        job, self._reveal_job = self._reveal_job, None
        T.cancel(self, job)
        try:
            self.greeting.configure(fg=T.TEXT)
            self.tagline.configure(fg=T.MUTED)
        except tk.TclError:
            pass

    # ----------------------------------------------------------- drawing
    def _draw_mode_icon(self, mode):
        self.mode_icon.delete("all")
        T.rounded(self.mode_icon, 0, 0, 29, 29, 9,
                  fill=T.mix(T.SURFACE2, T.ACCENT, 0.10),
                  outline=T.mix(T.LINE, T.ACCENT, 0.18))
        T.icon(self.mode_icon, T.OBJECTIVE_ICONS.get(mode.objective, "target"),
               15, 15, size=16, color=T.ACCENT, width=1.5)

    def _draw_pick(self, brawler):
        self.pick_avatar.delete("all")
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.pick_avatar, 0, 0, 25, 25, 8,
                  fill=T.mix(T.SURFACE2, color, 0.20),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 26)
        if photo is not None:
            self.pick_avatar.create_image(12, 12, image=photo)
            self._pick_photo = photo
        else:
            self.pick_avatar.create_text(12, 12, text=brawler.initials,
                                          fill=color, font=T.font(T.SMALL,
                                                                  "bold"))

    def sync(self):
        """One repaint from the app's own state, never a second copy of it."""
        running = self.app.runner is not None
        # A paused session is still a session (Stop, not Start), and it is
        # not a live one: the chip must not breathe green over a held clock.
        paused = running and bool(getattr(self.app, "paused", False))
        controller = getattr(self.app, "controller", None)
        stopping = running and bool(getattr(controller, "_stopping", False))
        stalled = running and bool(getattr(controller, "_watchdogged", False))
        self.stage.set_live(running and not paused and not stopping
                            and not stalled)
        self.button.set_label(self.app.t("state.close_app") if stalled
                              else (self.app.t("state.stopping") if stopping
                                    else (self.app.t("home.stop") if running
                                          else self.app.t("home.start"))),
                              "power" if stalled else ("stop" if running
                                                       else "play"))
        self.button.set_enabled(not stopping)
        if stalled:
            self.status.set(self.app.t("state.stalled"), tone=T.BAD,
                            fill=T.mix(T.SURFACE, T.BAD, 0.10),
                            border=T.mix(T.LINE, T.BAD, 0.35))
        elif stopping:
            self.status.set(self.app.t("state.stopping"), tone=T.ACCENT,
                            fill=T.ACCENT_TINT,
                            border=T.mix(T.LINE, T.ACCENT, 0.4))
        elif paused:
            self.status.set(self.app.t("home.paused"), tone=T.ACCENT,
                            fill=T.ACCENT_TINT,
                            border=T.mix(T.LINE, T.ACCENT, 0.4))
        elif running:
            # A stalled or failed session still has a runner object while
            # the thread is being given up. Home says what the top status
            # says instead of claiming it is running on its own.
            pill = self.app.status_pill
            if pill.text != self.app.t("home.running"):
                self.status.set(pill.text, tone=pill.tone,
                                fill=pill.fill or T.SURFACE,
                                border=pill.border or T.LINE_SOFT)
            else:
                self.status.set(self.app.t("home.running"), tone=T.OK,
                                fill=T.mix(T.SURFACE, T.OK, 0.10),
                                border=T.mix(T.LINE, T.OK, 0.35))
        else:
            # At rest the Home says «Listo», not a second «Idle»: the top
            # pill already says there is no session, and the hero's job is
            # the button it sits above. After a failure it still says what
            # the top of the app says, so «Fallida» cannot become «Listo».
            pill = self.app.status_pill
            if pill.text == self.app.t("stage.idle"):
                self.status.set(self.app.t("home.ready"), tone=T.MUTED,
                                fill=T.SURFACE2, border=T.LINE)
            else:
                self.status.set(pill.text, tone=pill.tone,
                                fill=pill.fill or T.SURFACE,
                                border=pill.border or T.LINE_SOFT)
        # The pause is a state, not a second stop: a tick must not relabel
        # a held clock as running, and an idle shell has nothing to hold.
        self.pause.set_enabled(running and not stopping and not stalled)
        # A session that is closing is not a held clock: the resume is
        # only offered while the session can still be held.
        held = paused and not stopping and not stalled
        self.pause.set_label(
            self.app.t("action.resume" if held else "action.pause"),
            "play" if held else "pause")
        mode = get(self.app.mode_id)
        self.mode_lbl.configure(text=mode.name)
        self._draw_mode_icon(mode)
        # The rail's five maps are decoded for the Home on a window a
        # person can see: a mode change while another page is open is no
        # reason to decode five minis the Home paints when it is shown.
        if self._rail_visible():
            self._sync_rail()
        self.greeting.configure(text=self._greeting())
        pick = getattr(self.app, "pick", None)
        if pick is not None:
            self.pick_name.configure(text=pick.name)
            self.band_playstyle.configure(
                text=os.path.basename(self.app.playstyle_file))
            self._draw_pick(getattr(pick, "brawler", pick))
        else:
            self.pick_name.configure(text="")
            self.band_playstyle.configure(text="")
            self._pick_photo = None
