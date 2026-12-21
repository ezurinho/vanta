"""The engine's own words, newest at the bottom."""
from __future__ import annotations

import tkinter as tk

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
        # The console scrolls with the roster's rail: a thin copper thumb on
        # the page's stage, not the square native trough Tk draws inside the
        # card. It is one pixel wide, and hidden, while the session fits.
        self.rail = T.ScrollRail(wrap, self._scroll_text, width=10,
                                  bg=T.STAGE)
        self.rail.pack(side="right", fill="y")
        panel = T.Panel(wrap, pad=2)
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
