"""The play files: every bundled and user .pyla."""
from __future__ import annotations

import os
import tkinter as tk

from .. import theme as T
from ..resources import (
    list_playstyles,
    playstyles_dirs,
)
from ..ui_jobs import PageJobs
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
)
from ..ui_widgets import (
    PlaystyleRow,
)


class PlaystylesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.playstyles.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("playstyles.reload"), app.reload_playstyles,
                 variant="ghost", width=96, height=30, icon_name="refresh",
                 font_size=T.SMALL).pack(side="right")
        T.Button(self.header.right, app.t("playstyles.open_folder"),
                 app.open_playstyles,
                 variant="quiet", width=102, height=30, icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))

        self.list = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(self.list, padx=gx, bottom=0)
        self.empty = EmptyState(
            self.list, "playstyle", app.t("empty.playstyles.title"),
            app.t("empty.playstyles.hint"), action=app.t("empty.folder"),
            command=app.open_playstyles)
        self.note = tk.Label(self, text="", bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW),
                             anchor="w", justify="left")
        self.note.grid(row=2, column=0, sticky="ew", padx=gx, pady=(8, pad))
        self.note.bind("<Configure>", self._wrap_note)
        self.rows = []
        self.jobs = PageJobs(self)

    def _wrap_note(self, event):
        width = max(200, event.width - 4)
        # Tk 8.6 hands back a Tcl_Obj here on some Python builds, which int()
        # rejects even though it prints like a number.
        try:
            current = int(str(self.note.cget("wraplength")))
        except (TypeError, ValueError):
            current = -1
        if current != width:
            self.note.configure(wraplength=width)

    def on_show(self):
        self.reload_async()

    def on_hide(self):
        self.jobs.stop()

    def reload_async(self):
        """Read the play files in a worker; the page paints before it."""
        self.jobs.submit(list_playstyles, apply=self._loaded)

    def _loaded(self, result, error):
        if error is not None or result is None:
            return
        self._show(result)

    def reload(self):
        """The synchronous read, for a caller that has no event loop."""
        self._show(list_playstyles())

    def _show(self, entries):
        for row in self.rows:
            row.destroy()
        self.rows = []
        active = os.path.abspath(self.app.playstyle_file)
        for entry in entries:
            row = PlaystyleRow(self.list, self.app)
            row.pack(fill="x", pady=2)
            row.set_entry(entry, os.path.abspath(entry["path"]) == active)
            self.rows.append(row)
        if self.rows:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x", pady=(6, 0))
        bundled = playstyles_dirs()[0]
        self.note.configure(
            text=self.app.t("playstyles.note") % (playstyles_dirs()[1], bundled))
