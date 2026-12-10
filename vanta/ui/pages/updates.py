"""The Updates page: what is installed, what is published and what is next."""
from __future__ import annotations

import tkinter as tk

from ...core.update_worker import UpdateController
from .. import theme as T
from ..ui_section import card_title
from ..ui_shell import PageHeader
from ..ui_tokens import GUTTER, GUTTER_X
from ..ui_widgets import ReadingRow


class UpdateProgress(tk.Canvas):
    """A single honest bar: the bytes written, not an animation."""

    HEIGHT = 6

    def __init__(self, master, bg=T.SURFACE):
        super().__init__(master, height=self.HEIGHT, bg=bg,
                         highlightthickness=0, bd=0)
        self.value = 0.0
        self.bind("<Configure>", lambda _event: self._draw())
        self._draw()

    def set(self, value):
        self.value = max(0.0, min(1.0, float(value or 0.0)))
        self._draw()

    def _draw(self):
        self.delete("all")
        width = max(1, self.winfo_width())
        T.rounded(self, 0, 0, width, self.HEIGHT - 1, 3,
                  fill=T.SURFACE3, outline="")
        if self.value > 0:
            fill_width = max(3, (width - 1) * self.value)
            T.rounded(self, 0, 0, fill_width, self.HEIGHT - 1, 3,
                      fill=T.ACCENT, outline="")


class UpdatesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self._shown_changelog = None
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1, uniform="set")
        self.grid_columnconfigure(1, weight=1, uniform="set")
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.updates.sub"))
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.check_button = T.Button(
            self.header.right, app.t("updates.check"), self._check,
            variant="ghost", width=116, height=T.BUTTON_H,
            font_size=T.SMALL, icon_name="refresh")
        self.check_button.pack(side="right")

        left = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(left, column=0, padx=(gx, T.GAP_CARD // 2))
        right = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(right, column=1, padx=(T.GAP_CARD // 2, gx))

        status = T.Panel(left, pad=T.PAD_TIGHT)
        status.pack(fill="x")
        card_title(status.body, app.t("updates.status"))
        self.current_row = ReadingRow(status.body, app.t("updates.current"),
                                      "\u2014", cut=True)
        self.latest_row = ReadingRow(status.body, app.t("updates.latest"),
                                     "\u2014", cut=True)
        self.date_row = ReadingRow(status.body, app.t("updates.published"),
                                   "\u2014", cut=True)
        self.repo_row = ReadingRow(status.body, app.t("updates.repo"),
                                   "\u2014", cut=True)
        self.status_label = T.label(status.body, "", T.SMALL, fg=T.MUTED)
        self.status_label.pack(anchor="w", pady=(T.GAP_CONTROL, 0))
        self.progress = UpdateProgress(status.body, bg=T.SURFACE)
        self.progress.pack(fill="x", pady=(7, 0))
        self.action_button = T.Button(
            status.body, app.t("updates.check"), self._act,
            variant="primary", width=176, height=T.BUTTON_H,
            font_size=T.SMALL, bg=T.SURFACE)
        self.action_button.pack(anchor="w", pady=(T.GAP_CARD, 0))
        self.note = T.label(status.body, "", T.EYEBROW, fg=T.DIM,
                            wraplength=390, justify="left")
        self.note.pack(anchor="w", pady=(7, 0))

        modes = T.Panel(left, pad=T.PAD_TIGHT)
        modes.pack(fill="x", pady=(T.GAP_TIGHT, 0))
        card_title(modes.body, app.t("updates.mode"))
        self.mode_notify = T.Button(
            modes.body, app.t("updates.mode.notify"),
            lambda: self._set_mode("notify"), variant="ghost",
            width=120, height=T.BUTTON_H_CARD, font_size=T.SMALL,
            bg=T.SURFACE)
        self.mode_notify.pack(side="left")
        self.mode_stage = T.Button(
            modes.body, app.t("updates.mode.stage"),
            lambda: self._set_mode("stage"), variant="ghost",
            width=166, height=T.BUTTON_H_CARD, font_size=T.SMALL,
            bg=T.SURFACE)
        self.mode_stage.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.mode_hint = T.label(modes.body, app.t("updates.mode.hint"),
                                  T.EYEBROW, fg=T.DIM, wraplength=390,
                                  justify="left")
        self.mode_hint.pack(anchor="w", pady=(T.GAP_CONTROL, 0))

        changes = T.Panel(right, pad=T.PAD_TIGHT)
        changes.pack(fill="both", expand=True)
        card_title(changes.body, app.t("updates.changes"))
        self.rail = T.ScrollRail(changes.body, self._scroll_text,
                                  width=10, bg=T.SURFACE)
        self.rail.pack(side="right", fill="y")
        self.changelog = tk.Text(
            changes.body, bg=T.SURFACE, fg=T.MUTED, bd=0, relief="flat",
            highlightthickness=0, font=T.font(T.SMALL), padx=0, pady=2,
            wrap="word", insertbackground=T.BG, state="disabled",
            selectbackground=T.SURFACE3, selectforeground=T.TEXT,
            yscrollcommand=self.rail.set)
        self.changelog.pack(side="left", fill="both", expand=True,
                            padx=(0, T.GAP_ROW))

    def _scroll_text(self, *args):
        self.changelog.yview(*args)

    def _set_mode(self, mode):
        self.app.set_update_mode(mode)
        self.render()

    def _check(self):
        self.app.updates.start_check()
        self.render()

    def _act(self):
        state = self.app.updates.state
        if state.phase == "ready":
            self.app.restart_app()
        elif state.phase == "available":
            self.app.updates.start_download()
        else:
            self.app.updates.start_check()
        self.render()

    def on_show(self):
        if (self.app.updates.state.phase == "idle"
                and getattr(self.app, "_auto_update", False)):
            self.app.updates.start_check()
        self.render()

    def render(self):
        controller: UpdateController = self.app.updates
        state = controller.state
        self.current_row.set("v%s" % state.current)
        self.latest_row.set(state.latest or "\u2014")
        self.date_row.set((state.published or "\u2014")[:10])
        # The repository row names the host, not the account behind it: the
        # owner's handle is not part of the interface.
        self.repo_row.set("github" if controller.repo else "\u2014")
        self.status_label.configure(text=self.app.t("updates.state." + state.phase))
        self.progress.set(state.progress if state.phase == "downloading" else
                          (1.0 if state.phase == "ready" else 0.0))
        mode = controller.mode
        self.mode_notify.set_enabled(mode != "notify")
        self.mode_stage.set_enabled(mode != "stage")
        action, enabled = self._action_for(state.phase)
        self.action_button.set_label(self.app.t(action))
        self.action_button.set_enabled(enabled)
        self.check_button.set_enabled(not controller.busy
                                      and state.phase != "downloading")
        if state.phase == "error":
            self.note.configure(text=self.app.t("updates.error") + "\n"
                                + (state.error or ""),
                                fg=T.BAD)
        elif state.phase == "ready":
            self.note.configure(text=self.app.t("updates.ready_note"), fg=T.MUTED)
        elif state.phase == "downloading":
            self.note.configure(text=self.app.t("updates.downloading_note"),
                                fg=T.MUTED)
        else:
            self.note.configure(text="", fg=T.DIM)
        text = ""
        if state.check is not None and state.check.changelog:
            text = state.check.changelog
        elif state.phase == "ready":
            text = state.pending_changelog or self.app.t("updates.ready_note")
        if not text:
            text = self.app.t("updates.no_changelog")
        if text != self._shown_changelog:
            self._shown_changelog = text
            self.changelog.configure(state="normal")
            self.changelog.delete("1.0", "end")
            self.changelog.insert("1.0", text)
            self.changelog.configure(state="disabled")

    def _action_for(self, phase):
        if phase == "checking":
            return "updates.checking", False
        if phase == "downloading":
            return "updates.downloading", False
        if phase == "ready":
            return "updates.restart", True
        if phase == "available":
            return "updates.download", True
        if phase == "error":
            return "updates.check_again", True
        if phase == "uptodate":
            return "updates.check_again", True
        return "updates.check", True
