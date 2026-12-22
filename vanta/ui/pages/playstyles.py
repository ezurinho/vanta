"""The play files: every bundled and user .pyla."""
from __future__ import annotations

import os
import tkinter as tk

from ...core.resources import (
    list_playstyles,
    playstyles_dirs,
)
from .. import theme as T
from ..ui_coach import PlaystyleCoachPanel
from ..ui_jobs import PageJobs
from ..ui_playstyle_options import PlaystyleOptionsPanel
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
        self.grid_rowconfigure(3, weight=1)

        self.header = PageHeader(self, app.t("page.playstyles.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("playstyles.import"),
                 app.import_playstyle,
                 variant="ghost", width=96, height=T.BUTTON_H,
                 icon_name="plus",
                 font_size=T.SMALL).pack(side="right")
        T.Button(self.header.right, app.t("playstyles.reload"), app.reload_playstyles,
                 variant="ghost", width=96, height=T.BUTTON_H,
                 icon_name="refresh",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))
        T.Button(self.header.right, app.t("playstyles.open_folder"),
                 app.open_playstyles,
                 variant="quiet", width=102, height=T.BUTTON_H,
                 icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))
        # How many files the folder holds, beside the actions that change
        # them: the list alone does not say whether it found one or twenty.
        self.count = T.Pill(self.header.right, app.t("page.playstyles.count", count=0),
                            tone=T.MUTED)
        self.count.pack(side="right", padx=(0, T.GAP_CONTROL))

        self.coach = PlaystyleCoachPanel(self, app)
        self.header.body_grid(self.coach, row=1, padx=gx, bottom=0)
        self.options_panel = PlaystyleOptionsPanel(self, app)
        self.header.body_grid(self.options_panel, row=2, padx=gx, bottom=0)
        self.list = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(self.list, row=3, padx=gx, bottom=0)
        self.empty = EmptyState(
            self.list, "playstyle", app.t("empty.playstyles.title"),
            app.t("empty.playstyles.hint"), action=app.t("empty.folder"),
            command=app.open_playstyles)
        self.note = tk.Label(self, text="", bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW),
                             anchor="w", justify="left", wraplength=400)
        self.note.grid(row=4, column=0, sticky="ew", padx=gx, pady=(T.GAP_CONTROL, pad))
        self.bind("<Configure>", self._fit_note, add="+")
        self.rows = []
        self.jobs = PageJobs(self)

    def _wrap_note(self, event):
        T.rewrap(self.note, max(120, event.width - 4))

    def _fit_note(self, event):
        """Wrap the footer to the page, not to the label's own long line."""
        if event.widget is not self:
            return
        T.rewrap(self.note, max(120, event.width - 2 * GUTTER_X))

    def on_show(self):
        self.reload_async()

    def on_hide(self):
        self.jobs.stop()

    def reload_async(self):
        """Read the play files in a worker; the page paints before it."""
        self.jobs.submit(list_playstyles, apply=self._loaded)

    def _loaded(self, result, error):
        if error is not None:
            # The worker failed; the rows on screen are the last good read.
            # Dropping the error left the click with no answer at all.
            self.note.configure(
                text=self.app.t("playstyles.read_failed", error=error),
                fg=T.BAD)
            return
        if result is None:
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
        self.count.set(self.app.t("page.playstyles.count", count=len(entries)))
        if hasattr(self, "coach"):
            self.coach.refresh(entries)
        if hasattr(self, "options_panel"):
            self.options_panel.refresh(active)
            if self.options_panel.visible:
                self.options_panel.grid()
                self.options_panel.fit()
            else:
                self.options_panel.grid_remove()
        if self.rows:
            self.empty.pack_forget()
        else:
            self.empty.pack(fill="x", pady=(T.GAP_CARD // 2, 0))
        bundled = playstyles_dirs()[0]
        selected = self.app.playstyle_file
        if selected and not os.path.isfile(selected):
            # The engine still points at a file the folder no longer has:
            # say which one, so the empty badge on every row has a reason.
            self.note.configure(
                text=self.app.t("playstyles.active_missing",
                                name=os.path.basename(selected)),
                fg=T.BAD)
        else:
            self.note.configure(
                text=self.app.t("playstyles.note") % (playstyles_dirs()[1], bundled),
                fg=T.DIM)
