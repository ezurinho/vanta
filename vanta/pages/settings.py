"""The session, engine, data, language and about panels."""
from __future__ import annotations

import os
import time
import tkinter as tk

from .. import APP_NAME, __version__
from .. import theme as T
from ..i18n import LANGUAGES
from ..i18n import normalise as normalise_language
from ..modes import get
from ..resources import (
    engine_status,
    logs_dir,
    playstyles_dirs,
)
from ..sandbox import read_meta
from ..ui_jobs import PageJobs
from ..ui_section import card_title
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    fit,
    local_description,
)
from ..ui_widgets import (
    SettingRow,
)
from .errors import save_error_text


class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        # The engine rows ask the MuMu manager, which is a subprocess. The
        # page paints with the last answer it got and fills the rows when
        # the worker lands: the first click on Settings waits for neither.
        self._engine_states = None
        self._engine_at = 0.0
        self.jobs = PageJobs(self)
        self._buttons_language = None
        self._fit_play_key = None
        self._play_file_key = None
        self._fold_job = None
        self.bind("<Destroy>", self._stop_folds, add="+")
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.settings.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))

        left = self.left = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(left, column=0, padx=(gx, 6))
        right = self.right = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(right, column=1, padx=(6, gx))

        session = T.Panel(left, pad=T.PAD_TIGHT)
        session.pack(fill="x")
        card_title(session.body, app.t("settings.session"))
        self.record = SettingRow(session.body, app.t("settings.record"),
                                 app.t("settings.record_hint"))
        self.record.attach(T.Toggle(self.record, app.recording, app.set_recording))
        self.next_row = SettingRow(session.body, app.t("settings.auto_next"),
                                   app.t("settings.auto_next_hint"))
        self.next_row.attach(T.Toggle(self.next_row, app.auto_next, app.set_auto_next))
        self.brawler_row = SettingRow(session.body, app.t("settings.brawler"),
                                       app.t("settings.auto_pick"))
        self.brawler_row.attach(T.Button(self.brawler_row, app.t("settings.change"),
                                         lambda: app.show_page("brawlers"),
                                         variant="ghost", width=78,
                                         height=T.BUTTON_H_CARD,
                                         font_size=T.SMALL, bg=T.SURFACE))
        self.mode_row = SettingRow(session.body, app.t("settings.mode"), "")
        self.mode_row.attach(T.Button(self.mode_row, app.t("settings.change"),
                                      lambda: app.show_page("queue"),
                                      variant="ghost", width=78,
                                      height=T.BUTTON_H_CARD,
                                      font_size=T.SMALL, bg=T.SURFACE))
        self.playstyle_row = SettingRow(session.body, app.t("settings.playstyle"),
                                         "")
        self.playstyle_row.attach(T.Button(self.playstyle_row,
                                           app.t("settings.change"),
                                           lambda: app.show_page("playstyles"),
                                           variant="ghost", width=78,
                                           height=T.BUTTON_H_CARD,
                                           font_size=T.SMALL, bg=T.SURFACE))

        self.play_panel = playstyle = T.Panel(left, pad=T.PAD_TIGHT)
        playstyle.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(playstyle.body, app.t("settings.play_file"))
        self.play_name = tk.Label(playstyle.body, text="", bg=T.SURFACE, fg=T.TEXT,
                                  font=T.font(T.LABEL, "bold"), anchor="w")
        self.play_name.pack(anchor="w")
        self._play_name_text = ""
        self.play_desc = T.label(playstyle.body, "", T.SMALL, fg=T.MUTED,
                                 wraplength=410)
        self.play_desc.pack(anchor="w", pady=(2, 0))
        self._play_desc_text = ""
        playstyle.body.bind("<Configure>", lambda e: self._fit_play_desc(e.width))
        # A sentence, not a path: it wraps to the panel instead of running
        # past its edge, and the wrap follows the same width as the name.
        self.play_sandbox = T.label(
            playstyle.body, app.t("settings.sandbox"), T.EYEBROW, fg=T.DIM,
            wraplength=410,
            justify="left")
        self.play_sandbox.pack(anchor="w", pady=(6, 0))
        play_row = tk.Frame(playstyle.body, bg=T.SURFACE)
        play_row.pack(fill="x", pady=(10, 0))
        T.Button(play_row, app.t("settings.open_folder"), app.open_playstyles,
                 variant="ghost",
                 width=106, height=T.BUTTON_H_CARD,
                 font_size=T.SMALL, icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(play_row, app.t("settings.change"),
                 lambda: app.show_page("playstyles"),
                 variant="quiet", width=80, height=T.BUTTON_H_CARD,
                 font_size=T.SMALL,
                 bg=T.SURFACE).pack(side="left", padx=(T.GAP_CONTROL, 0))

        # A dense column on purpose: at 150% the last of the seven cards is
        # a few pixels short, so these cards use GAP_TIGHT between them. The
        # page's outer blocks still use the page margins and page foot.
        shortcuts = T.Panel(left, pad=T.PAD_TIGHT)
        shortcuts.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(shortcuts.body, app.t("settings.shortcuts"))
        for keys, action in (
                (app.t("settings.shortcut_start"),
                 app.t("settings.shortcut_start_action")),
                (app.t("settings.shortcut_palette"),
                 app.t("settings.shortcut_palette_action")),
                (app.t("settings.shortcut_pages"),
                 app.t("settings.shortcut_pages_action")),
                (app.t("settings.shortcut_close"),
                 app.t("settings.shortcut_close_action"))):
            row = tk.Frame(shortcuts.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            T.Keycap(row, keys, font_size=T.EYEBROW,
                     bg=T.SURFACE).pack(side="left", pady=2)
            T.label(row, action, T.SMALL, fg=T.MUTED).pack(side="left", padx=(10, 0))

        # Language is the page's first card like the rest: a label, the
        # segmented choice and the restart it needs. Inline, the strip left
        # the word floating on the page with no card around it.
        lang = T.Panel(right, pad=T.PAD_TIGHT)
        lang.pack(fill="x")
        lang_head = tk.Frame(lang.body, bg=T.SURFACE)
        lang_head.pack(fill="x")
        # The action goes in first: packing it after the title put it on a
        # new row, and the language card grew by a whole button.
        T.Button(lang_head, self.app.t("settings.restart"), app.restart_app,
                 variant="ghost", width=90, height=T.BUTTON_H_TINY,
                 font_size=T.EYEBROW,
                 bg=T.SURFACE).pack(side="right")
        card_title(lang_head, self.app.t("settings.language"))
        # The heading keeps the same top row as every other card; the
        # segmented choice and its note share the content row below it, so
        # the extra line does not cost the About card its place.
        self.lang_row = tk.Frame(lang.body, bg=T.SURFACE)
        self.lang_row.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        self.lang_buttons = tk.Frame(self.lang_row, bg=T.SURFACE)
        self.lang_buttons.pack(side="left")
        self.lang_note = T.label(self.lang_row, "", T.EYEBROW, fg=T.DIM)
        self.lang_note.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self._build_language_buttons()

        engine = T.Panel(right, pad=T.PAD_TIGHT)
        engine.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(engine.body, app.t("settings.engine"))
        self.engine_rows = {}
        self._engine_text = {}
        for key, label_text in (("simulator", app.t("settings.simulator")),
                                ("capture", app.t("settings.capture")),
                                ("detector", app.t("settings.detector")),
                                ("device", app.t("settings.device"))):
            row = tk.Frame(engine.body, bg=T.SURFACE)
            row.pack(fill="x", pady=3)
            self.engine_rows[key] = T.label(row, label_text, T.BODY, fg=T.MUTED)
            self.engine_rows[key].pack(side="left")
            self.engine_rows[key + "_state"] = T.label(row, "\u2014", T.SMALL,
                                                       fg=T.DIM)
            self.engine_rows[key + "_state"].pack(side="right")
            # The device state carries the address and the game ("En vivo ·
            # 127.0.0.1:16384 · Brawl Stars en marcha"): at 150% it is
            # wider than its row, and a label that asks for more width than
            # it is given loses its last words. Cut it to the room the row
            # leaves once the row knows how wide it is.
            row.bind("<Configure>",
                     lambda e, key=key: self._fit_engine_state(key))

        data = T.Panel(right, pad=T.PAD_TIGHT)
        data.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(data.body, app.t("settings.data"))
        # A path has no spaces: wrapping does nothing and its line sticks
        # out of the column, so the label is cut to the panel instead.
        self._logs_dir = logs_dir()
        self.logs_path = T.label(data.body, self._logs_dir, T.SMALL, fg=T.MUTED)
        # Fill the column: the label's box is the panel's width, so the cut
        # line always has room for itself even on the pass before the
        # panel's own Configure arrives with the real width.
        self.logs_path.pack(anchor="w", fill="x", pady=(1, 0))
        data.body.bind("<Configure>", lambda e: self._fit_logs(e.width))
        # The label fills the column, so its own width is the room it has:
        # a pass that arrives before the panel's Configure still cuts the
        # line to the box instead of leaving it wider than the panel.
        self.logs_path.bind("<Configure>", lambda e: self._fit_logs(e.width))
        self.persistence = T.label(data.body, app.t("settings.saved"),
                                   T.EYEBROW, fg=T.DIM, wraplength=380,
                                   justify="left")
        self.persistence.pack(anchor="w", pady=(4, 0))
        row = tk.Frame(data.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(8, 0))
        T.Button(row, app.t("settings.open_logs"), app.open_logs,
                 variant="ghost", width=96,
                 height=T.BUTTON_H_CARD, font_size=T.SMALL,
                 icon_name="folder",
                 bg=T.SURFACE).pack(side="left")
        T.Button(row, app.t("settings.open_data"), app.open_data,
                 variant="quiet", width=92,
                 height=T.BUTTON_H_CARD, font_size=T.SMALL,
                 bg=T.SURFACE).pack(
                     side="left", padx=(T.GAP_CONTROL, 0))

        about = T.Panel(right, pad=T.PAD_TIGHT)
        about.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(about.body, app.t("settings.about"))
        tk.Label(about.body, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=T.font(T.LABEL, "bold"), anchor="w").pack(anchor="w")
        T.label(about.body, app.t("settings.about_note"),
                T.SMALL, fg=T.MUTED).pack(anchor="w", pady=(2, 0))
        self.about_note = T.label(
            about.body, app.t("settings.safety"),
            T.EYEBROW, fg=T.DIM, wraplength=400)
        self.about_note.pack(anchor="w", pady=(4, 0))
        # Wrapped to the panel body, not to the label: the label's own width
        # is its text's width, so it would only ever narrow and never expand
        # again after the window grows back.
        self._about_panel = about
        self._about_fit_pending = False
        about.body.bind("<Configure>", lambda e: self._wrap_about(e))

        T.Button(about.body, "GitHub", app.open_repo, variant="quiet", width=84,
                 height=T.BUTTON_H_CARD, font_size=T.SMALL, icon_name="code",
                 bg=T.SURFACE).pack(anchor="w", pady=(6, 0))

        for panel in (session, playstyle, shortcuts, lang, engine, data, about):
            panel.fit()

        # The right column loses its About panel before that panel is cut:
        # the version and the licence do not need the last 25 pixels.
        self._right_panels = (lang, engine, data, about)
        self._about_shown = True
        right.bind("<Configure>", self._fit_right)

        # Shortcuts are the last panel in the column: on a scaled display
        # they are the part that no longer fits, and a clipped panel is
        # worse than a hidden one.
        self._left_panels = (session, playstyle, shortcuts)
        self._shortcuts_shown = True
        left.bind("<Configure>", self._fit_left)

    def _fit_logs(self, width):
        """The data folder is one line: cut to the column, never wrapped.

        The margin is the label's own border and padding: a cut measured to
        the box itself still asks for those pixels and pokes out of it.
        """
        text = fit(self._logs_dir, max(120, width - 16), T.SMALL)
        T.set_if_changed(self.logs_path, text=text)

    def _fit_play_desc(self, width):
        """One line, cut to the panel: the description never wraps."""
        if not self._play_desc_text:
            return
        # The wrap follows the room, so a long line uses the panel's full
        # width instead of stopping at a fixed ceiling.
        room = max(120, width - 4)
        # Both lines live in the same room: a description fitted to `room`
        # but wrapped at 410 stopped at half the panel at 150%, and the
        # sandbox note is a sentence that runs past the edge if it is not
        # given the same width.
        for line in (self.play_desc, self.play_sandbox):
            T.rewrap(line, width - 4, 120)
        text = fit(self._play_desc_text, room, T.SMALL)
        T.set_if_changed(self.play_desc, text=text)
        name = fit(self._play_name_text, room, T.LABEL, "bold")
        T.set_if_changed(self.play_name, text=name)

    def _wrap_about(self, event):
        if not T.rewrap(self.about_note, event.width - 2):
            return
        # A panel fit inside a Configure would re-enter the idle loop that is
        # already delivering this event; defer it to the next idle pass.
        if not self._about_fit_pending:
            self._about_fit_pending = True
            self.after_idle(self._fit_about_panel)

    def _fit_about_panel(self):
        self._about_fit_pending = False
        self._about_panel.fit()

    @staticmethod
    def _column_need(panels):
        """The room a stacked column needs, with the gaps it really has."""
        return (sum(panel.winfo_reqheight() for panel in panels)
                + T.GAP_TIGHT * max(0, len(panels) - 1))

    def _fit_right(self, event):
        self._apply_right(event.height)
        self._fold_soon()

    def _fit_left(self, event):
        self._apply_left(event.height)
        self._fold_soon()

    def _apply_right(self, height):
        if height <= 1:
            return
        want = height >= self._column_need(self._right_panels)
        if want == self._about_shown:
            return
        self._about_shown = want
        if want:
            self._right_panels[3].pack(fill="x", pady=(T.GAP_TIGHT, 0))
        else:
            self._right_panels[3].pack_forget()

    def _apply_left(self, height):
        if height <= 1:
            return
        want = height >= self._column_need(self._left_panels)
        if want == self._shortcuts_shown:
            return
        self._shortcuts_shown = want
        if want:
            self._left_panels[2].pack(fill="x", pady=(T.GAP_TIGHT, 0))
        else:
            self._left_panels[2].pack_forget()

    def _fold_soon(self):
        """Re-check the fold on the settled height, not the resize event."""
        if self._fold_job is None:
            self._fold_job = self.after_idle(self._settle_folds)

    def _settle_folds(self):
        self._fold_job = None
        if not self.winfo_exists():
            return
        self._apply_left(self.left.winfo_height())
        self._apply_right(self.right.winfo_height())

    def _stop_folds(self, event=None):
        if event is not None and event.widget is not self:
            return
        job, self._fold_job = self._fold_job, None
        T.cancel(self, job)

    def _build_language_buttons(self):
        """A segmented control with the saved language lit, not the live one.

        The window keeps its current words until it restarts; showing the
        saved choice is what tells the next launch which one it will speak.
        """
        for child in self.lang_buttons.winfo_children():
            child.destroy()
        # A window that never loaded a file (tests, an embedder) has no saved
        # choice to light: it speaks the live language.
        saved = normalise_language(
            (self.app.settings.get("language") if self.app._persist else None)
            or self.app.language)
        for code in LANGUAGES:
            T.Button(self.lang_buttons, code.upper(),
                     lambda c=code: self.app.set_language(c),
                     variant="primary" if code == saved else "quiet",
                     width=44, height=T.BUTTON_H_CARD,
                     font_size=T.EYEBROW, bg=T.SURFACE).pack(
                side="left", padx=(0, T.GAP_ROW))
        self._buttons_language = saved
        self.lang_note.configure(
            text="%s  \u00b7  %s" % (LANGUAGES[saved],
                                     self.app.t("settings.language_hint")))

    def refresh_language(self):
        self._build_language_buttons()

    def on_hide(self):
        self.jobs.stop()

    def on_show(self):
        mode = get(self.app.mode_id)
        self.mode_row.set("%s \u00b7 %s" % (mode.name, mode.team))
        self.playstyle_row.set(os.path.basename(self.app.playstyle_file))
        self._paint_playstyle()
        self.record.control.set(self.app.recording)
        self.next_row.control.set(self.app.auto_next)
        self.refresh_brawler()
        self._logs_dir = logs_dir()
        # The body's Configure cuts the line to the real width; this is the
        # first cut for a page shown before that event arrives. The label's
        # own box is the room, so use it when it is already sized: a cut to
        # the body's width is a border too wide and sticks out of the line.
        room = self.logs_path.winfo_width()
        if room <= 1:
            room = self.logs_path.master.winfo_width()
        self._fit_logs(room)
        self.refresh_persistence()
        if self._buttons_language is None:
            self._build_language_buttons()
        if self._engine_states is not None:
            self._paint_engine(self._engine_states)
        # The engine probe is a subprocess: reopening Settings must not
        # start another one while the rows it already painted are fresh.
        if (self._engine_states is None
                or time.monotonic() - self._engine_at > 5.0):
            self._read_engine()
        # The card was fitted before it had a name or a description. The
        # wrapped lines it grew here made its box a line short, so its
        # rounded foot was cut at the default size. Fit it again now that
        # the words it has to hold are in it.
        width = self.play_desc.master.winfo_width()
        fit_key = (self._play_name_text, self._play_desc_text, width)
        if width > 1 and fit_key != self._fit_play_key:
            self._fit_play_key = fit_key
            self.play_panel.fit()
        self._fold_soon()

    def _paint_playstyle(self):
        """The play file's name and description, from its own header."""
        path = os.path.abspath(self.app.playstyle_file)
        try:
            stat = os.stat(path)
            file_key = (path, stat.st_mtime_ns, stat.st_size)
        except OSError:
            file_key = (path, 0, 0)
        if file_key == self._play_file_key:
            return
        self._play_file_key = file_key
        try:
            meta, _code = read_meta(self.app.playstyle_file)
        except OSError:
            meta = {}
        self._play_name_text = str(meta.get("name") or
                                   os.path.basename(self.app.playstyle_file))
        description = local_description(
            self.app, self.app.playstyle_file,
            str(meta.get("description") or ""),
            os.path.dirname(os.path.abspath(self.app.playstyle_file)) ==
            os.path.abspath(playstyles_dirs()[0]))
        self._play_desc_text = description
        self._fit_play_desc(self.play_desc.master.winfo_width())

    def refresh_brawler(self):
        """Only the brawler line: pinning must not re-read the whole page."""
        pick = self.app.pick
        state = (self.app.t("brawlers.pinned") if pick.pinned
                 else (self.app.t("brawlers.auto") if self.app.autopick
                       else self.app.t("brawlers.manual")))
        self.brawler_row.set("%s \u00b7 %s \u00b7 %s"
                             % (state, pick.name,
                                self.app.t("pick.match") % pick.match))

    def refresh_mode(self):
        """The two mode lines, without the engine probe or the language row."""
        mode = get(self.app.mode_id)
        self.mode_row.set("%s \u00b7 %s" % (mode.name, mode.team))
        self.playstyle_row.set(os.path.basename(self.app.playstyle_file))
        self._paint_playstyle()
        self.refresh_brawler()

    def _paint_engine(self, states):
        for key, (ok, state_key, args) in states.items():
            text = self.app.t(state_key)
            if args:
                text = text % args
            self._engine_text[key] = text
            self.engine_rows[key + "_state"].configure(
                fg=T.OK if ok else T.DIM)
            # The row's Configure cuts it to the real room once the card is
            # laid out; this is the cut for a state painted before that.
            self._fit_engine_state(key)

    def _fit_engine_state(self, key):
        """The engine state is one line: cut to the room its row leaves.

        The room is the row's width minus the key and its gap, never the
        state's own box, which is the text it would lose. A state fitted to
        the whole row still asks for the key's pixels and sticks out of it.
        """
        full = self._engine_text.get(key)
        if not full:
            return
        row = self.engine_rows[key].master
        room = (row.winfo_width() - self.engine_rows[key].winfo_reqwidth()
                - 12)
        state = self.engine_rows[key + "_state"]
        text = fit(full, max(48, room), T.SMALL)
        T.set_if_changed(state, text=text)

    def _read_engine(self):
        """Ask the page lane for the engine rows; the page keeps painting."""
        if self.jobs.busy:
            return
        self._engine_at = time.monotonic()
        self.jobs.submit(engine_status, apply=self._engine_ready)

    def _engine_ready(self, states, error):
        if error is not None or not states:
            return
        self._engine_states = states
        self._engine_at = time.monotonic()
        self._paint_engine(states)

    def refresh_persistence(self):
        message = save_error_text(self.app)
        if message:
            self.persistence.configure(
                text=self.app.t("settings.not_saved") % message, fg=T.BAD)
        else:
            self.persistence.configure(
                text=self.app.t("settings.saved"), fg=T.DIM)
