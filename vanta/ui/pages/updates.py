"""The Updates page: what is installed, what is published and what is next."""

from __future__ import annotations

import tkinter as tk

from ...core.doctor import doctor_headline, doctor_text, rows_for_app
from ...core.update_worker import UpdateController
from ...core.updates import plain_notes
from .. import theme as T
from ..ui_section import card_title
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import GUTTER, GUTTER_X
from ..ui_widgets import ReadingRow

# The page reads as one column below this width and as a side column plus the
# changelog above it. The app's 1120 px floor opens with 896 px of page, so a
# small window is always the one-column shape.
FOLD_WIDTH = 940
# The facts column at a wide window: enough for two controls and their hint,
# narrow enough to leave the changelog the rest of the width.
SIDE_WIDTH = 360
# The reading area never collapses under an error sentence; the text inside
# scrolls instead.
CHANGELOG_MIN = 100
# An error is a sentence in the card. The full text stays in the log.
NOTE_CHARS = 300


class UpdateProgress(tk.Canvas):
    """A single honest bar: the bytes written, not an animation."""

    HEIGHT = 6

    def __init__(self, master, bg=None):
        bg = T.SURFACE if bg is None else bg
        super().__init__(master, height=self.HEIGHT, bg=bg, highlightthickness=0, bd=0)
        self.value = 0.0
        self.bind("<Configure>", lambda _event: self._draw())
        self._draw()

    def set(self, value):
        self.value = max(0.0, min(1.0, float(value or 0.0)))
        self._draw()

    def _draw(self):
        self.delete("all")
        width = max(1, self.winfo_width())
        T.rounded(self, 0, 0, width, self.HEIGHT - 1, 3, fill=T.SURFACE3, outline="")
        if self.value > 0:
            fill_width = max(3, (width - 1) * self.value)
            T.rounded(self, 0, 0, fill_width, self.HEIGHT - 1, 3, fill=T.ACCENT, outline="")


class UpdatesPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self._shown_changelog = None
        self._folded = None
        self._fit_job = None
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.updates.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx, pady=(pad, T.GAP_ROW))

        # The body owns the two shapes. Its cards are built once and moved
        # by `pack`, never rebuilt: a resize is a layout change, not a new
        # page, so the changelog keeps its scroll position.
        self.body = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(self.body, column=0, padx=gx)

        self.status_panel = T.Panel(self.body, pad=T.PAD_TIGHT)
        # The facts column has a width of its own at a wide window; packed
        # full-width in the folded shape, the same canvas stretches. Its
        # height is the content's, set by `_fit_cards`.
        self.status_panel._canvas.configure(width=SIDE_WIDTH - 2 * self.status_panel.pad)
        status = self.status_panel.body
        card_title(status, app.t("updates.status"))
        self.current_row = ReadingRow(status, app.t("updates.current"), "\u2014", cut=True)
        self.latest_row = ReadingRow(status, app.t("updates.latest"), "\u2014", cut=True)
        self.date_row = ReadingRow(status, app.t("updates.published"), "\u2014", cut=True)
        self.status_label = T.label(status, "", T.SMALL, fg=T.MUTED)
        self.status_label.pack(anchor="w", pady=(T.GAP_CONTROL, 0))
        self.progress = UpdateProgress(status, bg=T.SURFACE)
        self.action_button = T.Button(
            status,
            app.t("updates.check"),
            self._act,
            variant="primary",
            width=176,
            height=T.BUTTON_H,
            font_size=T.SMALL,
            bg=T.SURFACE,
        )
        self.action_button.pack(anchor="w", pady=(T.GAP_CARD, 0))
        self.doctor_button = T.Button(
            status,
            "Check my setup",
            self.open_doctor,
            variant="ghost",
            width=176,
            height=T.BUTTON_H_CARD,
            font_size=T.SMALL,
            bg=T.SURFACE,
        )
        self.doctor_button.pack(anchor="w", pady=(T.GAP_ROW, 0))
        # The wrap is the card's own width, set on the first real layout: a
        # fixed 390 px ran under the rounded border at a narrow window.
        self.note = T.label(
            status, "", T.SMALL, fg=T.DIM, wraplength=260, justify="left", anchor="w"
        )
        # The update policy sits under the facts it changes, not in a second
        # card: one column of two controls is simpler than two cards whose
        # hint can push the changelog past the page.
        tk.Frame(status, bg=T.EDGE, height=1).pack(fill="x", pady=(T.GAP_CARD, T.GAP_CONTROL))
        self.policy_label = T.label(
            status,
            "%s \u00b7 %s" % (app.t("updates.mode"), app.t("updates.mode." + app.updates.mode)),
            T.EYEBROW,
            weight="bold",
            fg=T.DIM,
        )
        self.policy_label.pack(anchor="w")
        buttons = tk.Frame(status, bg=T.SURFACE)
        buttons.pack(anchor="w", pady=(T.GAP_ROW, 0))
        self.mode_notify = T.Button(
            buttons,
            app.t("updates.mode.notify"),
            lambda: self._set_mode("notify"),
            variant="ghost",
            width=112,
            height=T.BUTTON_H_CARD,
            font_size=T.SMALL,
            bg=T.SURFACE,
        )
        self.mode_notify.pack(side="left")
        self.mode_stage = T.Button(
            buttons,
            app.t("updates.mode.stage"),
            lambda: self._set_mode("stage"),
            variant="ghost",
            width=154,
            height=T.BUTTON_H_CARD,
            font_size=T.SMALL,
            bg=T.SURFACE,
        )
        self.mode_stage.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.mode_hint = T.label(
            status,
            app.t("updates.mode.hint"),
            T.EYEBROW,
            fg=T.DIM,
            wraplength=260,
            justify="left",
            anchor="w",
        )
        self.mode_hint.pack(fill="x", pady=(T.GAP_ROW, 0))

        self.changes_panel = T.Panel(self.body, pad=T.PAD_TIGHT)
        changes = self.changes_panel.body
        heading = card_title(changes, app.t("updates.changes"))
        self.notes_link = T.Button(
            heading.master,
            app.t("updates.notes"),
            self._open_notes,
            variant="ghost",
            width=96,
            height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW,
            bg=T.SURFACE,
        )
        self.notes_link.pack(side="right")
        reading = tk.Frame(changes, bg=T.SURFACE)
        reading.pack(fill="both", expand=True)
        # One pixel of requested width and height: the card decides the size
        # and the Text only fills it. Its old 80x24 request was what pushed
        # the reading past the card's right edge.
        self.changelog = tk.Text(
            reading,
            width=1,
            height=1,
            bg=T.SURFACE,
            fg=T.MUTED,
            bd=0,
            relief="flat",
            highlightthickness=0,
            font=T.font(T.SMALL),
            padx=0,
            pady=0,
            wrap="word",
            insertbackground=T.BG,
            state="disabled",
            cursor="arrow",
            takefocus=0,
            selectbackground=T.SURFACE3,
            selectforeground=T.TEXT,
        )
        self.rail = T.ScrollRail(reading, self._scroll_text, width=10, bg=T.SURFACE)
        self.rail.pack(side="right", fill="y")
        self.changelog.configure(yscrollcommand=self.rail.set)
        self.changelog.pack(side="left", fill="both", expand=True, padx=(0, T.GAP_ROW))
        self.empty = EmptyState(
            reading, "refresh", app.t("updates.empty.title"),
            app.t("updates.empty.hint"), bg=T.SURFACE,
            action=app.t("updates.check"), command=self._act)

        self.status_panel.body.bind("<Configure>", self._schedule_fit, add="+")
        self.bind("<Configure>", self._resize, add="+")
        self.bind("<Destroy>", self._cancel_fit, add="+")
        # Until the first Configure the safe shape is the one column: it is
        # the one that cannot place a card past the page's right edge.
        self._layout(True)

    def open_doctor(self):
        """One read-only screen: saved state only, no network and no writes."""
        win = tk.Toplevel(self)
        win.title("Check my setup")
        win.configure(bg=T.STAGE)
        win.transient(self.winfo_toplevel())
        win.resizable(False, False)
        body = tk.Frame(win, bg=T.STAGE, padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(
            body,
            text="VANTA setup",
            bg=T.STAGE,
            fg=T.TEXT,
            font=T.font(T.TITLE, "bold"),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            body,
            text="Read-only. Nothing is changed.",
            bg=T.STAGE,
            fg=T.DIM,
            font=T.font(T.SMALL),
            anchor="w",
        ).pack(fill="x", pady=(2, 8))
        rows = rows_for_app(self.app)
        blocked = any(not row["ok"] and row["label"] != "New release" for row in rows)
        tk.Label(
            body,
            text=doctor_headline(rows),
            bg=T.STAGE,
            fg=T.ACCENT if blocked else T.TEXT,
            anchor="w",
            font=T.font(T.SMALL, "bold"),
        ).pack(fill="x", pady=(0, 10))
        for row in rows:
            line = tk.Frame(body, bg=T.STAGE)
            line.pack(fill="x", pady=3)
            tk.Label(
                line,
                text=row["label"],
                width=18,
                anchor="w",
                bg=T.STAGE,
                fg=T.MUTED,
                font=T.font(T.SMALL, "bold"),
            ).pack(side="left")
            tk.Label(
                line,
                text=row["value"],
                anchor="w",
                justify="left",
                wraplength=360,
                bg=T.STAGE,
                fg=T.TEXT if row["ok"] else T.ACCENT,
                font=T.font(T.SMALL),
            ).pack(side="left", fill="x", expand=True)
        actions = tk.Frame(body, bg=T.STAGE)
        actions.pack(fill="x", pady=(14, 0))
        copied = T.label(actions, "", T.EYEBROW, fg=T.DIM)
        copied.pack(side="left")

        def copy_report():
            win.clipboard_clear()
            win.clipboard_append(doctor_text(rows))
            copied.config(text="Report copied.")

        close = T.Button(
            actions,
            "Close",
            win.destroy,
            variant="primary",
            width=120,
            height=T.BUTTON_H_CARD,
            font_size=T.SMALL,
            bg=T.STAGE,
        )
        close.pack(side="right")
        copy_button = T.Button(
            actions,
            "Copy report",
            copy_report,
            variant="ghost",
            width=128,
            height=T.BUTTON_H_CARD,
            font_size=T.SMALL,
            bg=T.STAGE,
        )
        copy_button.pack(side="right", padx=(0, T.GAP_CONTROL))
        win.bind("<Escape>", lambda _event: win.destroy())
        close.focus_set()

    # ------------------------------------------------------------- layout
    def _resize(self, event):
        if event.widget is not self:
            return
        self._layout(event.width < FOLD_WIDTH)

    def _layout(self, folded):
        """Move the two cards between two columns and one.

        The wide shape is the facts column and a taller changelog; the folded
        shape stacks them and gives the reading the height that is left.
        Repacking moves the existing widgets, so a resize never rebuilds a
        card and never loses the changelog's scroll position.
        """
        if folded == self._folded:
            return
        self._folded = folded
        # `pack` here, not `grid`: both cards keep their own requested size
        # in the direction that is fixed, and the reading takes the rest.
        # Moving two packed cards is one call each and keeps every widget.
        for card in (self.status_panel, self.changes_panel):
            card.pack_forget()
        if folded:
            self.status_panel.pack(fill="x")
            self.changes_panel.pack(fill="both", expand=True, pady=(T.GAP_CARD, 0))
        else:
            self.status_panel.pack(side="left", anchor="n")
            self.changes_panel.pack(side="left", fill="both", expand=True, padx=(T.GAP_CARD, 0))
        self._schedule_fit()

    def _schedule_fit(self, _event=None):
        if self._fit_job is None:
            self._fit_job = self.after_idle(self._fit_cards)

    def _cancel_fit(self, _event=None):
        if self._fit_job is not None:
            try:
                self.after_cancel(self._fit_job)
            except tk.TclError:
                pass
            self._fit_job = None

    def _fit_cards(self):
        """Wrap the card's sentences and give the packed card its height.

        A packed `Panel` asks for one pixel until it is fitted, and a label
        with a fixed wrap can be wider than the panel that holds it. Both
        are settled here from the width the card really has. The width comes
        from the canvas, not the body: a card that is still one pixel high
        has not mapped its body yet.
        """
        self._fit_job = None
        if not self.winfo_exists():
            return
        width = self.status_panel._canvas.winfo_width() - 2 * self.status_panel.pad
        if width <= 1:
            # The page can be fitted before Tk has given it its first real
            # width. Try again on the next turn.
            self._fit_job = self.after(20, self._fit_cards)
            return
        for label in (self.note, self.mode_hint):
            if int(label.cget("wraplength")) != width:
                label.configure(wraplength=width)
        panel = self.status_panel
        panel.update_idletasks()
        wanted = panel.body.winfo_reqheight() + 2 * panel.pad
        if int(panel._canvas.cget("height")) != wanted:
            panel._canvas.configure(height=wanted)
        # The reading keeps a floor even before the window is tall enough to
        # show its whole card; the page clips at the bottom instead of
        # squeezing the text into its heading.
        canvas = self.changes_panel._canvas
        if int(canvas.cget("height")) < CHANGELOG_MIN:
            canvas.configure(height=CHANGELOG_MIN)

    # ------------------------------------------------------------- actions
    def _scroll_text(self, *args):
        self.changelog.yview(*args)

    def _set_mode(self, mode):
        self.app.set_update_mode(mode)
        self.render()

    def _act(self):
        state = self.app.updates.state
        if state.phase == "ready":
            # The handoff closes this window on success and paints the reason
            # on failure; rendering a destroyed page here would only raise.
            self.app.restart_app()
            return
        if state.phase == "available":
            self.app.updates.start_download()
        else:
            self.app.updates.start_check(force=True)
        self.render()

    def on_show(self):
        if self.app.updates.state.phase == "idle" and getattr(self.app, "_auto_update", False):
            self.app.updates.start_check(background=True)
        self.render()

    def apply_ui_mode(self):
        """Simple hides the setup check; advanced shows it."""
        advanced = getattr(self.app, "ui_mode", "simple") == "advanced"
        if advanced:
            if not self.doctor_button.winfo_manager():
                self.doctor_button.pack(anchor="w", pady=(T.GAP_ROW, 0),
                                        after=self.action_button)
        else:
            self.doctor_button.pack_forget()
        self._schedule_fit()

    def _open_notes(self, _event=None):
        state = self.app.updates.state
        url = state.check.release_url if state.check is not None else ""
        self.app.open_release(url)

    def _note(self, text, tone):
        """Show the card's sentence, or take its line out of the card."""
        if text:
            if not self.note.winfo_manager():
                self.note.pack(fill="x", pady=(7, 0), after=self.action_button)
            self.note.configure(text=text, fg=tone)
        else:
            if self.note.winfo_manager():
                self.note.pack_forget()

    def render(self):
        controller: UpdateController = self.app.updates
        state = controller.state
        self.current_row.set("v%s" % state.current)
        self.latest_row.set(state.latest or "\u2014")
        self.date_row.set((state.published or "\u2014")[:10])
        self.status_label.configure(text=self.app.t("updates.state." + state.phase))
        if state.phase in ("downloading", "ready"):
            if not self.progress.winfo_manager():
                self.progress.pack(fill="x", pady=(7, 0), after=self.status_label)
            self.progress.set(state.progress if state.phase == "downloading" else 1.0)
        elif self.progress.winfo_manager():
            self.progress.pack_forget()
        mode = controller.mode
        # Both controls stay readable and clickable: the chosen policy is in
        # the label, not in a greyed-out button that hides its own name.
        self.policy_label.configure(
            text="%s \u00b7 %s" % (self.app.t("updates.mode"), self.app.t("updates.mode." + mode))
        )
        self.mode_notify.set_enabled(True)
        self.mode_stage.set_enabled(True)
        action, enabled = self._action_for(state.phase)
        self.action_button.set_label(self.app.t(action))
        self.action_button.set_enabled(enabled)
        if state.phase == "error":
            error = (state.error or "").strip()
            if len(error) > NOTE_CHARS:
                error = error[:NOTE_CHARS].rstrip() + "\u2026"
            self._note(self.app.t("updates.error") + ": " + error, T.BAD)
        elif state.phase == "ready":
            self._note(self.app.t("updates.ready_note"), T.MUTED)
        elif state.phase == "downloading":
            self._note(self.app.t("updates.downloading_note"), T.MUTED)
        else:
            self._note("", T.DIM)
        self._schedule_fit()
        text = ""
        if state.check is not None and state.check.changelog:
            text = state.check.changelog
        elif state.phase == "ready":
            text = state.pending_changelog or self.app.t("updates.ready_note")
        has_notes = bool(text)
        # Release bodies are markdown. The reading area shows words, not
        # `##` marks and `**` stars, so the marks are dropped here; the raw
        # body stays untouched in the check, the cache and the log.
        if has_notes:
            text = plain_notes(text) or text
        else:
            text = ""
        if text != self._shown_changelog:
            self._shown_changelog = text
            self.changelog.configure(state="normal")
            self.changelog.delete("1.0", "end")
            self.changelog.insert("1.0", text)
            self.changelog.configure(state="disabled")
            self.changelog.yview_moveto(0.0)
        if has_notes:
            if self.empty.place_info():
                self.empty.place_forget()
        elif not self.empty.place_info():
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
            self.empty.lift()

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
