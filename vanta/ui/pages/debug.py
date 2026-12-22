"""What the sandbox is doing right now, with the files it would need.

This is the sandbox's own Debug view: the runtime the window was built with,
the engine it can reach, the folders its data lands in and the last frame the
brain decided on. It reads nothing from the game: no memory, no game
process, no network. Copy puts the same lines on the clipboard, so a report
carries the state instead of a screenshot.
"""
from __future__ import annotations

import json
import os
import platform
import time
import tkinter as tk
import zipfile

from ... import APP_NAME, __version__
from ...core.format import banner
from ...core.modes import get
from ...core.pyla import describe_file
from ...core.resources import app_data_dir, logs_dir, playstyles_dirs
from .. import theme as T
from ..i18n import LANGUAGES
from ..i18n import normalise as normalise_language
from ..ui_engine import EngineCard
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    fmt_ammo,
    fmt_count,
    fmt_pct,
    fmt_time,
)
from ..ui_widgets import ReadingRow

# The page's one sentence about the engine, by the state the card reports.
_SENTENCES = {"asking": "engine.asking", "failed": "engine.failed"}
# The console tail the bundle carries: enough for the last session, never the
# whole history an overnight run can leave in the widget.
CONSOLE_CHARS = 12000


class DebugPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        # The engine probe asks the MuMu manager, a subprocess: the page
        # paints with the rows it has and fills them from the worker.
        self.jobs = PageJobs(self)
        self._filled = False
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
        # The action owns the header's edge; its receipt sits beside it on
        # the left. Packing the receipt first put the button one word away
        # from the edge, so pressing Copy shoved it 40 px left for the
        # second and a half the word was up.
        self.copy_button = T.Button(
            self.header.right, app.t("debug.copy"), self.copy_report,
            variant="ghost", width=104, height=T.BUTTON_H,
            font_size=T.SMALL, icon_name="copy")
        self.copy_button.pack(side="right")
        # The report is also a file: a reader who is pasting into a chat can
        # copy, and a bug report carries the diagnostics text beside the log.
        self.save_button = T.Button(
            self.header.right, app.t("debug.save"), self.save_report,
            variant="ghost", width=104, height=T.BUTTON_H,
            font_size=T.SMALL, icon_name="disk")
        self.save_button.pack(side="right", padx=(0, T.GAP_CONTROL))
        # One archive a bug report can carry: the report, the console tail
        # and the settings together, beside the plain report file.
        self.bundle_button = T.Button(
            self.header.right, app.t("debug.bundle"), self.bundle_report,
            variant="ghost", width=104, height=T.BUTTON_H,
            font_size=T.SMALL, icon_name="folder")
        self.bundle_button.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.copy_note = T.label(self.header.right, "", T.EYEBROW, fg=T.DIM)
        self.copy_note.pack(side="right", padx=(0, T.GAP_CONTROL))

        left = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(left, column=0, padx=(gx, T.GAP_CARD // 2))
        right = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(right, column=1, padx=(T.GAP_CARD // 2, gx))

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
            # The platform query reads the system and the folders touch the
            # disk: they wait for the page to be shown instead of making
            # every app start pay for a page the user did not open.
            ("platform", app.t("debug.platform"), "\u2014"),
            ("language", app.t("debug.language"),
             LANGUAGES.get(normalise_language(app.language), app.language)),
        ), cut=True)

        files = T.Panel(left, pad=T.PAD_TIGHT)
        files.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(files.body, app.t("debug.files"))
        # A path has no spaces: wrapping does nothing, so each line is cut to
        # the row it sits in, like the Settings page's data folder.
        self.files_panel = files
        self.files_rows = self._rows(files.body, (
            ("data", app.t("debug.data"), "\u2014"),
            ("logs", app.t("debug.logs"), "\u2014"),
            ("playstyles", app.t("debug.playstyles"), "\u2014"),
        ), cut=True, columns=2)
        # Only a failed read shows this line: the normal page pays no height
        # for a sentence it does not need, and the reason is not a dash.
        self.files_note = T.label(files.body, "", T.EYEBROW, fg=T.DIM,
                                   wraplength=300, justify="left")

        # The active playstyle's declared thresholds: the brain's own settings
        # are read from the header (no body is executed) so a value the user
        # set can be compared with what the debug rows and the combat report
        # say the brain actually did. A file that does not validate shows its
        # own error line under the card instead of a blank field.
        brain = self.brain_panel = T.Panel(left, pad=T.PAD_TIGHT)
        brain.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(brain.body, app.t("debug.brain"))
        self.brain_rows = self._rows(brain.body, (
            ("file", app.t("debug.file"), "—"),
            ("aggression", app.t("debug.aggression"), "—"),
            ("withdraw_hp", app.t("debug.withdraw_hp"), "—"),
            ("gadget_hp", app.t("debug.gadget_hp"), "—"),
            ("super_hp", app.t("debug.super_hp"), "—"),
            ("strafe", app.t("debug.strafe"), "—"),
            ("engage", app.t("debug.engage"), "—"),
            ("dodge", app.t("debug.dodge"), "—"),
        ), cut=True, columns=2)
        self.brain_note = T.label(brain.body, "", T.EYEBROW, fg=T.DIM,
                                   wraplength=300, justify="left")

        # The four engine rows are the ones Settings shows: one card owns
        # the probe, the cut and the guard; the page that promised to
        # explain owns the sentence about it.
        self.engine = EngineCard(right, app, app.t("debug.engine"), pady=0,
                                 on_state=self._engine_state, columns=2)
        self.engine_rows = self.engine.cards
        self.engine_note = T.label(self.engine.panel.body, "", T.EYEBROW,
                                    fg=T.DIM, wraplength=380, justify="left")
        self.engine_note.pack(anchor="w", pady=(T.GAP_ROW, 0))

        field = self.field_panel = T.Panel(right, pad=10)
        field.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(field.body, app.t("debug.field"))
        field_grid = tk.Frame(field.body, bg=T.SURFACE)
        field_grid.pack(fill="x")
        field_cols = []
        for column in range(2):
            field_grid.columnconfigure(column, weight=1, uniform="field")
            cell = tk.Frame(field_grid, bg=T.SURFACE)
            cell.grid(row=0, column=column, sticky="nsew",
                      padx=(0, 12) if column == 0 else 0)
            field_cols.append(cell)
        self.field_rows = {}
        for index, (key, label_text, cut) in enumerate((
                ("stage", app.t("debug.stage"), False),
                ("mode", app.t("debug.mode"), False),
                ("clock", app.t("debug.clock"), False),
                ("health", app.t("debug.health"), False),
                ("ammo", app.t("debug.ammo"), False),
                ("ball", app.t("debug.ball"), False),
                ("enemies", app.t("debug.enemies"), False),
                # The engine's combat answer: the chosen target, the super
                # gate with its reason and the shells in the air. A reason
                # can be a sentence, so these rows cut to their room and the
                # report keeps the whole line.
                ("target", app.t("debug.target"), True),
                ("super", app.t("debug.super"), True),
                ("shells", app.t("debug.shells"), True))):
            self.field_rows[key] = ReadingRow(
                field_cols[index % 2], label_text, pady=1, cut=cut,
                # The decision rows are read at a glance in a half-width
                # cell: 160 px keeps the whole short value before a window is
                # laid out, and a real row still cuts to its own room.
                floor=160 if cut else 60)
        # The page says what it is waiting for: a dash alone reads as a
        # field that was read and came back empty.
        self.field_note = T.label(field.body, app.t("debug.no_frame"),
                                  T.EYEBROW, fg=T.DIM, wraplength=380,
                                  justify="left")
        self.field_note.pack(anchor="w", pady=(T.GAP_ROW, 0))
        self._field_note_shown = True
        self.bind("<Configure>", self._fit_field_note, add="+")

        for panel in (runtime, files, brain, self.engine.panel, field):
            panel.fit()

    def _rows(self, parent, spec, cut=False, columns=1):
        """One name and its reading per row; a long value is cut to it."""
        if columns > 1:
            grid = tk.Frame(parent, bg=T.SURFACE)
            grid.pack(fill="x")
            cells = []
            for column in range(columns):
                grid.columnconfigure(column, weight=1, uniform="rows")
                cell = tk.Frame(grid, bg=T.SURFACE)
                cell.grid(row=0, column=column, sticky="nsew",
                          padx=(0, 12) if column < columns - 1 else 0)
                cells.append(cell)
            rows = {}
            for index, (key, label_text, value) in enumerate(spec):
                rows[key] = ReadingRow(cells[index % columns], label_text,
                                       value, cut=cut)
            return rows
        rows = {}
        for key, label_text, value in spec:
            rows[key] = ReadingRow(parent, label_text, value, cut=cut)
        return rows

    def _fit_field_note(self, event=None):
        """The waiting sentence is the field card's quietest line."""
        if event is not None and event.widget is not self:
            return
        if not self.winfo_exists():
            return
        want = not (T.is_scaled(self) and self.winfo_height() < 660)
        if want == self._field_note_shown:
            return
        self._field_note_shown = want
        if want:
            self.field_note.pack(anchor="w", pady=(T.GAP_ROW, 0))
        else:
            self.field_note.pack_forget()
        self.field_panel.fit()

    def _set(self, key, text):
        self.field_rows[key].set(text)

    def _set_decision(self, decision):
        """Paint the engine's combat answer, or the dashes of no answer.

        A frame that carried no decision (an older snapshot, a session that
        has not stepped yet) is a dash, not a zero: the page never invents a
        target the engine did not choose.
        """
        if not isinstance(decision, dict):
            for key in ("target", "super", "shells"):
                self._set(key, "—")
            return
        target = decision.get("target")
        if isinstance(target, dict):
            parts = []
            tiles = target.get("tiles")
            if isinstance(tiles, (int, float)) and not isinstance(tiles, bool):
                parts.append(self.app.t("debug.tiles", tiles="%.1f" % tiles))
            hp = target.get("hp")
            if isinstance(hp, (int, float)) and not isinstance(hp, bool):
                parts.append(self.app.t("debug.hp_value", hp=fmt_pct(hp)))
            self._set("target", " · ".join(parts)
                      or self.app.t("debug.none"))
        elif "target" in decision:
            self._set("target", self.app.t("debug.none"))
        else:
            self._set("target", "—")
        sup = decision.get("super")
        row = self.field_rows["super"]
        if isinstance(sup, dict):
            chance = sup.get("chance")
            chance = (chance if isinstance(chance, (int, float))
                      and not isinstance(chance, bool) else None)
            word = (self.app.t("debug.fire") if sup.get("fire")
                    else self.app.t("debug.hold"))
            short = word if chance is None else "%s · %s" % (
                word, fmt_pct(chance))
            # The row paints the answer in three words; the report keeps the
            # engine's own reason whole, because that is the line that says
            # why the super was held.
            reason = str(sup.get("reason") or "").strip()
            row.set(short)
            row.full = short if not reason else "%s · %s" % (short, reason)
        elif "super" in decision:
            self._set("super", self.app.t("debug.none"))
        else:
            self._set("super", "—")
        if "shots" in decision or "reloading" in decision:
            self._set("shells", self.app.t(
                "debug.shells_value", n=fmt_count(decision.get("shots")),
                r=fmt_count(decision.get("reloading"))))
        else:
            self._set("shells", "—")

    def _say(self, panel, note, text):
        """One sentence under a card, and the height the sentence needs.

        The sentence is the panel's last line: a translation that wraps
        one line more than the last one was cut at the panel's fixed
        height, so the card takes its own height again.
        """
        if str(note.cget("text")) == text:
            return
        T.set_if_changed(note, text=text)
        panel.fit()

    def _engine_state(self, state):
        """The page's one sentence about the card: asking, or a failure."""
        key = _SENTENCES.get(state)
        self._say(self.engine.panel, self.engine_note,
                  self.app.t(key) if key else "")

    def _fill(self):
        """The measured rows, once: a page nobody opened costs the start.

        A folder can be missing or unwritable. Its row says it could not be
        read instead of showing a dash a reader would take for empty, and the
        files card names the failure class under its rows.
        """
        try:
            self.runtime_rows["platform"].set(platform.platform())
        except Exception:
            self.runtime_rows["platform"].set(self.app.t("debug.unreadable"))
        failures = []
        for key, read in (("data", app_data_dir), ("logs", logs_dir),
                          ("playstyles", lambda: playstyles_dirs()[1])):
            try:
                self.files_rows[key].set(read())
            except OSError as exc:
                self.files_rows[key].set(self.app.t("debug.unreadable"))
                failures.append(type(exc).__name__)
        if failures:
            self.files_note.pack(anchor="w", pady=(T.GAP_ROW, 0))
            self._say(self.files_panel, self.files_note,
                      self.app.t("debug.files_unreadable",
                                 error=", ".join(sorted(set(failures)))))

    def _fill_brain(self):
        """The active playstyle's declared thresholds, or why it cannot load.

        One row per parameter the header may carry; a dash-word means the
        engine default applies (the brain computes its own threshold for the
        health fractions), never a zero the reader would take for a setting.
        """
        path = str(getattr(self.app, "playstyle_file", "") or "")
        info = describe_file(path)
        self.brain_rows["file"].set(os.path.basename(path) or "—")
        if not info["ok"]:
            for key in ("aggression", "withdraw_hp", "gadget_hp",
                        "super_hp", "strafe", "engage", "dodge"):
                self.brain_rows[key].set("—")
            if not self.brain_note.winfo_manager():
                self.brain_note.pack(anchor="w", pady=(T.GAP_ROW, 0))
            self._say(self.brain_panel, self.brain_note, info["error"])
            return
        if self.brain_note.winfo_manager():
            self.brain_note.pack_forget()
            self._say(self.brain_panel, self.brain_note, "")
        default = self.app.t("debug.default")
        parameters = info["parameters"]
        for key in ("aggression", "withdraw_hp", "gadget_hp", "super_hp",
                    "strafe", "engage"):
            value = parameters.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                self.brain_rows[key].set("%g" % float(value))
            else:
                self.brain_rows[key].set(default)
        dodge = parameters.get("dodge")
        keys = sorted(dodge) if isinstance(dodge, dict) else []
        self.brain_rows["dodge"].set(", ".join(keys) if keys else default)
        self.brain_panel.fit()

    def on_show(self):
        if not self._filled:
            self._filled = True
            self._fill()
        # The active playstyle can change between visits to the page, so its
        # declared thresholds are read again on every show, not once.
        self._fill_brain()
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
        """Start the follow once; a tick already in flight keeps it."""
        if self._follow_job is not None:
            return
        self._tick_follow()

    def _tick_follow(self):
        """The last frame, twice a second: the page never decodes one.

        The tick owns the handle it was scheduled under: clearing it first
        is what lets the next tick see an idle page instead of its own
        call, which left the first frame on screen forever.
        """
        self._follow_job = None
        if not self.winfo_exists():
            return
        self._follow_now()
        try:
            self._follow_job = self.after(200, self._tick_follow)
        except tk.TclError:
            self._follow_job = None

    def _follow_now(self):
        app = self.app
        snap = app.snaps[-1] if app.snaps else None
        if snap is None:
            self._no_frame()
            return
        stage = snap.get("stage")
        if stage not in ("match", "result", "lobby"):
            stage = "idle"
        self._set("stage", app.t("stage." + stage))
        # The frame carries the mode the brain played. The app's own pick
        # can move after a session ends, and then this card would show the
        # new mode against the old frame.
        self._set("mode", get(snap.get("mode") or app.mode_id).name)
        self._set("clock", fmt_time(snap.get("clock")))
        self._set("health", fmt_pct(snap.get("hp")))
        self._set("ammo", fmt_ammo(snap.get("ammo")))
        self._set("ball", app.t("debug.yes") if snap.get("ball")
                  else app.t("debug.no"))
        self._set("enemies", fmt_count(len(snap.get("enemies") or ())))
        self._set_decision(snap.get("decision"))
        self._say(self.field_panel, self.field_note,
                  app.t("debug.field_note"))

    def _no_frame(self):
        """No frame in the card: the dashes, and the sentence that says why.

        Starting a session empties the buffer before the first frame, so
        the old session's numbers must not stay beside a sentence about
        the new one: "start a session" would be false while it starts.
        """
        for key in self.field_rows:
            self._set(key, "\u2014")
        key = "debug.waiting" if self.app.runner else "debug.no_frame"
        self._say(self.field_panel, self.field_note, self.app.t(key))

    def report_lines(self) -> list:
        """The report as plain lines: the page grouped by its own cards.

        It is grouped the way the page is, a heading per card and a blank
        line between cards. Eighteen loose lines left a reader guessing
        which row belonged to which card; the headings are the ones on
        screen, not a second set of words to keep in step.
        """
        app = self.app
        # The banner already says which build this is: the version row
        # would print the same identity twice in one report.
        runtime = {key: row for key, row in self.runtime_rows.items()
                   if key != "version"}
        # Each card's note says what its rows mean right now, so the report
        # carries it beside them: the engine is asking or failed, or the
        # field has no frame yet.
        groups = (
            (app.t("debug.runtime"), runtime, None),
            (app.t("debug.files"), self.files_rows, self.files_note),
            (app.t("debug.brain"), self.brain_rows, self.brain_note),
            (app.t("debug.engine"), self.engine_rows, self.engine_note),
            (app.t("debug.field"), self.field_rows, self.field_note),
        )
        lines = [banner()]
        for title, rows, note in groups:
            lines.append("")
            lines.append(title)
            for row in rows.values():
                lines.append("%s: %s" % (row.name.cget("text"), row.full))
            words = note.cget("text") if note is not None else ""
            if words:
                lines.append(words)
        return lines

    def copy_report(self):
        """The same lines, on the clipboard: a report is not a screenshot."""
        app = self.app
        app.clipboard_clear()
        app.clipboard_append("\n".join(self.report_lines()))
        self._receipt(app.t("debug.copied"))

    def save_report(self):
        """Write the same lines under logs/, so a report travels as a file.

        A failed write is a sentence in the header's receipt, never an
        exception the click handler leaves uncaught; the page keeps the
        rows it was already showing.
        """
        app = self.app
        name = "diagnostics-%s.txt" % time.strftime("%Y%m%d-%H%M%S")
        try:
            folder = logs_dir()
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(self.report_lines()) + "\n")
        except OSError as exc:
            self._receipt(app.t("debug.save_failed",
                                error=type(exc).__name__))
            return
        self._receipt(app.t("debug.saved", name=name))

    def bundle_report(self):
        """One zip under logs/: the report, the console tail and the settings.

        A reader pasting into a chat copies the report; a bug report that
        needs the lines the window showed and the options that produced them
        gets one archive instead of three attachments. A failed write is a
        sentence in the header's receipt, never an uncaught exception.
        """
        app = self.app
        name = "bundle-%s.zip" % time.strftime("%Y%m%d-%H%M%S")
        try:
            folder = logs_dir()
            path = os.path.join(folder, name)
            console = app.pages["logs"].text.get("1.0", "end-1c")
            payload = {
                "version": __version__,
                "playstyle": os.path.basename(
                    str(getattr(app, "playstyle_file", "") or "")),
                "settings": dict(getattr(app, "settings", None) or {}),
            }
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("diagnostics.txt",
                                 "\n".join(self.report_lines()) + "\n")
                archive.writestr("console.txt", console[-CONSOLE_CHARS:])
                archive.writestr("settings.json",
                                 json.dumps(payload, indent=2, default=str))
        except (OSError, zipfile.BadZipFile) as exc:
            self._receipt(app.t("debug.bundle_failed",
                                error=type(exc).__name__))
            return
        self._receipt(app.t("debug.bundled", name=name))

    def _receipt(self, text):
        """One short word in the header that fades without moving a pixel."""
        T.set_if_changed(self.copy_note, text=text)
        # A second action replaces the first one's timer: leaving it to fire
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
