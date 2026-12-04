"""The mode picker: every mode as one row."""
from __future__ import annotations

import tkinter as tk

from .. import theme as T
from ..modes import MODES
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
        for index, mode in enumerate(items):
            row = ModeRow(grid, app)
            row.grid(row=index % 10, column=index // 10, sticky="nsew",
                     padx=(0, 8) if index // 10 == 0 else (8, 0), pady=2)
            row.set_mode(mode, mode.id == app.mode_id)
            self.rows.append(row)
        self._dirty = False

    def refresh(self):
        self._dirty = False
        for row in self.rows:
            if row.mode is not None:
                row.set_mode(row.mode, row.mode.id == self.app.mode_id)

    def invalidate(self):
        """A hidden queue repaints on show, not inside another click."""
        self._dirty = True

    def on_show(self):
        if self._dirty:
            self.refresh()
