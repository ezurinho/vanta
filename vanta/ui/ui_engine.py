"""The four engine rows, built and read the same way on two pages.

Settings and Debug both say what the app can actually reach: the simulator,
the capture backend, the detector and the device. Asking for that is a
subprocess (the MuMu manager), so the card paints first and fills from the
page's one worker lane. The card owns the rows, the read, the re-cut, the
five-second guard and the state it is in; a page owns where it sits, when
it is shown again and the sentence it says about that state, so a change
to the probe lands in one place and a change to its words in another.
"""
from __future__ import annotations

import time
import tkinter as tk

from ..core.resources import engine_status
from . import theme as T
from .ui_section import card_title
from .ui_widgets import ReadingRow

# Reopening the page must not start another manager query while the rows
# it already painted are fresh.
REFRESH = 5.0
KEYS = ("simulator", "capture", "detector", "device")


class EngineCard:
    """The engine panel: four rows, one probe and the state it is in."""

    def __init__(self, parent, app, title, pad=T.PAD_TIGHT,
                 pady=(T.GAP_TIGHT, 0), on_state=None, columns=1):
        self.app = app
        self.state = "idle"
        self.at = 0.0
        self.on_state = on_state
        self._jobs = None
        self._retry_after = None
        self._checking_text = ""
        self.panel = T.Panel(parent, pad=pad)
        self.panel.pack(fill="x", pady=pady)
        card_title(self.panel.body, title)
        self.cards = {}
        if columns == 1:
            parents = [self.panel.body] * len(KEYS)
        else:
            grid = tk.Frame(self.panel.body, bg=T.SURFACE)
            grid.pack(fill="x")
            parents = []
            for column in range(columns):
                grid.columnconfigure(column, weight=1, uniform="engine")
                cell = tk.Frame(grid, bg=T.SURFACE)
                cell.grid(row=0, column=column, sticky="nsew",
                          padx=(0, 12) if column < columns - 1 else 0)
                parents.append(cell)
        for index, key in enumerate(KEYS):
            self.cards[key] = ReadingRow(parents[index % columns],
                                         app.t("settings." + key),
                                          cut=True, floor=48,
                                          size=(T.SMALL if columns > 1
                                                else T.BODY))
        # The resolution guide lives inside the app, under the four rows:
        # written from the size the device really reported when there is one.
        self.guide = tk.Label(self.panel.body, text=app.t("resolution.guide"),
                              bg=T.SURFACE, fg=T.DIM, anchor="w",
                              justify="left", wraplength=520,
                              font=T.font(T.SMALL))
        self.guide.pack(fill="x", pady=(6, 0))

    def paint(self, states):
        for key, (ok, state_key, args) in states.items():
            if key not in self.cards:
                if key == "resolution":
                    text = self.app.t(state_key)
                    if args:
                        text = text % tuple(args[:-1]) \
                            if state_key == "resolution.read" else text
                    if self.guide is not None:
                        self.guide.configure(
                            text=text, fg=T.OK if ok else T.DIM)
                continue
            text = self.app.t(state_key)
            if args:
                text = text % args
            if state_key == "device.checking":
                self._checking_text = text
            self._paint_row(self.cards[key], text, ok)

    def _paint_row(self, row, text, ok):
        """One place turns a reading and its health into pixels."""
        row.reading.configure(fg=T.OK if ok else T.DIM)
        # The row's Configure cuts it to the real room once the card is
        # laid out; this is the cut for a state painted before that.
        row.set(text)

    def refresh(self, jobs):
        """Ask the page lane for the rows; the page keeps painting."""
        if jobs.busy:
            return
        # A page that hides cancels its lane: the card is still "asking",
        # but no answer is coming. Shown again, it asks at once instead of
        # trusting a freshness guard that belongs to an answer it never got.
        if self.state != "asking" and time.monotonic() - self.at < REFRESH:
            return
        self.at = time.monotonic()
        # The last answer is not an answer about now: asking again clears
        # the rows, so a failed probe cannot leave four green "Active"
        # readings under a sentence that says the manager did not answer.
        self._clear()
        self._set_state("asking")
        self._jobs = jobs
        jobs.submit(engine_status, apply=self._ready)

    def _clear(self):
        for row in self.cards.values():
            self._paint_row(row, "\u2014", False)

    def _set_state(self, state):
        self.state = state
        if self.on_state is not None:
            self.on_state(state)

    def _ready(self, states, error):
        if error is not None or not states:
            # A probe that failed must not read as four empty engines: the
            # card is failed, and the page that promised to explain says so.
            # The reason goes to Logs, which is where a failure is read.
            if error is not None:
                self.app._log("log.ui_error", "err", error=repr(error))
            self._set_state("failed")
            return
        self.at = time.monotonic()
        self._set_state("ready")
        self.paint(states)
        # The device probe runs in its own thread and can still be in flight
        # when the other rows are ready; ask again shortly instead of leaving
        # "checking device..." on screen until the page is reopened.
        if any(state_key == "device.checking"
               for _ok, state_key, _args in states.values()):
            self._schedule_recheck()

    def _schedule_recheck(self):
        if self._retry_after is not None:
            return
        try:
            self._retry_after = self.panel.after(1500, self._recheck)
        except tk.TclError:
            self._retry_after = None

    def _recheck(self):
        self._retry_after = None
        if self.state != "ready" or self._jobs is None:
            return
        row = self.cards.get("device")
        # Only a row still reading the checking sentence triggers a re-ask.
        checking = self._checking_text
        text = str(row.cget("text")) if row is not None else ""
        if checking and text == checking:
            self.at = 0.0
            self.refresh(self._jobs)
