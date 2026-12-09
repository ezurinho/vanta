"""The mode picker: every mode as one row."""
from __future__ import annotations

import tkinter as tk

from ...core.modes import MODES
from .. import theme as T
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
)
from ..ui_widgets import (
    ModeRow,
)


class QueuePage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.queue.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.count = T.Pill(self.header.right,
                             app.t("page.queue.count") % len(MODES),
                             tone=T.MUTED)
        self.count.pack(side="right")

        grid = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(grid, columnspan=2, padx=gx)
        for i in range(2):
            grid.grid_columnconfigure(i, weight=1, uniform="modes")
        for i in range(10):
            grid.grid_rowconfigure(i, weight=1, uniform="modes")
        self.rows = []
        items = list(MODES.values())
        # The two mode columns use the same card gap as every other
        # two-column block, split evenly on either side of the seam.
        half = T.GAP_CARD // 2
        for index, _mode in enumerate(items):
            row = ModeRow(grid, app)
            row.grid(row=index % 10, column=index // 10, sticky="nsew",
                     padx=(0, half) if index // 10 == 0 else (half, 0), pady=1)
            self.rows.append(row)
        # The rows take their mode and their map render on the first show,
        # not in this constructor: the page starts hidden, and 20 renders
        # decoded inside the app's startup were paid on the Home screen.
        self._dirty = True

    def refresh(self):
        self._dirty = False
        modes = list(MODES.values())
        for row, mode in zip(self.rows, modes, strict=False):
            row.set_mode(mode, mode.id == self.app.mode_id)

    def invalidate(self):
        """A hidden queue repaints on show, not inside another click."""
        self._dirty = True

    def on_show(self):
        if self._dirty:
            self.refresh()
