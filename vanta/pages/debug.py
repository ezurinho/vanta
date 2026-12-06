"""What the sandbox is doing right now, with the files it would need.

This is the sandbox's own Debug view: the runtime the window was built with,
the engine it can reach, the folders its data lands in and the last frame the
brain decided on. It reads nothing from the game: no memory, no process, no
network. Copy puts the same lines on the clipboard, so a report carries the
state instead of a screenshot.
"""
from __future__ import annotations

import os
import platform
import tkinter as tk

from .. import APP_NAME, __version__
from .. import theme as T
from ..i18n import LANGUAGES
from ..i18n import normalise as normalise_language
from ..modes import get
from ..resources import logs_dir, playstyles_dirs
from ..ui_engine import EngineCard
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    fit,
    fmt_ammo,
    fmt_count,
    fmt_pct,
    fmt_time,
)


class DebugPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        # The engine probe asks the MuMu manager, a subprocess: the page
        # paints with the rows it has and fills them from the worker.
        self.jobs = PageJobs(self)
        self._full = {}
        self._follow_job = None
        self._note_job = None
        # Tk deletes a widget's callback when the widget dies but keeps the
        # timer: cancelling it here is what keeps a closed window quiet.
        self.bind("<Destroy>", self._forget_timers, add="+")
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.debug.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.copy_note = T.label(self.header.right, "", T.EYEBROW, fg=T.DIM)
        self.copy_note.pack(side="right", padx=(T.GAP_CONTROL, 0))
        T.Button(self.header.right, app.t("debug.copy"), self.copy_report,
                 variant="ghost", width=104, height=T.BUTTON_H,
                 font_size=T.SMALL, icon_name="code").pack(side="right")

        left = self.left = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(left, column=0, padx=(gx, 6))
        right = self.right = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(right, column=1, padx=(6, gx))

        runtime = T.Panel(left, pad=T.PAD_TIGHT)
        runtime.pack(fill="x")
        card_title(runtime.body, app.t("debug.runtime"))
        # These readings are one short word or version each: the panel's
        # room is enough for them at the minimum, so they are never cut.
        self.runtime_rows = self._rows(runtime.body, (
            ("version", app.t("debug.version"),
             "%s v%s" % (APP_NAME, __version__)),
            ("python", app.t("debug.python"), platform.python_version()),
            ("tk", app.t("debug.tk"), "%s" % tk.TkVersion),
            ("platform", app.t("debug.platform"), platform.platform()),
            ("language", app.t("debug.language"),
             LANGUAGES.get(normalise_language(app.language), app.language)),
        ))

        files = T.Panel(left, pad=T.PAD_TIGHT)
        files.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(files.body, app.t("debug.files"))
        # A path has no spaces: wrapping does nothing, so each line is cut to
        # the row it sits in, like the Settings page's data folder.
        self.files_rows = self._rows(files.body, (
            ("data", app.t("debug.data"), os.path.dirname(logs_dir())),
            ("logs", app.t("debug.logs"), logs_dir()),
            ("playstyles", app.t("debug.playstyles"), playstyles_dirs()[1]),
        ), cut=True)

        # The engine rows are the ones Settings shows: one card owns the
        # probe, the cut and the five-second guard.
        self.engine = EngineCard(right, app, app.t("debug.engine"), pady=0)
        self.engine_rows = self.engine.readings

        field = T.Panel(right, pad=T.PAD_TIGHT)
        field.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(field.body, app.t("debug.field"))
        self.field_rows = {}
        for key, label_text in (("stage", app.t("debug.stage")),
                                ("mode", app.t("debug.mode")),
                                ("clock", app.t("debug.clock")),
                                ("health", app.t("debug.health")),
                                ("ammo", app.t("debug.ammo")),
                                ("ball", app.t("debug.ball")),
                                ("enemies", app.t("debug.enemies"))):
            self.field_rows[key] = self._row(field.body, label_text,
                                             "\u2014", cut=False)
        # The page says what it is waiting for: a dash alone reads as a
        # field that was read and came back empty.
        self.field_note = T.label(field.body, app.t("debug.no_frame"),
                                  T.EYEBROW, fg=T.DIM, wraplength=380,
                                  justify="left")
        self.field_note.pack(anchor="w", pady=(4, 0))

        for panel in (runtime, files, self.engine.panel, field):
            panel.fit()

    def _rows(self, parent, spec, cut=False):
        """One name and its reading per row; a long value is cut to the row."""
        rows = {}
        for key, label_text, value in spec:
            rows[key] = self._row(parent, label_text, value, cut)
        return rows

    def _row(self, parent, label_text, value, cut):
        row = tk.Frame(parent, bg=T.SURFACE)
        row.pack(fill="x", pady=3)
        name = T.label(row, label_text, T.BODY, fg=T.MUTED)
        name.pack(side="left")
        reading = T.label(row, value, T.SMALL, fg=T.DIM)
        reading.pack(side="right")
        self._full[reading] = value
        if cut:
            row.bind("<Configure>",
                     lambda event, reading=reading: self._cut(reading))
        return reading

    def _cut(self, reading):
        """The reading is one line: cut to the room its row leaves."""
        full = self._full.get(reading)
        if not full:
            return
        row = reading.master
        name = row.winfo_children()[0]
        room = row.winfo_width() - name.winfo_reqwidth() - 12
        T.set_if_changed(reading, text=fit(full, max(60, room), T.SMALL))

    def _set(self, key, text):
        reading = self.field_rows[key]
        T.set_if_changed(reading, text=text)
        # The report reads the full text, not the cut the row shows.
        self._full[reading] = text
        self._cut(reading)

    def on_show(self):
        self._follow()
        self.engine.refresh(self.jobs)

    def on_hide(self):
        self._forget_timers()
        T.set_if_changed(self.copy_note, text="")
        self.jobs.stop()

    def _forget_timers(self, event=None):
        self._cancel_timer("_follow_job")
        self._cancel_timer("_note_job")

    def _cancel_timer(self, name):
        job = getattr(self, name, None)
        setattr(self, name, None)
        if job is None:
            return
        try:
            self.after_cancel(job)
        except tk.TclError:
            pass

    def _follow(self):
        """The last frame, twice a second: the page never decodes one."""
        if not self.winfo_exists() or self._follow_job is not None:
            return
        self._follow_now()
        try:
            self._follow_job = self.after(200, self._follow)
        except tk.TclError:
            self._follow_job = None

    def _follow_now(self):
        app = self.app
        snap = app.snaps[-1] if app.snaps else None
        if snap is None:
            return
        stage = snap.get("stage")
        if stage not in ("match", "result", "lobby"):
            stage = "idle"
        self._set("stage", app.t("stage." + stage))
        self._set("mode", get(app.mode_id).name)
        self._set("clock", fmt_time(snap.get("clock")))
        self._set("health", fmt_pct(snap.get("hp")))
        self._set("ammo", fmt_ammo(snap.get("ammo")))
        self._set("ball", app.t("debug.yes") if snap.get("ball")
                  else app.t("debug.no"))
        self._set("enemies", fmt_count(len(snap.get("enemies") or ())))
        T.set_if_changed(self.field_note, text=app.t("debug.field_note"))

    def copy_report(self):
        """The same lines, on the clipboard: a report is not a screenshot."""
        app = self.app
        lines = ["%s v%s" % (APP_NAME, __version__)]
        # The report is the full text, not the cut a narrow row shows.
        for group in (self.runtime_rows, self.files_rows, self.engine_rows,
                      self.field_rows):
            for reading in group.values():
                name = reading.master.winfo_children()[0]
                value = self._full.get(reading, reading.cget("text"))
                lines.append("%s: %s" % (name.cget("text"), value))
        # The card's own sentence says what a dash means, so a pasted
        # report is not seven empty rows with no explanation.
        note = self.field_note.cget("text")
        if note:
            lines.append(note)
        app.clipboard_clear()
        app.clipboard_append("\n".join(lines))
        T.set_if_changed(self.copy_note, text=app.t("debug.copied"))
        # A second copy replaces the first one's timer: leaving it to fire
        # into a deleted widget is the "invalid command name" a closed
        # window must not print.
        self._cancel_timer("_note_job")
        try:
            self._note_job = self.after(1600, self._clear_note)
        except tk.TclError:
            self._note_job = None

    def _clear_note(self):
        if self.winfo_exists():
            T.set_if_changed(self.copy_note, text="")
