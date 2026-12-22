"""The engine's own words, newest at the bottom."""
from __future__ import annotations

import tkinter as tk

from ...core.logview import filter_text
from .. import theme as T
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
)


class LogsPage(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        self._filter_active = False
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self.header = PageHeader(self, app.t("page.logs.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        T.Button(self.header.right, app.t("logs.clear"), app.clear_log,
                 variant="quiet", width=84, height=T.BUTTON_H,
                 font_size=T.SMALL, icon_name="trash").pack(side="right")
        T.Button(self.header.right, app.t("logs.open_folder"), app.open_logs,
                 variant="ghost", width=108, height=T.BUTTON_H,
                 icon_name="folder",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))
        # 0.7.1: one click puts the visible console on the clipboard so a
        # problem can be pasted into a report without selecting lines.
        T.Button(self.header.right, app.t("logs.copy"), app.copy_log,
                 variant="ghost", width=88, height=T.BUTTON_H,
                 icon_name="copy",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))
        # 0.7.2: save the visible console as a timestamped text file in the
        # logs folder, so a report can attach the exact lines the page shows.
        T.Button(self.header.right, app.t("logs.save"), app.save_log,
                 variant="ghost", width=92, height=T.BUTTON_H,
                 icon_name="disk",
                 font_size=T.SMALL).pack(side="right", padx=(0, T.GAP_CONTROL))

        wrap = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(wrap, padx=gx)
        # 0.7.9: the console filter. A session can hold thousands of lines;
        # typing a word collapses every line that does not contain all the
        # words. It only hides rows in the panel: the widget keeps the whole
        # session, so copy and save still write every line.
        self.bar = tk.Frame(wrap, bg=T.STAGE)
        self.bar.pack(fill="x", padx=(0, T.GAP_ROW), pady=(0, T.GAP_CONTROL))
        self.filter_label = T.label(self.bar, app.t("logs.filter.label"),
                                    size=T.EYEBROW, weight="bold", fg=T.DIM,
                                    bg=T.STAGE)
        self.filter_label.pack(side="left")
        self.filter_clear = T.Button(
            self.bar, app.t("logs.filter.clear"), self.clear_filter,
            variant="quiet", width=56, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.STAGE)
        self.filter_clear.pack(side="right")
        self.filter_count = T.label(self.bar, "", size=T.EYEBROW, fg=T.MUTED,
                                    bg=T.STAGE, anchor="e")
        self.filter_count.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.filter_field = tk.Frame(self.bar, bg=T.SURFACE, highlightthickness=1,
                                     highlightbackground=T.EDGE,
                                     highlightcolor=T.ACCENT)
        self.filter_field.pack(side="left", fill="x", expand=True,
                               padx=(T.GAP_CONTROL, T.GAP_CONTROL))
        self.filter_var = tk.StringVar(value="")
        self.filter_entry = tk.Entry(
            self.filter_field, textvariable=self.filter_var, bg=T.SURFACE,
            fg=T.TEXT, insertbackground=T.ACCENT,
            selectbackground=T.SURFACE3, selectforeground=T.TEXT,
            relief="flat", bd=0, highlightthickness=0, font=T.font(T.SMALL),
            exportselection=False)
        self.filter_entry.pack(fill="x", expand=True, padx=T.GAP_CONTROL, pady=4)
        self.filter_field.bind("<Button-1>",
                               lambda _e: self.filter_entry.focus_set())
        self.filter_entry.bind("<KeyRelease>", self.apply_filter)
        self.filter_entry.bind("<Return>", self.apply_filter)
        self.filter_entry.bind("<Escape>", self.clear_filter)
        self.filter_entry.bind(
            "<FocusIn>",
            lambda _e: self.filter_field.configure(highlightbackground=T.ACCENT),
            add="+")
        self.filter_entry.bind(
            "<FocusOut>",
            lambda _e: self.filter_field.configure(highlightbackground=T.EDGE),
            add="+")

        body = tk.Frame(wrap, bg=T.STAGE)
        body.pack(fill="both", expand=True)
        # The console scrolls with the roster's rail: a thin copper thumb on
        # the page's stage, not the square native trough Tk draws inside the
        # card. It is one pixel wide, and hidden, while the session fits.
        self.rail = T.ScrollRail(body, self._scroll_text, width=10,
                                 bg=T.STAGE)
        self.rail.pack(side="right", fill="y")
        panel = T.Panel(body, pad=2)
        panel.pack(side="left", fill="both", expand=True, padx=(0, T.GAP_ROW))
        self.text = tk.Text(panel.body, bg=T.SURFACE, fg=T.MUTED, bd=0, relief="flat",
                            highlightthickness=0, font=T.font(T.BODY, face=T.MONO), padx=T.PAD_TIGHT, pady=T.PAD_TIGHT,
                            wrap="word", insertbackground=T.BG, state="disabled",
                            selectbackground=T.SURFACE3,
                            selectforeground=T.TEXT,
                            yscrollcommand=self.rail.set)
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("ok", foreground=T.OK)
        self.text.tag_configure("err", foreground=T.BAD)
        self.text.tag_configure("dim", foreground=T.DIM)
        self.text.tag_configure("txt", foreground=T.MUTED)
        # Rows that do not match the filter collapse; the text stays in the
        # widget so copy and save never lose a line.
        self.text.tag_configure("hidden", elide=True)
        self.empty = EmptyState(
            panel.body, "logs", app.t("empty.logs.title"),
            app.t("empty.logs.hint"), bg=T.SURFACE)
        self.placeholder()

    def placeholder(self):
        """The page says what it will hold until the engine writes its first line.

        The console is a page like the others while it is empty: the shared
        block, centred, instead of one dim line at the top of a hole. It is
        never a log line, and `Clear` puts it back.
        """
        if not self.empty.place_info():
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        self.empty.lift()

    def hide_empty(self):
        """The first real line takes the empty block away."""
        if self.empty.place_info():
            self.empty.place_forget()

    def _scroll_text(self, *args):
        """The rail's thumb and track drive the console's own view."""
        self.text.yview(*args)

    def follows(self):
        """True when the console should scroll to the engine's newest line.

        A console off the page, or in a window that is not on screen, has
        no reader up it, so its tail keeps up. On the page the reader
        keeps their line unless it is already at the end: Tk holds a
        scrolled-up view across the append and the trim.
        """
        return (self.app.current_page != "logs"
                or not self.text.winfo_ismapped()
                or self.text.yview()[1] >= 0.999)

    def apply_filter(self, _event=None):
        """Hide the console lines that do not contain every word typed.

        The count beside the field names what the filter keeps (`3 of 120
        lines`) or says `no lines match`; an empty field shows every line and
        keeps the count silent. The view lands on the first match while the
        filter runs and returns to the tail when it is cleared.
        """
        text = self.text.get("1.0", "end-1c").rstrip("\n")
        result = filter_text(text, self.filter_var.get())
        self.text.tag_remove("hidden", "1.0", "end")
        for first, last in result["hidden"]:
            self.text.tag_add("hidden", "%d.0" % first, "%d.0" % (last + 1))
        self._filter_active = bool(result["active"])
        if not self._filter_active:
            self.filter_count.configure(text="", fg=T.MUTED)
        elif not result["lines"]:
            self.filter_count.configure(text=self.app.t("logs.filter.none"),
                                        fg=T.BAD)
        else:
            self.filter_count.configure(
                text=self.app.t("logs.filter.count",
                                matched=len(result["lines"]),
                                total=result["total"]),
                fg=T.MUTED)
        if self._filter_active and result["lines"]:
            self.text.see("%d.0" % result["lines"][0])
        elif not self._filter_active:
            self.text.yview_moveto(1.0)
        self.rail.set(*self.text.yview())
        return result

    def clear_filter(self, _event=None):
        """Esc or the clear button: empty the field and show every line again."""
        if self.filter_var.get():
            self.filter_var.set("")
            self.apply_filter()
        self.filter_entry.focus_set()
        return "break"

    def reset_filter(self):
        """Clear resets the field with the console so the next session is whole."""
        self.filter_var.set("")
        self.apply_filter()
