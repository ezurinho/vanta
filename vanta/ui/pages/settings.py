"""The session, engine, data, language and about panels."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog

from ... import APP_NAME, __version__
from ...core import autostart, backup, repo_agent
from ...core.brawlers import BY_ID
from ...core.breaks import next_every, normalise_every
from ...core.guard import next_tilt, normalise_tilt
from ...core.modes import get
from ...core.performance import next_profile, normalise_profile
from ...core.resources import (
    logs_dir,
    playstyles_dirs,
)
from ...core.sandbox import read_meta
from ...core.schedule import next_hours, normalise_hours
from ...core.trophygoal import next_goal as next_trophy_goal
from ...core.trophygoal import normalise_goal as normalise_trophy_goal
from ...core.trophystop import next_stop, normalise_stop
from .. import folds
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
    fit,
    local_description,
)
from ..ui_widgets import (
    SettingRow,
)
from .errors import load_notice, save_error_text


def _shown_dir(path: str) -> str:
    """A path without the Windows account name in the visible label."""
    home = os.path.expanduser("~")
    if home and path.lower().startswith(home.lower() + os.sep):
        return "%USERPROFILE%" + path[len(home):]
    return path


def agent_label(parent):
    """The repo agent line: the same one-line status the CLI prints."""
    return T.label(parent, repo_agent.ui_line(), T.EYEBROW, fg=T.ACCENT)


class SettingsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        # The engine rows ask the MuMu manager, which is a subprocess. The
        # card paints with the last answer it got and fills the rows when
        # the worker lands: the first click on Settings waits for neither.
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
        self.header.body_grid(left, column=0, padx=(gx, T.GAP_CARD // 2))
        right = self.right = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(right, column=1, padx=(T.GAP_CARD // 2, gx))

        session = T.Panel(left, pad=T.PAD_TIGHT)
        session.pack(fill="x")
        card_title(session.body, app.t("settings.session"))
        self.record = SettingRow(session.body, app.t("settings.record"),
                                 app.t("settings.record_hint"))
        self.record.attach(T.Toggle(self.record, app.recording, app.set_recording))
        # Dark is the default and the only palette the app shipped before;
        # the light row is opt-in. The toggle saves; the window repaints on
        # the next start, like the language card beside it.
        self.theme_row = SettingRow(session.body, app.t("settings.dark"),
                                    app.t("settings.dark_hint"))
        self.theme_buttons = tk.Frame(self.theme_row, bg=T.SURFACE)
        self.theme_row.attach(self.theme_buttons)
        self._build_theme_buttons()
        self.next_row = SettingRow(session.body, app.t("settings.auto_next"),
                                   self._next_hint())
        self.next_button = T.Button(self.next_row, self._next_label(),
                                    self._cycle_next, variant="ghost",
                                    width=104, height=T.BUTTON_H_CARD,
                                    font_size=T.SMALL, bg=T.SURFACE)
        self.next_row.attach(self.next_button)
        # Tilt guard: off, 2, 3 or 5 losses in one sitting before a break
        # suggestion. One button cycles and saves, like the Home goal button.
        self.tilt_row = SettingRow(session.body, app.t("settings.tilt"),
                                   app.t("settings.tilt_hint"))
        self.tilt_button = T.Button(self.tilt_row, self._tilt_label(),
                                    self._cycle_tilt, variant="ghost",
                                    width=104, height=T.BUTTON_H_CARD,
                                    font_size=T.SMALL, bg=T.SURFACE)
        self.tilt_row.attach(self.tilt_button)
        # Stop at daily goal: when today's decided matches reach the goal,
        # the chain ends instead of starting another match. Off by default.
        self.goal_stop_row = SettingRow(session.body, app.t("settings.goal_stop"),
                                        app.t("settings.goal_stop_hint"))
        self.goal_stop_toggle = T.Toggle(
            self.goal_stop_row, bool(app.settings.get("stop_at_goal", False)),
            self._set_goal_stop)
        self.goal_stop_row.attach(self.goal_stop_toggle)
        # Session breaks: off, 30, 45, 60 or 90 minutes of play before a
        # ten-minute rest that starts the chain again by itself.
        self.break_row = SettingRow(session.body, app.t("settings.break"),
                                    app.t("settings.break_hint"))
        self.break_button = T.Button(self.break_row, self._break_label(),
                                     self._cycle_break, variant="ghost",
                                     width=104, height=T.BUTTON_H_CARD,
                                     font_size=T.SMALL, bg=T.SURFACE)
        self.break_row.attach(self.break_button)
        # Trophy stop: off, 10, 20, 30 or 50 trophies lost in one sitting
        # before the chain stops instead of chasing the loss.
        self.trophy_row = SettingRow(session.body, app.t("settings.trophy"),
                                     app.t("settings.trophy_hint"))
        self.trophy_button = T.Button(self.trophy_row, self._trophy_label(),
                                      self._cycle_trophy, variant="ghost",
                                      width=104, height=T.BUTTON_H_CARD,
                                      font_size=T.SMALL, bg=T.SURFACE)
        self.trophy_row.attach(self.trophy_button)
        # Trophy goal: off, 50, 100, 200 or 300 net trophies today. Home
        # shows the progress beside today's record.
        self.trophy_goal_row = SettingRow(session.body, app.t("settings.trophy_goal"),
                                          app.t("settings.trophy_goal_hint"))
        self.trophy_goal_button = T.Button(self.trophy_goal_row, self._trophy_goal_label(),
                                           self._cycle_trophy_goal, variant="ghost",
                                           width=104, height=T.BUTTON_H_CARD,
                                           font_size=T.SMALL, bg=T.SURFACE)
        self.trophy_goal_row.attach(self.trophy_goal_button)
        # Farm hours: off, 22-06, 23-07, 00-08 or 01-09. The night daemon
        # only plays inside the window; the window command ignores it.
        self.farm_row = SettingRow(session.body, app.t("settings.farm_hours"),
                                   app.t("settings.farm_hours_hint"))
        self.farm_button = T.Button(self.farm_row, self._farm_label(),
                                    self._cycle_farm, variant="ghost",
                                    width=104, height=T.BUTTON_H_CARD,
                                    font_size=T.SMALL, bg=T.SURFACE)
        self.farm_row.attach(self.farm_button)
        # Capture profile: balanced, low-end, quality or high-ips. Only the
        # live route's stream flags change; balanced keeps the defaults.
        self.performance_row = SettingRow(
            session.body, app.t("settings.performance"),
            app.t("settings.performance_hint"))
        self.performance_button = T.Button(
            self.performance_row, self._performance_label(),
            self._cycle_performance, variant="ghost", width=104,
            height=T.BUTTON_H_CARD, font_size=T.SMALL, bg=T.SURFACE)
        self.performance_row.attach(self.performance_button)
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
        self.session_panel = session
        self._all_rows = (self.record, self.theme_row, self.next_row,
                          self.tilt_row, self.goal_stop_row, self.break_row,
                          self.trophy_row, self.trophy_goal_row, self.farm_row,
                          self.performance_row,
                          self.brawler_row, self.mode_row, self.playstyle_row)
        # Simple hides the fine rows; advanced shows every row.
        self._simple_rows = tuple(row for row in self._all_rows
                                  if row not in (self.record, self.tilt_row,
                                                 self.break_row,
                                                 self.trophy_row,
                                                 self.trophy_goal_row,
                                                 self.farm_row,
                                                 self.performance_row))
        self._rows = self._all_rows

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
        self.play_sandbox.pack(anchor="w", pady=(T.GAP_CARD // 2, 0))
        play_row = tk.Frame(playstyle.body, bg=T.SURFACE)
        play_row.pack(fill="x", pady=(10, 0))
        self.play_row = play_row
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
        shortcuts = T.Panel(left, pad=6)
        shortcuts.pack(fill="x", pady=(2, 0))
        card_title(shortcuts.body, app.t("settings.shortcuts"))
        # One row per shortcut. Two columns halved the width, and the long
        # actions were cut at 1280 ("commands, pages and every r"). The fold
        # hides the panel when it cannot hold the rows; a cut word is worse.
        shortcut_grid = tk.Frame(shortcuts.body, bg=T.SURFACE)
        shortcut_grid.pack(fill="x")
        for keys, action in (
                (app.t("settings.shortcut_start"),
                 app.t("settings.shortcut_start_action")),
                (app.t("settings.shortcut_palette"),
                 app.t("settings.shortcut_palette_action")),
                (app.t("settings.shortcut_pages"),
                 app.t("settings.shortcut_pages_action")),
                (app.t("settings.shortcut_close"),
                 app.t("settings.shortcut_close_action"))):
            row = tk.Frame(shortcut_grid, bg=T.SURFACE)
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
        self._lang_note_shown = True
        self.lang_row.bind("<Configure>", self._fit_lang_note, add="+")
        self._build_language_buttons()
        self.lang_panel = lang

        # The engine rows are the ones the Debug page shows: one card owns
        # the probe, the cut and the five-second guard.
        self.engine = EngineCard(right, app, app.t("settings.engine"))

        data = self.data_panel = T.Panel(right, pad=T.PAD_TIGHT)
        data.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(data.body, app.t("settings.data"))
        # A path has no spaces: wrapping does nothing and its line sticks
        # out of the column, so the label is cut to the panel instead.
        self._logs_dir = _shown_dir(logs_dir())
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
        # The saved line and the repo agent line share one quiet block so
        # the data card folds both together before it is cut.
        self._notes = tk.Frame(data.body, bg=T.SURFACE)
        self._notes.pack(fill="x", pady=(T.GAP_ROW, 0))
        self.persistence = T.label(self._notes, app.t("settings.saved"),
                                   T.EYEBROW, fg=T.DIM, wraplength=380,
                                   justify="left")
        self.persistence.pack(anchor="w")
        self._agent_text = repo_agent.ui_line()
        self.agent_line = T.label(self._notes, self._agent_text, T.EYEBROW,
                                   fg=T.ACCENT)
        self.agent_line.pack(anchor="w", fill="x", pady=(T.GAP_CONTROL, 0))
        self.agent_line.bind("<Configure>", lambda e: self._fit_agent(e.width))
        self._persistence_shown = True
        # Start with Windows: one HKCU Run value, read back after the write.
        # It lives in the data card, not the session column: the session
        # column folds rows at the minimum window and this switch must stay
        # reachable at every size.
        self.startup_row = tk.Frame(data.body, bg=T.SURFACE)
        self.startup_row.pack(fill="x", pady=(T.GAP_ROW, 0))
        self.startup_toggle = T.Toggle(
            self.startup_row, bool(app.settings.get("start_with_windows", False)),
            self._set_startup)
        self.startup_toggle.pack(side="right")
        T.label(self.startup_row, app.t("settings.start_with_windows"),
                T.SMALL, fg=T.TEXT).pack(side="left")
        row = tk.Frame(data.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(T.GAP_CONTROL, 0))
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
        # One file with the settings, the learning and the playstyle
        # options: export writes it to the logs folder, import restores it.
        self.backup_row = tk.Frame(data.body, bg=T.SURFACE)
        self.backup_row.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        self.export_btn = T.Button(
            self.backup_row, app.t("settings.backup_export"),
            self._export_backup, variant="ghost", width=96,
            height=T.BUTTON_H_CARD, font_size=T.SMALL, bg=T.SURFACE)
        self.export_btn.pack(side="left")
        self.import_btn = T.Button(
            self.backup_row, app.t("settings.backup_import"),
            self._import_backup, variant="quiet", width=96,
            height=T.BUTTON_H_CARD, font_size=T.SMALL, bg=T.SURFACE)
        self.import_btn.pack(side="left", padx=(T.GAP_CONTROL, 0))

        # Simple keeps the fine settings out of the way: the engine, the
        # tilt guard and the data folders live in advanced. This card says
        # so and offers the same switch the header carries.
        self.simple_panel = T.Panel(right, pad=T.PAD_TIGHT)
        card_title(self.simple_panel.body, app.t("settings.simple_title"))
        self.simple_note = T.label(
            self.simple_panel.body, app.t("settings.simple_note"),
            T.SMALL, fg=T.MUTED, wraplength=260, justify="left")
        self.simple_note.pack(anchor="w", pady=(2, 0))
        self.simple_open = T.Button(
            self.simple_panel.body, app.t("settings.simple_open"),
            lambda: app.set_ui_mode("advanced"), variant="ghost", width=120,
            height=T.BUTTON_H_CARD, font_size=T.SMALL, bg=T.SURFACE)
        self.simple_open.pack(anchor="w", pady=(T.GAP_ROW, 0))

        about = T.Panel(right, pad=T.PAD_TIGHT)
        about.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(about.body, app.t("settings.about"))
        tk.Label(about.body, text="%s v%s" % (APP_NAME, __version__), bg=T.SURFACE,
                 fg=T.TEXT, font=T.font(T.LABEL, "bold"), anchor="w").pack(anchor="w")
        # The exact footer every VANTA window carries.
        T.label(about.body, "made by ezur", T.EYEBROW, fg=T.DIM).pack(
            anchor="w", pady=(3, 0))
        # Both notes start wrapped to a narrow room: a long wrap at build
        # time would pin the column's minimum width and the wrap could then
        # never shrink again when the window gets smaller.
        self.about_text = T.label(
            about.body, app.t("settings.about_note"),
            T.SMALL, fg=T.MUTED, wraplength=220)
        self.about_text.pack(anchor="w", pady=(2, 0))
        self.about_note = T.label(
            about.body, app.t("settings.safety"),
            T.EYEBROW, fg=T.DIM, wraplength=220)
        self.about_note.pack(anchor="w", pady=(T.GAP_ROW, 0))
        # Wrapped to the panel body, not to the label: the label's own width
        # is its text's width, so it would only ever narrow and never expand
        # again after the window grows back.
        self._about_panel = about
        self._about_fit_pending = False
        self._about_fit_job = None
        about.body.bind("<Configure>", lambda e: self._wrap_about(e))

        self.about_button = T.Button(
            about.body, "GitHub", app.open_repo, variant="quiet", width=84,
            height=T.BUTTON_H_CARD, font_size=T.SMALL, icon_name="code",
            bg=T.SURFACE)
        self.about_button.pack(anchor="w", pady=(T.GAP_CARD // 2, 0))
        self._about_text_shown = True

        for panel in (session, playstyle, shortcuts, lang, self.engine.panel,
                       data, self.simple_panel, about):
            panel.fit()

        # The right column loses its About panel before that panel is cut:
        # the version and the licence do not need the last 25 pixels.
        self._right_panels = (self.lang_panel, self.engine.panel,
                              self.data_panel, self._about_panel)
        self._about_shown = True
        self._about_need = 0
        right.bind("<Configure>", self._fit_right)

        # Shortcuts are the last panel in the column: on a scaled display
        # they are the part that no longer fits, and a clipped panel is
        # worse than a hidden one.
        self._shortcuts = shortcuts
        # Kept for the fold checks: the two full panels and the last one.
        self._left_panels = (session, playstyle, shortcuts)
        self._left_state = None
        self._left_needs = {}
        self._left_width = 0
        self._measuring_left = False
        self._shortcuts_shown = True
        left.bind("<Configure>", self._fit_left)

    def apply_ui_mode(self):
        """Simple hides the fine settings; advanced shows every row and card."""
        advanced = getattr(self.app, "ui_mode", "simple") == "advanced"
        self._rows = self._all_rows if advanced else self._simple_rows
        # Left column: rebuild the row set and measure it again.
        self._left_state = None
        self._left_needs = {}
        self._set_left_state("all")
        # Right column: the engine and the data folders are advanced; the
        # simple card takes their place with a way back.
        for panel in (self.engine.panel, self.data_panel, self.simple_panel,
                      self._about_panel):
            panel.pack_forget()
        if advanced:
            self.engine.panel.pack(fill="x", pady=(T.GAP_TIGHT, 0))
            self.data_panel.pack(fill="x", pady=(T.GAP_TIGHT, 0))
            self._right_panels = (self.lang_panel, self.engine.panel,
                                  self.data_panel, self._about_panel)
        else:
            self.simple_panel.pack(fill="x", pady=(T.GAP_TIGHT, 0))
            self._right_panels = (self.lang_panel, self.simple_panel,
                                  self._about_panel)
        self._about_shown = False
        self._about_text_shown = False
        self._persistence_shown = False
        self._apply_right(self.right.winfo_height())
        self._apply_left(self.left.winfo_height())

    def _fit_logs(self, width):
        """The data folder is one line: cut to the column, never wrapped.

        The margin is the label's own border and padding: a cut measured to
        the box itself still asks for those pixels and pokes out of it.
        """
        text = fit(self._logs_dir, max(120, width - 16), T.SMALL)
        T.set_if_changed(self.logs_path, text=text)

    def _fit_agent(self, width):
        """The agent line is one line: cut to the column, never wrapped."""
        if width <= 1:
            return
        text = fit(self._agent_text, max(120, width - 16), T.EYEBROW)
        T.set_if_changed(self.agent_line, text=text)

    def _fit_lang_note(self, event):
        """The restart note gives way before it runs under the options."""
        if event.width <= 1:
            return
        need = (self.lang_buttons.winfo_reqwidth() + T.GAP_CONTROL
                + self.lang_note.winfo_reqwidth())
        want = event.width >= need
        if want == self._lang_note_shown:
            return
        self._lang_note_shown = want
        if want:
            self.lang_note.pack(side="left", padx=(T.GAP_CONTROL, 0))
        else:
            self.lang_note.pack_forget()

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

    def _wrap_about(self, event=None):
        # The room is the right column's width, not the panel body's own
        # width: the body is sized by its children, so a wrap read from it
        # can only shrink and never grow back (or it pins the column).
        column = self.right.winfo_width()
        if column <= 1:
            column = getattr(event, "width", 0) or 0
        room = max(160, column - 2 * T.PAD_TIGHT - 6)
        moved = T.rewrap(self.about_note, room, 120)
        moved = T.rewrap(self.about_text, room, 120) or moved
        moved = T.rewrap(self.simple_note, room, 120) or moved
        if not moved:
            return
        # A panel fit inside a Configure would re-enter the idle loop that is
        # already delivering this event; defer it to the next idle pass.
        if not self._about_fit_pending:
            self._about_fit_pending = True
            self._about_fit_job = self.after_idle(self._fit_about_panel)

    def _fit_about_panel(self):
        self._about_fit_pending = False
        self._about_fit_job = None
        self._about_panel.fit()

    @staticmethod
    def _column_need(panels):
        """The room a stacked column needs, with the gaps it really has."""
        return folds.column_need([panel.winfo_reqheight() for panel in panels],
                                 T.GAP_TIGHT)

    def _fit_right(self, event):
        self._wrap_about()
        self._apply_right(event.height)
        self._fold_soon()

    def _fit_left(self, event):
        if event.width <= 1 or self._measuring_left:
            return
        if (not self._left_needs
                or abs(event.width - self._left_width) > 2):
            self._measure_left()
        self._apply_left(event.height)
        self._fold_soon()

    def _apply_right(self, height):
        if height <= 1:
            return
        panels = self._right_panels
        about = panels[-1]
        before = panels[:-1]
        visible = (sum(panel.winfo_reqheight() for panel in before)
                   + T.GAP_TIGHT * len(before))
        # The note is part of the card's full height even when it is hidden:
        # measuring the folded card let the next pass decide the note fit
        # and put it back, the classic two-state fold.
        need = visible
        if self.data_panel in before:
            full_data = self.data_panel.winfo_reqheight()
            if not self._persistence_shown:
                full_data += self._notes.winfo_reqheight() + T.GAP_ROW
            need = visible - self.data_panel.winfo_reqheight() + full_data
        self._about_need = visible + T.GAP_TIGHT + about.winfo_reqheight()
        # When the column is a few pixels short, the About card drops its
        # long note instead of the whole card: the status, version and the
        # safety line stay reachable at the minimum window size.
        text_need = self.about_text.winfo_reqheight() + 2
        compact_need = self._about_need - text_need
        full_about = height >= self._about_need
        want_about = full_about or height >= compact_need
        if want_about != self._about_shown:
            self._about_shown = want_about
            if want_about:
                about.pack(fill="x", pady=(T.GAP_TIGHT, 0))
            else:
                about.pack_forget()
        if want_about and full_about != self._about_text_shown:
            self._about_text_shown = full_about
            if full_about:
                self.about_text.pack(anchor="w", pady=(2, 0), before=self.about_button)
            else:
                self.about_text.pack_forget()
            about.fit()
        # The saved line and the agent line are the data card's quietest
        # sentences: they give way when the column is short, before the card
        # is cut.
        want_note = height >= need
        if want_note != self._persistence_shown:
            self._persistence_shown = want_note
            if want_note:
                self._notes.pack(fill="x", pady=(T.GAP_ROW, 0),
                                 before=self.startup_row)
            else:
                self._notes.pack_forget()
            self.data_panel.fit()

    def _set_left_state(self, state):
        """Show the rows and prose the chosen density can hold."""
        if state == self._left_state:
            return
        self._left_state = state
        if state == "all":
            rows = self._rows
            desc = sandbox = True
            gap = T.GAP_TIGHT
        elif state == "compact":
            rows = self._rows[:3]
            desc, sandbox = False, False
            gap = 2
        else:
            rows = self._rows[:2]
            desc = sandbox = False
            gap = 2
        for row in self._all_rows:
            row.pack_forget()
        # Two pixels, not six: eight session rows plus the shortcuts card
        # have to share the 1320x860 column at 125%. Six px a side pushed
        # the shortcuts out of a window the layout contract keeps them in.
        for row in rows:
            row.pack(fill="x", pady=2)
        for line, want, gap_y in ((self.play_desc, desc, (2, 0)),
                                  (self.play_sandbox, sandbox, (6, 0))):
            if want:
                line.pack(anchor="w", pady=gap_y, before=self.play_row)
            else:
                line.pack_forget()
        self.play_panel.pack_configure(pady=(gap, 0))
        self.session_panel.fit()
        self.play_panel.fit()

    def _measure_left(self):
        """Measure each density once, against the column it will live in."""
        if self._measuring_left or self.left.winfo_width() <= 1:
            return
        self._measuring_left = True
        try:
            self.left.update_idletasks()
            self._left_width = self.left.winfo_width()
            for state in ("all", "compact", "tight"):
                self._left_state = None
                self._set_left_state(state)
                # Packing new rows does not update requested sizes until the
                # geometry manager runs; without this the "all" need is short.
                self.left.update_idletasks()
                gap = T.GAP_TIGHT if state == "all" else 2
                self._left_needs[state] = (
                    self.session_panel.winfo_reqheight()
                    + gap + self.play_panel.winfo_reqheight())
            self._left_state = None
            self._set_left_state("all")
        finally:
            self._measuring_left = False

    def _apply_left(self, height):
        if height <= 1:
            return
        if not self._left_needs:
            if self.left.winfo_width() <= 1:
                return
            self._measure_left()
        if not self._left_needs:
            return
        # At 150% the measured compact column still asked for one row more
        # than the page has once its values wrap. Two rows are the honest
        # density there; the unscaled page keeps the measured ladder.
        self._set_left_state(folds.left_state(height, self._left_needs,
                                              T.is_scaled(self)))
        # The shortcut fold is judged against the full column, never the
        # folded one: otherwise dropping rows for the shortcuts made room
        # for the shortcuts the rows were dropped to avoid.
        want = folds.shortcuts_fit(height, self._left_needs["all"],
                                   self._shortcuts.winfo_reqheight())
        if want == self._shortcuts_shown:
            return
        self._shortcuts_shown = want
        if want:
            self._shortcuts.pack(fill="x", pady=(2, 0))
            self._shortcuts.fit()
        else:
            self._shortcuts.pack_forget()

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
        job, self._about_fit_job = self._about_fit_job, None
        T.cancel(self, job)
        self._about_fit_pending = False

    def _next_label(self):
        mode = getattr(self.app, "auto_next_mode", "next")
        if mode not in ("off", "next", "rematch"):
            mode = "next" if getattr(self.app, "auto_next", True) else "off"
        return self.app.t("settings.next." + mode)

    def _next_hint(self):
        mode = getattr(self.app, "auto_next_mode", "next")
        if mode not in ("off", "next", "rematch"):
            mode = "next"
        return self.app.t("settings.next_hint." + mode)

    def refresh_next_mode(self):
        self.next_button.set_label(self._next_label())
        self.next_row.set(self._next_hint())

    def _cycle_next(self):
        current = getattr(self.app, "auto_next_mode", "next")
        order = ("off", "next", "rematch")
        try:
            following = order[(order.index(current) + 1) % len(order)]
        except ValueError:
            following = "next"
        self.app.set_auto_next_mode(following)

    def _tilt_label(self):
        value = normalise_tilt(self.app.settings.get("tilt_guard", 0))
        if value:
            return self.app.t("settings.tilt.set", n=value)
        return self.app.t("settings.tilt.off")

    def _cycle_tilt(self):
        value = next_tilt(self.app.settings.get("tilt_guard", 0))
        self.app.settings["tilt_guard"] = value
        self.app._save()
        self.tilt_button.set_label(self._tilt_label())
        page = getattr(self.app, "pages", {}).get("home")
        goal = getattr(page, "goal", None)
        if goal is not None:
            goal.refresh()

    def _break_label(self):
        value = normalise_every(self.app.settings.get("break_every", 0))
        if value:
            return self.app.t("settings.break.set", n=value)
        return self.app.t("settings.break.off")

    def _cycle_break(self):
        value = next_every(self.app.settings.get("break_every", 0))
        self.app.settings["break_every"] = value
        self.app._save()
        self.break_button.set_label(self._break_label())

    def _trophy_label(self):
        value = normalise_stop(self.app.settings.get("trophy_stop", 0))
        if value:
            return self.app.t("settings.trophy.set", n=value)
        return self.app.t("settings.trophy.off")

    def _cycle_trophy(self):
        value = next_stop(self.app.settings.get("trophy_stop", 0))
        self.app.settings["trophy_stop"] = value
        self.app._save()
        self.trophy_button.set_label(self._trophy_label())

    def _trophy_goal_label(self):
        value = normalise_trophy_goal(self.app.settings.get("trophy_goal", 0))
        if value:
            return self.app.t("settings.trophy_goal.set", n=value)
        return self.app.t("settings.trophy_goal.off")

    def _cycle_trophy_goal(self):
        value = next_trophy_goal(self.app.settings.get("trophy_goal", 0))
        self.app.settings["trophy_goal"] = value
        self.app._save()
        self.trophy_goal_button.set_label(self._trophy_goal_label())
        page = getattr(self.app, "pages", {}).get("home")
        brief = getattr(page, "brief", None)
        paint = getattr(brief, "_paint_goal", None)
        if callable(paint):
            paint()

    def _farm_label(self):
        value = normalise_hours(self.app.settings.get("farm_hours", ""))
        if not value:
            return self.app.t("settings.farm_hours.off")
        start, _sep, end = value.partition("-")
        return self.app.t("settings.farm_hours.set",
                          start="%s:00" % start, end="%s:00" % end)

    def _cycle_farm(self):
        value = next_hours(self.app.settings.get("farm_hours", ""))
        self.app.settings["farm_hours"] = value
        self.app._save()
        self.farm_button.set_label(self._farm_label())

    def _performance_label(self):
        value = normalise_profile(self.app.settings.get("performance", ""))
        return self.app.t("settings.performance." + value)

    def _cycle_performance(self):
        value = next_profile(self.app.settings.get("performance", ""))
        self.app.settings["performance"] = value
        self.app._save()
        self.performance_button.set_label(self._performance_label())

    def _export_backup(self):
        """Write one backup file with the settings, learning and options."""
        try:
            path = backup.export_backup()
        except OSError as error:
            self.app._log(self.app.t("log.backup_failed", error=error), "err")
            return
        self.app._log(self.app.t("log.backup_saved", path=path), "ok")

    def _import_backup(self):
        """Pick a backup file and restore it."""
        path = filedialog.askopenfilename(
            parent=self, title=self.app.t("settings.backup_import"),
            initialdir=logs_dir(),
            filetypes=[(self.app.t("settings.backup_files"), "*.json"),
                       ("JSON", "*.json")])
        if not path:
            return
        self._restore_backup(path)

    def _restore_backup(self, path):
        """Apply a backup file, reload the app state and say so in the log."""
        try:
            backup.import_backup(path)
        except ValueError as error:
            self.app._log(self.app.t("log.backup_bad", error=error), "err")
            return False
        self._refresh_after_restore()
        self.app._log(self.app.t("log.backup_restored"), "ok")
        return True

    def _refresh_after_restore(self):
        """Reload the settings and the learning from disk after a restore."""
        from ...core.learning import Learning
        from ...core.resources import load_settings
        loaded = load_settings()
        self.app.settings.clear()
        self.app.settings.update(loaded)
        self.app.recording = bool(loaded.get("record", True))
        self.record.control.set(self.app.recording)
        self.app.autopick = bool(loaded.get("autopick", True))
        pinned = str(loaded.get("pinned") or "") if self.app.autopick else ""
        self.app.pinned = pinned if pinned in BY_ID else ""
        if getattr(self.app, "_persist", False):
            self.app.learning = Learning(enabled=True)
        self.next_button.set_label(self._next_label())
        self.tilt_button.set_label(self._tilt_label())
        self.break_button.set_label(self._break_label())
        self.trophy_button.set_label(self._trophy_label())
        self.trophy_goal_button.set_label(self._trophy_goal_label())
        self.farm_button.set_label(self._farm_label())
        self.performance_button.set_label(self._performance_label())
        self.goal_stop_toggle.set(bool(loaded.get("stop_at_goal", False)))
        self.startup_toggle.set(bool(loaded.get("start_with_windows", False)))
        self.refresh_theme()
        self.refresh_language()
        self.refresh_mode()
        self.refresh_persistence()
        self.refresh_agent()
        refresh_pick = getattr(self.app, "_refresh_pick", None)
        if callable(refresh_pick):
            refresh_pick()

    def _set_goal_stop(self, value):
        """Save the stop-at-goal toggle through the one settings writer."""
        self.app.settings["stop_at_goal"] = bool(value)
        self.app._save()

    def _set_startup(self, value):
        """Write or remove the HKCU Run value, then save the matching flag.

        A refused write (policy, permissions, no registry) puts the toggle
        back and says so in the log; the saved setting never claims a start
        entry that is not in the registry.
        """
        wanted = bool(value)
        if not autostart.set_enabled(wanted):
            self.startup_toggle.set(bool(self.app.settings.get("start_with_windows", False)))
            self.app._log("log.startup_failed", "err")
            return
        self.app.settings["start_with_windows"] = wanted
        self.app._save()
        self.app._log("log.startup_on" if wanted else "log.startup_off", "ok")

    def _build_theme_buttons(self):
        """dark, light or rgb in one segmented row; the saved side is lit."""
        for child in self.theme_buttons.winfo_children():
            child.destroy()
        saved = str((self.app.settings.get("theme") if self.app._persist
                     else self.app.theme) or "dark").strip().lower()
        if saved not in ("dark", "light", "rgb"):
            saved = "dark"
        for key, label, action in (
                ("dark", self.app.t("settings.theme_dark"), lambda: self.app.set_dark_mode(True)),
                ("light", self.app.t("settings.theme_light"), lambda: self.app.set_dark_mode(False)),
                ("rgb", self.app.t("settings.theme_rgb"), lambda: self.app.set_rgb_mode(True))):
            T.Button(self.theme_buttons, label, action,
                     variant="primary" if key == saved else "quiet",
                     width=46, height=T.BUTTON_H_CARD,
                     font_size=T.EYEBROW, bg=T.SURFACE).pack(
                side="left", padx=(0, T.GAP_ROW))
        self._theme_saved = saved

    def refresh_theme(self):
        self._build_theme_buttons()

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
            T.Button(self.lang_buttons, code,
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
        self.refresh_next_mode()
        self.refresh_brawler()
        self._logs_dir = _shown_dir(logs_dir())
        # The body's Configure cuts the line to the real width; this is the
        # first cut for a page shown before that event arrives. The label's
        # own box is the room, so use it when it is already sized: a cut to
        # the body's width is a border too wide and sticks out of the line.
        room = self.logs_path.winfo_width()
        if room <= 1:
            room = self.logs_path.master.winfo_width()
        self._fit_logs(room)
        self.refresh_persistence()
        self.refresh_agent()
        if self._buttons_language is None:
            self._build_language_buttons()
        # The engine probe is a subprocess: reopening Settings must not
        # start another one while the rows it already painted are fresh.
        self.engine.refresh(self.jobs)
        # The card was fitted before it had a name or a description. The
        # wrapped lines it grew here made its box a line short, so its
        # rounded foot was cut at the default size. Fit it again now that
        # the words it has to hold are in it.
        width = self.play_desc.master.winfo_width()
        fit_key = (self._play_name_text, self._play_desc_text, width)
        if width > 1 and fit_key != self._fit_play_key:
            self._fit_play_key = fit_key
            self.play_panel.fit()
        # The rows gained their real values after the first measurement: a
        # compact column measured on empty rows keeps one row too many and
        # clips the brawler line at 150%. Measure again with the text in.
        self._left_needs.clear()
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

    def refresh_persistence(self):
        message = save_error_text(self.app)
        if message:
            self.persistence.configure(
                text=self.app.t("settings.not_saved") % message, fg=T.BAD)
            return
        status, notice = load_notice(self.app)
        if notice:
            key = ("settings.load_recovered" if status == "recovered"
                   else "settings.load_problem")
            self.persistence.configure(
                text=self.app.t(key) % notice,
                fg=T.ACCENT if status == "recovered" else T.BAD)
            return
        self.persistence.configure(
            text=self.app.t("settings.saved"), fg=T.DIM)

    def refresh_agent(self):
        """Read the agent memory and paint the one-line status."""
        self._agent_text = repo_agent.ui_line()
        self.agent_line.configure(text=self._agent_text, fg=T.ACCENT)
        try:
            width = int(self.agent_line.winfo_width())
        except (AttributeError, tk.TclError, TypeError, ValueError):
            width = 0
        if width > 1:
            self._fit_agent(width)
