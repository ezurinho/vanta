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
import tkinter as tk

from . import theme as T
from .resources import engine_status
from .ui_section import card_title
from .ui_tokens import fit

# Reopening the page must not start another manager query while the rows
# it already painted are fresh.
REFRESH = 5.0
KEYS = ("simulator", "capture", "detector", "device")


class EngineCard:
    """The engine panel: four rows, one probe and one cut per row."""

    def __init__(self, parent, app, title, pad=T.PAD_TIGHT,
                 pady=(T.GAP_TIGHT, 0)):
        self.app = app
        self.states = None
        self.at = 0.0
        self._text = {}
        self.names = {}
        self.readings = {}
        self.panel = T.Panel(parent, pad=pad)
        self.panel.pack(fill="x", pady=pady)
        card_title(self.panel.body, title)
        for key in KEYS:
            row = tk.Frame(self.panel.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            name = T.label(row, app.t("settings." + key), T.BODY, fg=T.MUTED)
            name.pack(side="left")
            reading = T.label(row, "\u2014", T.SMALL, fg=T.DIM)
            reading.pack(side="right")
            self.names[key] = name
            self.readings[key] = reading
            # The device state carries the address and the game ("En vivo ·
            # 127.0.0.1:16384 · Brawl Stars en marcha"): at 150% it is
            # wider than its row, and a label that asks for more width than
            # it is given loses its last words. Cut it to the room the row
            # leaves once the row knows how wide it is.
            row.bind("<Configure>", lambda e, key=key: self.fit(key))
        # Settings reads both halves of a row the way it always has, the
        # name and the state: one dictionary, two keys per engine.
        self.rows = dict(self.names)
        self.rows.update({key + "_state": reading
                          for key, reading in self.readings.items()})

    def fit(self, key):
        """The state is one line: cut to the room its row leaves.

        The room is the row's width minus the key and its gap, never the
        state's own box, which is the text it would lose. A state fitted to
        the whole row still asks for the key's pixels and sticks out of it.
        """
        full = self._text.get(key)
        if not full:
            return
        row = self.readings[key].master
        room = row.winfo_width() - self.names[key].winfo_reqwidth() - 12
        reading = self.readings[key]
        T.set_if_changed(reading, text=fit(full, max(48, room), T.SMALL))

    def paint(self, states):
        for key, (ok, state_key, args) in states.items():
            text = self.app.t(state_key)
            if args:
                text = text % args
            self._text[key] = text
            self.readings[key].configure(fg=T.OK if ok else T.DIM)
            # The row's Configure cuts it to the real room once the card is
            # laid out; this is the cut for a state painted before that.
            self.fit(key)

    def repaint(self):
        """The last probe, painted again for a page shown again."""
        if self.states is not None:
            self.paint(self.states)

    def refresh(self, jobs):
        """Ask the page lane for the rows; the page keeps painting."""
        if jobs.busy or time.monotonic() - self.at < REFRESH:
            return
        self.at = time.monotonic()
        jobs.submit(engine_status, apply=self._ready)

    def _ready(self, states, error):
        if error is not None or not states:
            return
        self.states = states
        self.at = time.monotonic()
        self.paint(states)
