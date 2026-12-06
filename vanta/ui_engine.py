"""The four engine rows, built and read the same way on two pages.

Settings and Debug both say what the app can actually reach: the simulator,
the capture backend, the detector and the device. Asking for that is a
subprocess (the MuMu manager), so the card paints first and fills from the
page's one worker lane. The card owns the rows, the read, the re-fit and
the five-second guard; a page owns only where the card sits and when it is
shown again, so a change to the probe lands in one place.
"""
from __future__ import annotations

import time

from . import theme as T
from .resources import engine_status
from .ui_section import card_title
from .ui_widgets import ReadingRow

# Reopening the page must not start another manager query while the rows
# it already painted are fresh.
REFRESH = 5.0
KEYS = ("simulator", "capture", "detector", "device")


class EngineCard:
    """The engine panel: four rows, one probe and its own sentence."""

    def __init__(self, parent, app, title, pad=T.PAD_TIGHT,
                 pady=(T.GAP_TIGHT, 0), explain=False):
        self.app = app
        self.last = None
        self.at = 0.0
        self.panel = T.Panel(parent, pad=pad)
        self.panel.pack(fill="x", pady=pady)
        card_title(self.panel.body, title)
        self.cards = {}
        for key in KEYS:
            self.cards[key] = ReadingRow(self.panel.body,
                                         app.t("settings." + key),
                                         cut=True, floor=48)
        # Settings reads both halves of a row the way it always has, the
        # name and the state: one dictionary, two keys per engine.
        self.rows = {key: row.name for key, row in self.cards.items()}
        self.state_labels = {key: row.reading
                             for key, row in self.cards.items()}
        self.note = None
        if explain:
            # A dash before the probe lands reads as "measured empty": the
            # card says it is asking, and that it could not ask.
            self.note = T.label(self.panel.body, "", T.EYEBROW, fg=T.DIM,
                                wraplength=380, justify="left")
            self.note.pack(anchor="w", pady=(4, 0))

    def paint(self, states):
        for key, (ok, state_key, args) in states.items():
            text = self.app.t(state_key)
            if args:
                text = text % args
            row = self.cards[key]
            row.reading.configure(fg=T.OK if ok else T.DIM)
            # The row's Configure cuts it to the real room once the card is
            # laid out; this is the cut for a state painted before that.
            row.set(text)

    def repaint(self):
        """The last probe, painted again for a page shown again."""
        if self.last is not None:
            self.paint(self.last)

    def refresh(self, jobs):
        """Ask the page lane for the rows; the page keeps painting."""
        if jobs.busy or time.monotonic() - self.at < REFRESH:
            return
        self.at = time.monotonic()
        self.say("engine.asking")
        jobs.submit(engine_status, apply=self._ready)

    def say(self, key):
        """The card's one sentence: what it is waiting for, or what failed."""
        if self.note is None:
            return
        T.set_if_changed(self.note, text=self.app.t(key) if key else "")

    def _ready(self, states, error):
        if error is not None or not states:
            # A probe that failed must not read as four empty engines: the
            # card says so, and the Logs carry the reason the app got.
            self.say("engine.failed")
            return
        self.last = states
        self.at = time.monotonic()
        self.say(None)
        self.paint(states)
