"""The app's frame: the rail, the header, the page host, the palette and the rule under the title."""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass

from .. import APP_NAME, __version__
from ..core.modes import MODES
from . import mark as markart
from . import theme as T
from .ui_tokens import (
    GUTTER_X,
    NAV,
    NAV_SPLIT,
    fit,
)


class PageHeader(tk.Frame):
    """The one line a page opens with: its sentence and its controls.

    Every page but the Home, whose own hero already is one, opens with this
    block, so the first row of every page starts on the same line at the
    same margin.

    The block keeps one height whether its right side carries a sentence,
    a pill or a 30 px button. The sentence is a caption, so the band is the
    caption's own line height; at 100% that is the old 32 px, and a scaled
    display grows it instead of cutting the sentence's descenders. A header
    that grew with its controls moved the first card of the page down by up
    to twelve pixels and left the title's copy a few pixels above the
    buttons beside it.
    """

    HEIGHT = 32
    # The body's first line is the header's second contract. It lives here,
    # with the height, so a new page cannot pick its own gap: a page that
    # starts its cards four pixels higher is a page whose header does not
    # line up with the rest.
    BODY_TOP = T.GAP_ROW

    def __init__(self, master, sub):
        super().__init__(master, bg=T.STAGE, height=self.HEIGHT)
        self.columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        left = tk.Frame(self, bg=T.STAGE)
        left.grid(row=0, column=0, sticky="w")
        self.sub = T.label(left, sub, size=T.SMALL, fg=T.MUTED)
        self.sub.pack(anchor="w")
        # The band follows the caption's line, never the other way around: a
        # fixed 32 px cut the sentence at 150%, and a page's body starts
        # after the band it really has.
        self.configure(height=max(self.HEIGHT,
                                  self.sub.winfo_reqheight() + 2))
        self.grid_propagate(False)
        # The controls sit on the sentence's own line, so a pill or a button
        # never pushes it down.
        self.right = tk.Frame(self, bg=T.STAGE)
        self.right.grid(row=0, column=1, sticky="e")
        # A long page sentence wraps beside the page's own controls: at a
        # scaled display the sentence is wider than the column, and a page
        # that asks for that width is a page that pushes past the window.
        self._sub_job = None
        self.bind("<Configure>", self._fit_sub, add="+")
        self.right.bind("<Configure>", self._fit_sub, add="+")
        self.bind("<Destroy>", self._cancel_sub, add="+")

    def _fit_sub(self, _event=None):
        """Give the sentence the room the controls leave, never more."""
        if self._sub_job is not None:
            return
        self._sub_job = self.after_idle(self._settle_sub)

    def _cancel_sub(self, _event=None):
        """Drop the idle callback before Tk tears the widget down."""
        if self._sub_job is not None:
            try:
                self.after_cancel(self._sub_job)
            except tk.TclError:
                pass
            self._sub_job = None

    def _settle_sub(self):
        self._sub_job = None
        if not self.winfo_exists():
            return
        width = self.winfo_width()
        if width <= 1:
            return
        room = max(160, width - self.right.winfo_reqwidth() - 8)
        if int(self.sub.cget("wraplength")) != room:
            self.sub.configure(wraplength=room)
        height = max(self.HEIGHT, self.sub.winfo_reqheight() + 2)
        if int(self.cget("height")) != height:
            self.configure(height=height)

    @classmethod
    def body_grid(cls, widget, *, row=1, column=0, columnspan=1,
                   sticky="nsew", padx=0, bottom=T.PAD_PAGE):
        """Put the first content line under the header with one gap.

        The body used to be the header's private arithmetic, copied as
        `pady=(T.GAP_ROW, ...)` into every page. A page now hands its first
        block here, so the gap has one owner and a new page cannot start a
        row four pixels off.
        """
        widget.grid(row=row, column=column, columnspan=columnspan,
                    sticky=sticky, padx=padx, pady=(cls.BODY_TOP, bottom))
        return widget


class EmptyState(tk.Frame):
    """What a page says before it has anything to show.

    A blank rectangle reads as a page that failed to load, and a bare sentence
    in the middle of it does not say what to do next. Every page uses this
    block: an icon, a title, one sentence and, when there is one, the control
    that starts the thing the page is waiting for. The pages with a list use
    it; a page whose empty state is a hint over a panel keeps its own.
    """

    def __init__(self, master, icon_name, title, hint, *, bg=None,
                 tone=None, action="", command=None, pad=T.PAD_CARD):
        bg = T.STAGE if bg is None else bg
        tone = T.MUTED if tone is None else tone
        super().__init__(master, bg=bg)
        row = tk.Frame(self, bg=bg)
        # A panel can give the empty state more room than its content asks
        # for: the block then sits in the middle of that room instead of
        # leaving a blank half under it.
        row.pack(anchor="center", expand=True, padx=pad, pady=pad)
        mark = tk.Canvas(row, width=34, height=34, bg=bg, highlightthickness=0,
                         bd=0)
        mark.pack(side="left", padx=(0, 12))
        T.rounded(mark, 1, 1, 33, 33, 10, fill=T.SURFACE2, outline=T.LINE_SOFT)
        T.icon(mark, icon_name, 17, 17, size=17, color=tone, width=1.6)
        words = tk.Frame(row, bg=bg)
        words.pack(side="left", fill="x")
        self.title = T.label(words, title, size=T.BODY, weight="bold",
                             fg=T.TEXT, bg=bg)
        self.title.pack(anchor="w")
        # 380, not 440: the profile's coach column leaves the hint 398 px at
        # the 1120 minimum, and a wider wrap cut the sentence at its edge.
        self.hint = T.label(words, hint, size=T.SMALL, fg=T.MUTED, bg=bg,
                            wraplength=380)
        self.hint.pack(anchor="w", pady=(2, 0))
        self.button = None
        if command is not None and action:
            self.button = T.Button(words, action, command, variant="ghost",
                                   width=136, height=T.BUTTON_H_CARD,
                                   font_size=T.SMALL, bg=bg)
            self.button.pack(anchor="w", pady=(9, 0))
        self.words = words
        self._hint_shown = True
        words.bind("<Configure>", self._fit_words, add="+")

    def _fit_words(self, event):
        """The empty block wraps its title and drops its hint when scaled.

        At 150% the coach's empty block is 153 px high: a one-line title
        was wider than its column and the hint below it was cut. The title
        takes the words' room; the hint is the block's secondary sentence.
        """
        if event.width <= 1:
            return
        T.rewrap(self.title, event.width, 160)
        want = not T.is_scaled(self)
        if want == self._hint_shown:
            return
        self._hint_shown = want
        if want:
            if self.button is not None:
                self.hint.pack(anchor="w", pady=(2, 0), before=self.button)
            else:
                self.hint.pack(anchor="w", pady=(2, 0))
        else:
            self.hint.pack_forget()


class LinkRow(tk.Canvas):
    """A quiet rail link: an icon, two words, hover and the keyboard.

    It is a canvas, not a label, so it takes the same focus ring as every
    other control the app draws, and Space runs it the way a click does.
    """

    W, H = 206, 24

    def __init__(self, master, icon_name, text, command, *, bg=None):
        bg = T.RAIL if bg is None else bg
        super().__init__(master, width=self.W, height=self.H, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.text = text
        self.command = command
        self.bg = bg
        self._hover = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        T.focusable(self, self._click, self._draw, radius=7, inset=1.0)
        self._draw()

    def _click(self, _event=None):
        self.command()

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        w = max(self.W, self.winfo_width() or self.W)
        h = self.H
        tone = T.MUTED if self._hover else T.DIM
        if self._hover:
            T.rounded(self, 1, 1, w - 1, h - 1, 7,
                      fill=T.mix(self.bg, T.SURFACE2, 0.65), outline="")
        T.icon(self, self.icon_name, 9, h / 2, size=13, color=tone, width=1.4)
        self.create_text(26, h / 2, text=fit(self.text, w - 30, T.SMALL),
                         anchor="w", fill=tone, font=T.font(T.SMALL))
        T.draw_ring(self, w, h, 7, 1.0)


class CommandPill(tk.Canvas):
    def __init__(self, master, command, text):
        super().__init__(master, width=170, height=30, bg=T.STAGE,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.text = text
        self._hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", lambda e: command())
        T.focusable(self, command, self._draw, radius=9)
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._draw()

    def _leave(self, _):
        self._hover = False
        self._draw()

    def _draw(self):
        self.delete("all")
        fill = T.SURFACE2 if self._hover else T.SURFACE
        # The pill is sized from its words: at 150% a literal keycap would
        # sit on top of the label and a literal height would clip both.
        label = T.font(T.BODY)
        key_font = T.font(T.EYEBROW, face=T.MONO)
        height = max(30, label.metrics("linespace") + 12)
        key_w = key_font.measure("Ctrl K") + 20
        width = max(170, 30 + label.measure(self.text) + 12 + key_w + 8)
        self.configure(width=width, height=height)
        mid = height / 2 + 0.5
        T.rounded(self, 0.5, 0.5, width - 0.5, height - 0.5, 9, fill=fill,
                  outline=T.CONTROL)
        T.icon(self, "search", 17, mid, size=14, color=T.MUTED, width=1.5)
        self.create_text(30, mid, text=self.text, anchor="w", fill=T.MUTED,
                         font=label)
        # A keycap is an inset step of the pill, not a hole to the page:
        # mixed from the surface, it stays a key when the room changes.
        x2 = width - 7
        T.rounded(self, x2 - key_w, mid - 8, x2, mid + 8, 5,
                  fill=T.mix(T.SURFACE, T.BG, 0.55), outline=T.LINE)
        self.create_text(x2 - key_w / 2, mid, text="Ctrl K", fill=T.DIM,
                         font=key_font)
        T.draw_ring(self, width, height, 9)


RAIL_W = 224   # the rail: the brand, the tagline and the cells budget it


class CommandPalette(tk.Frame):
    """A real Ctrl+K: every page, the session, and every mode by name."""

    def __init__(self, app):
        # Over the page, not over the rail: the sheet centres on the
        # content it covers, and the rail stays as the way out.
        host = app.content
        # Square on purpose: Tk cannot make a widget's corners transparent,
        # and a rounded sheet left dark notches over the Home backdrop.
        super().__init__(host, bg=T.SURFACE, highlightthickness=1,
                         highlightbackground=T.EDGE)
        self.app = app
        # Tk cannot dim a widget, so the page goes behind an opaque
        # scrim instead of staying lit under the sheet; a click on it
        # closes the palette like a tap on the page behind a modal.
        # The stage's own floor, not a hole under it: a darker scrim read
        # as "the page did not paint", and BG drew a hard edge against the
        # header. STAGE makes the window one surface behind the sheet.
        self.scrim = tk.Frame(host, bg=T.STAGE)
        self.scrim.bind("<Button-1>", lambda e: self._escape())
        self.commands = []
        self.matches = []
        self.selected = 0
        # The first match the eight rows show; the selection scrolls it.
        self._offset = 0

        # The sheet catches the cards' light along its top edge.
        tk.Frame(self, bg=T.mix(T.EDGE, T.TEXT, 0.10), height=1).pack(fill="x")
        head = tk.Frame(self, bg=T.SURFACE, height=52)
        head.pack(fill="x")
        head.pack_propagate(False)
        search = tk.Canvas(head, width=18, height=18, bg=T.SURFACE,
                           highlightthickness=0)
        search.pack(side="left", padx=(18, 0))
        T.icon(search, "search", 9, 9, size=15, color=T.MUTED)
        self.entry = tk.Entry(head, bg=T.SURFACE, fg=T.TEXT,
                              insertbackground=T.ACCENT,
                              selectbackground=T.SURFACE3,
                              selectforeground=T.TEXT,
                              relief="flat", bd=0, highlightthickness=0,
                              font=T.font(T.LABEL))
        # How much of the list the eight rows are showing: the palette
        # holds more commands than eight, and the count is the only
        # sign that the list continues past the last row.
        self.count = tk.Label(head, text="", bg=T.SURFACE, fg=T.DIM,
                              font=T.font(T.EYEBROW, face=T.MONO),
                              anchor="e")
        self.count.pack(side="right", padx=(12, 16))
        self.entry.pack(side="left", fill="both", expand=True, padx=(10, 14), pady=12)
        self.entry.bind("<KeyRelease>", self._refresh)
        self._bind_keys(self.entry)
        T.divider(self).pack(fill="x")

        self.list = tk.Frame(self, bg=T.SURFACE)
        self.list.pack(fill="both", expand=True, pady=6)
        self.list.grid_columnconfigure(0, weight=1)
        self.empty = tk.Label(self.list, text=app.t("palette.empty"),
                              bg=T.SURFACE, fg=T.DIM, font=T.font(T.BODY),
                              anchor="w")
        # Eight rows, built once: a refresh rewrites them in place. Rebuilding
        # them on every keystroke and every arrow was the palette's visible
        # churn, and the widgets it threw away were garbage milliseconds later.
        self.rows = [self._make_row(index) for index in range(8)]
        self._bind_keys(self)
        self._bind_keys(self.list)
        self.hint = tk.Label(self, text=app.t("palette.hint"),
                             bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW),
                             anchor="w")
        self.hint.pack(fill="x", padx=16, pady=(0, 10))

    def build_commands(self):
        app = self.app
        self._query = None

        def open_page(key):
            return "%s %s" % (app.t("palette.open"),
                              app.t("page.%s.title" % key))

        commands = [
            (app.t("palette.start"), app.t("palette.cat.session"), app.start),
            (app.t("palette.stop"), app.t("palette.cat.session"), app.stop),
        ]
        # The pages come from the rail's own registry. The hand-written list
        # this replaces was missing Updates, and the next page would drift the
        # same way: one list, two surfaces.
        commands.extend(
            (open_page(key), app.t("palette.cat.page"),
             lambda k=key: app.show_page(k))
            for key, _icon in NAV
        )
        commands.extend([
            (app.t("palette.autopick_on"), app.t("palette.cat.brawler"),
             lambda: app.set_autopick(True)),
            (app.t("palette.autopick_off"), app.t("palette.cat.brawler"),
             lambda: app.set_autopick(False)),
            (app.t("palette.logs_folder"), app.t("palette.cat.action"),
             app.open_logs),
            (app.t("palette.data_folder"), app.t("palette.cat.action"),
             app.open_data),
            (app.t("palette.reload"), app.t("palette.cat.action"),
             app.reload_playstyles),
            (app.t("palette.check_updates"), app.t("palette.cat.action"),
             app.start_update_check),
            (app.t("palette.repo"), app.t("palette.cat.action"), app.open_repo),
        ])
        for mode in MODES.values():
            commands.append(("%s %s" % (app.t("palette.play"), mode.name),
                             app.t("palette.cat.mode"),
                             lambda m=mode.id: app.set_mode(m)))
        self.commands = commands
        return commands

    def _escape(self, _event=None):
        self.app.close_palette()
        return "break"

    def _bind_keys(self, widget):
        """The palette's keys, on every part of it a click can land on.

        A binding on the entry alone dies the moment focus leaves it: a click
        on a row, or the window taking focus back, left the arrows and Esc
        doing nothing until the entry was clicked again.
        """
        widget.bind("<Return>", self._run_selected)
        widget.bind("<Up>", lambda e: self._move(-1))
        widget.bind("<Down>", lambda e: self._move(1))
        widget.bind("<Tab>", lambda e: self._move(1))
        widget.bind("<Shift-Tab>", lambda e: self._move(-1))
        # The list holds 38 commands in eight rows: page and end keys
        # reach the rest without walking every row one at a time.
        widget.bind("<Prior>", lambda e: self._page(-1))
        widget.bind("<Next>", lambda e: self._page(1))
        # Ctrl, not Home alone: Home and End belong to the search text
        # while the entry has focus, so they move its cursor as usual.
        widget.bind("<Control-Home>", lambda e: self._move_to(0))
        widget.bind("<Control-End>",
                    lambda e: self._move_to(len(self.matches) - 1))
        widget.bind("<Escape>", self._escape)
        return widget

    def open(self):
        self.build_commands()
        self.entry.delete(0, "end")
        self._query = None
        self.selected = 0          # the first row, not last time's row
        self._offset = 0
        self._refresh()
        self.scrim.place(x=0, y=0, relwidth=1, relheight=1)
        self.scrim.lift()
        self.place(relx=0.5, rely=0.10, anchor="n", width=560, height=410)
        self.lift()
        self.entry.focus_set()
        self.app.palette_open = True

    def close(self):
        self.place_forget()
        self.scrim.place_forget()
        self.app.palette_open = False
        self.app.focus_set()

    def _matches(self):
        query = self.entry.get().strip().lower()
        return [c for c in self.commands if query in c[0].lower()
                or query in c[1].lower()]

    def _make_row(self, index):
        """One row, built once: a refresh only rewrites its labels."""
        row = tk.Frame(self.list, bg=T.SURFACE, height=36, cursor="hand2")
        row.grid(row=index, column=0, sticky="ew", padx=8, pady=1)
        # The children pack inside the row, so pack_propagate is the switch
        # that keeps the 36 px height; grid_propagate silently did nothing.
        row.pack_propagate(False)
        bar = tk.Frame(row, bg=T.ACCENT, width=2)
        text = tk.Label(row, text="", bg=T.SURFACE, fg=T.TEXT,
                        font=T.font(T.BODY), anchor="w")
        text.pack(side="left", padx=(12, 0))
        tag = tk.Label(row, text="", bg=T.SURFACE, fg=T.DIM,
                       font=T.font(T.EYEBROW, face=T.MONO), anchor="e")
        tag.pack(side="right", padx=12)
        # The accent bar is what the eye reads as selected: a click on it
        # must run the row, not land on a dead 2 px edge.
        for widget in (row, bar, text, tag):
            widget.bind("<Button-1>",
                         lambda e, i=index: self._run_at(self._offset + i))
            widget.bind("<Enter>", lambda e, i=index: self._hover(i, True))
            widget.bind("<Leave>", lambda e, i=index: self._hover(i, False))
            self._bind_keys(widget)
        return row, bar, text, tag

    def _hover(self, index, on):
        """A faint accent tint under the pointer; the selection wins."""
        absolute = self._offset + index
        if absolute >= len(self.matches) or absolute == self.selected:
            return
        row, _bar, text, tag = self.rows[index]
        bg = T.mix(T.SURFACE, T.ACCENT, 0.07) if on else T.SURFACE
        for widget in (row, text, tag):
            widget.configure(bg=bg)

    def _refresh(self, _event=None):
        query = self.entry.get().strip().lower()
        if query != getattr(self, "_query", None):
            self._query = query
            self.selected = 0
            self._offset = 0
        matches = self.matches = self._matches()
        if not matches:
            # Not a command: a row here would be selectable, and Enter would
            # close the palette having run nothing at all.
            self.selected = 0
            self._offset = 0
            self.count.configure(text="")
            for row, _bar, _text, _tag in self.rows:
                row.grid_remove()
            self.empty.grid(row=0, column=0, sticky="ew", padx=20, pady=12)
            return
        self.empty.grid_remove()
        shown = min(len(matches), len(self.rows))
        # The selection scrolls the eight rows instead of wrapping inside
        # them: walking down past the last visible command used to jump
        # back to the first and leave the rest of the sheet unreachable.
        if self.selected < self._offset:
            self._offset = self.selected
        elif self.selected >= self._offset + shown:
            self._offset = self.selected - shown + 1
        self._offset = max(0, min(self._offset, len(matches) - shown))
        visible = matches[self._offset:self._offset + shown]
        for index, (row, bar, text, tag) in enumerate(self.rows):
            if index >= len(visible):
                row.grid_remove()
                continue
            row.grid()
            label, hint, _run = visible[index]
            selected = self._offset + index == self.selected
            bg = T.SURFACE2 if selected else T.SURFACE
            row.configure(bg=bg)
            text.configure(text=label, bg=bg)
            tag.configure(text=hint, bg=bg)
            if selected:
                bar.pack(side="left", fill="y", before=text)
            else:
                bar.pack_forget()
        count = ""
        if len(matches) > len(self.rows):
            count = self.app.t("palette.range",
                               first=self._offset + 1,
                               last=self._offset + len(visible),
                               total=len(matches))
        self.count.configure(text=count)

    def _run_at(self, index):
        if 0 <= index < len(self.matches):
            self._run(self.matches[index][2])

    def _move(self, step):
        count = len(self.matches)
        if count:
            self.selected = (self.selected + step) % count
        self._refresh()
        return "break"

    def _page(self, step):
        """One screenful, not one row: eight rows at a time."""
        if self.matches:
            self._move_to(self.selected + step * len(self.rows))
        return "break"

    def _move_to(self, index):
        """Reach a row directly, clamped to the matches on screen."""
        if self.matches:
            self.selected = max(0, min(index, len(self.matches) - 1))
            self._refresh()
        return "break"

    def _run_selected(self, _event=None):
        self._run_at(self.selected)
        return "break"

    def _run(self, run):
        self.close()
        run()


class TitleRule(tk.Canvas):
    """The short copper rule under the page's title, sized to it."""

    def __init__(self, master, app):
        super().__init__(master, width=1, height=2, bg=T.STAGE,
                         highlightthickness=0, bd=0)
        self.app = app
        self._width = 1.0
        self._draw()

    def set_target(self, width):
        """Set the rule to the title's width, with no motion.

        A 2 px rule that animated its own width read as a loading bar
        parked under the title; a rule is a rule, so it appears at its
        length instead of growing into it.
        """
        self._width = max(1.0, float(width))
        self.configure(width=int(self._width))
        self._draw()

    def _draw(self):
        self.delete("all")
        width = int(max(1, self._width))
        steps = 14
        for i in range(steps):
            t = i / float(steps - 1)
            x0 = width * i / steps
            x1 = width * (i + 1) / steps + 0.6
            self.create_line(x0, 1.5, x1, 1.5,
                             fill=T.mix(T.ACCENT, T.mix(T.BG, T.ACCENT, 0.55), t),
                             width=2)


@dataclass
class Shell:
    """The handles the app takes on after `build_shell` built the rail."""

    nav: dict
    page_icons: dict
    rail_state: tk.Label
    rail_dot: tk.Canvas
    title_lbl: tk.Label
    title_rule: TitleRule
    page_icon: tk.Canvas
    status_pill: T.Pill
    update_pill: T.Pill
    mode_switch: T.Segmented
    rail_play_label: tk.Widget
    rail_divider: tk.Widget | None
    rail_system_label: tk.Widget | None
    content: tk.Frame
    rail: tk.Frame
    narrow: bool = False


def build_shell(app):
    """Build the rail, the header and the page host once.

    Called right after the window exists. The widgets do the drawing;
    this only hands the app its handle on each piece (nav, titles,
    status pill, content), so the app keeps owning the state.
    """
    app.grid_columnconfigure(1, weight=1)
    app.grid_rowconfigure(0, weight=1)

    rail = tk.Frame(app, bg=T.RAIL, width=RAIL_W)
    rail.grid(row=0, column=0, sticky="ns")
    rail.grid_propagate(False)
    rail.pack_propagate(False)   # its children are packed: keep 238 px
    # The rail, the header and the cards share one edge strength.
    tk.Frame(app, bg=T.EDGE, width=1).grid(row=0, column=0, sticky="nse")

    brand = tk.Frame(rail, bg=T.RAIL)
    brand.pack(fill="x", padx=18, pady=(22, 18))
    mark = tk.Canvas(brand, width=40, height=40, bg=T.RAIL, highlightthickness=0)
    mark.pack(side="left")
    T.rounded(mark, 1, 1, 39, 39, 10, fill=T.ACCENT_TINT,
              outline=T.CONTROL)
    markart.draw(mark, 26, 7, 7, color=markart.GOLD)
    names = tk.Frame(brand, bg=T.RAIL)
    names.pack(side="left", padx=(10, 0))
    tk.Label(names, text=APP_NAME, bg=T.RAIL, fg=T.TEXT,
             font=T.font(T.TITLE, "bold"), anchor="w").pack(anchor="w")
    # The rail is a fixed 238 px, so at 150% the tagline is shortened
    # instead of clipped mid-word by the rail's edge.
    tagline = tk.Label(names, text=fit("Brawl Stars \u00b7 farm", RAIL_W - 86,
                                     T.SMALL), bg=T.RAIL, fg=T.DIM,
                         font=T.font(T.SMALL), anchor="w")
    tagline.pack(anchor="w")

    nav = {}
    page_icons = dict(NAV)
    # Two named groups instead of one long undifferentiated list: the rail
    # now says which pages play the bot and which pages record it.
    play_label = T.label(rail, app.t("rail.play"), size=T.EYEBROW,
                         weight="bold", fg=T.DIM, bg=T.RAIL)
    play_label.pack(anchor="w", padx=22, pady=(0, 8))
    divider = None
    system_label = None
    for index, (key, icon_name) in enumerate(NAV):
        label_text = app.t("nav." + key)
        if index == NAV_SPLIT:
            divider = T.divider(rail)
            divider.pack(fill="x", padx=20, pady=(16, 10))
            system_label = T.label(rail, app.t("rail.system"), size=T.EYEBROW,
                                   weight="bold", fg=T.DIM, bg=T.RAIL)
            system_label.pack(anchor="w", padx=22, pady=(0, 8))
        badge = str(len(MODES)) if key == "queue" else ""
        item = T.NavItem(rail, icon_name, label_text,
                         lambda k=key: app.show_page(k), badge=badge,
                         quiet=index >= NAV_SPLIT,
                         animate=app.animations)
        item.pack(fill="x", padx=10, pady=2)
        nav[key] = item

    bottom = tk.Frame(rail, bg=T.RAIL)
    bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 16))
    # A quiet version footer, no second mark: the brand already carries
    # the ghost 200 px above, so the foot is the version and whether
    # this is the local build, never a third copy of the session state.
    rail_fill = T.RAISED
    card = T.Panel(bottom, fill=rail_fill, border=None,
                   radius=T.RADIUS_INSET, pad=T.PAD_TIGHT, bg=T.RAIL,
                   height=58)
    card.pack(fill="x")
    inner = card.body
    copy = tk.Frame(inner, bg=rail_fill)
    copy.pack(side="left")
    tk.Label(copy, text="%s v%s" % (APP_NAME, __version__), bg=rail_fill,
             fg=T.TEXT, font=T.font(T.SMALL, "bold"), anchor="w").pack(anchor="w")
    rail_state = tk.Label(copy, text=app.t("rail.local"), bg=rail_fill, fg=T.MUTED,
                               font=T.font(T.EYEBROW), anchor="w")
    rail_state.pack(anchor="w")
    tk.Label(copy, text="made by ezur", bg=rail_fill, fg=T.MUTED,
             font=T.font(T.EYEBROW), anchor="w").pack(anchor="w")
    rail_dot = tk.Canvas(inner, width=12, height=12, bg=rail_fill,
                              highlightthickness=0)
    rail_dot.pack(side="right")
    rail_dot.create_oval(3, 3, 9, 9, fill=T.MUTED, outline="",
                              tags="dot")
    # The foot takes the height of its two lines, not a literal 58: at
    # 150% a fixed card cut the state off. Fitted once its labels exist.
    card.fit()

    source_row = LinkRow(bottom, "code", app.t("rail.source"),
                         app.open_repo)
    source_row.pack(fill="x", pady=(12, 2))
    license_row = LinkRow(bottom, "external", app.t("rail.license"),
                          lambda: app._open("https://opensource.org/license/mit"))
    license_row.pack(fill="x")

    # The rail is a fixed column, so a short window used to cut its last
    # rows and both footer links. Compact spacing keeps every row reachable;
    # nothing overlaps and no label is dropped.
    spacing = {"compact": None}

    def fit_rail(_event=None):
        # The narrow chrome owns which rail blocks are mapped. pack_configure
        # below would otherwise re-pack the footer and labels that fit_chrome
        # just hid, leaving half-cards clipped at the 390 px render edge.
        if getattr(app, "narrow_chrome", False):
            return
        height = rail.winfo_height()
        # 1366x768 is the common laptop size: compact starts at 800 so the
        # card and both footer links stay above the bottom edge there.
        want = height < 800
        tiny = height < 660
        if (want, tiny) == spacing["compact"]:
            return
        spacing["compact"] = (want, tiny)
        if tiny:
            tagline.pack_forget()
        elif not tagline.winfo_manager():
            tagline.pack(anchor="w", after=names.winfo_children()[0])
        brand.pack_configure(pady=(2, 2) if tiny else
                             ((8, 8) if want else (22, 18)))
        play_label.pack_configure(pady=(0, 0) if tiny else
                                  ((0, 2) if want else (0, 8)))
        if system_label is not None:
            system_label.pack_configure(pady=(0, 0) if tiny else
                                        ((0, 2) if want else (0, 8)))
        if divider is not None:
            divider.pack_configure(pady=(2, 1) if tiny else
                                   ((4, 2) if want else (16, 10)))
        for item in nav.values():
            item.pack_configure(pady=0 if want else 2)
        bottom.pack_configure(padx=14, pady=(0, 2) if tiny else
                              ((0, 4) if want else (0, 16)))
        source_row.pack_configure(pady=(2, 1) if want else (12, 2))

    rail.bind("<Configure>", fit_rail, add="+")
    rail.after_idle(fit_rail)

    main = tk.Frame(app, bg=T.STAGE)
    main.grid(row=0, column=1, sticky="nsew")
    main.grid_rowconfigure(1, weight=1)
    main.grid_columnconfigure(0, weight=1)

    top = tk.Frame(main, bg=T.STAGE)
    top.grid(row=0, column=0, sticky="ew")
    top.grid_columnconfigure(0, weight=1)
    titles = tk.Frame(top, bg=T.STAGE)
    titles.grid(row=0, column=0, sticky="w", padx=GUTTER_X, pady=(11, 0))
    texts = tk.Frame(titles, bg=T.STAGE)
    texts.grid(row=0, column=1, sticky="nw")
    title_lbl = tk.Label(texts, text="dashboard", bg=T.STAGE, fg=T.TEXT,
                              font=T.font(T.DISPLAY, "bold"), anchor="w")
    title_lbl.pack(anchor="w")
    title_rule = TitleRule(texts, app)
    title_rule.pack(anchor="w", pady=(3, 0))
    # The page's own mark, in the header: the active nav item and the
    # title now say the same thing with the same tile. The badge is as
    # tall as the title's line and the tile is centred in it, so it
    # tracks the type at any DPI instead of sitting six pixels high.
    badge = tk.Frame(titles, bg=T.STAGE, width=24,
                     height=title_lbl.winfo_reqheight())
    badge.grid(row=0, column=0, sticky="n", padx=(0, 9))
    badge.pack_propagate(False)
    page_icon = tk.Canvas(badge, width=24, height=24, bg=T.STAGE,
                               highlightthickness=0, bd=0)
    page_icon.place(x=0, rely=0.5, anchor="w")
    # A solid copper tile with dark ink, not a tinted square with a
    # copper glyph: the page's mark is the one solid control in the
    # header, and it reads before the title instead of beside it.
    T.rounded(page_icon, 0.5, 0.5, 23.5, 23.5, T.RADIUS_BADGE,
              fill=T.ACCENT, outline=T.mix(T.ACCENT, T.TEXT, 0.14))
    page_icon.create_line(
        7.5, 1.5, 16.5, 1.5, width=1,
        fill=T.mix(T.ACCENT, T.TEXT, 0.26))

    actions = tk.Frame(top, bg=T.STAGE)
    actions.grid(row=0, column=1, sticky="e", padx=GUTTER_X, pady=(16, 0))
    # The workspace switch: simple by default, advanced opens the full rail
    # and the fine settings. Both sides stay visible, so the choice reads as
    # one control instead of a chip that only names where you are.
    mode_switch = T.Segmented(
        actions,
        [("simple", app.t("mode.simple")),
         ("advanced", app.t("mode.advanced"))],
        getattr(app, "ui_mode", "simple"),
        command=app.set_ui_mode)
    mode_switch.pack(side="left", padx=(0, 10))
    command_pill = CommandPill(actions, app.toggle_palette,
                               app.t("home.commands"))
    command_pill.pack(side="left", padx=(0, 10))
    # The update action is always visible: a release notice that only
    # appears after a background check is a button nobody knows to look
    # for. One click checks, downloads, or applies, then opens the page
    # with the changelog.
    update_pill = T.Pill(actions, app.t("updates.button"), tone=T.MUTED,
                         dot=False, command=app.update_button)
    update_pill.pack(side="left", padx=(0, 10))
    # The status chip owns its own dot; a second free-floating dot beside it
    # was saying the same thing twice, one accent apart.
    status_pill = T.Pill(actions, app.t("stage.idle"), tone=T.MUTED)
    # No unnamed power button: Home, Dashboard, Space and the palette
    # already start and stop, and an icon-only toggle can only be guessed.
    status_pill.pack(side="left")
    # The header band is closed by a hairline drawn inside the bar's own
    # height, so every page keeps the height the adaptive thresholds
    # count on. It uses the cards' EDGE: the rail, the header and the
    # page are bounded at one strength.
    tk.Frame(top, bg=T.EDGE, height=1).place(
        x=0, rely=1.0, anchor="sw", relwidth=1, height=1)
    content = tk.Frame(main, bg=T.STAGE)
    content.grid(row=1, column=0, sticky="nsew")
    content.grid_rowconfigure(0, weight=1)
    content.grid_columnconfigure(0, weight=1)

    # A 360 px window cannot hold the 224 px rail, the command pill and
    # the status chip at their desktop widths. Below 620 px the rail folds
    # to its icons, the page keeps its title, and only the update action
    # stays beside it: the chrome gives way, the action does not.
    nav_items = list(nav.values())
    chrome = {"narrow": None}

    def fit_chrome(_event=None):
        narrow = app.winfo_width() < 620
        if narrow == chrome["narrow"]:
            return
        chrome["narrow"] = narrow
        app.narrow_chrome = narrow
        rail.configure(width=64 if narrow else RAIL_W)
        if narrow:
            tagline.pack_forget()
            names.pack_forget()
            play_label.pack_forget()
            divider.pack_forget()
            system_label.pack_forget()
            bottom.pack_forget()
            for item in nav_items:
                if item.winfo_manager():
                    item.pack_configure(padx=8)
            badge.grid_remove()
            title_rule.pack_forget()
            titles.grid_configure(padx=(12, 4))
            command_pill.pack_forget()
            status_pill.pack_forget()
            actions.grid_configure(padx=12, pady=(12, 0))
        else:
            names.pack(side="left", padx=(10, 0))
            tagline.pack(anchor="w")
            # A simple workspace hides some rail items: the labels go before
            # the first packed item they belong to, or at the end of the rail.
            packed = [item for item in nav_items if item.winfo_manager()]
            first_system = next((item for item in nav_items[NAV_SPLIT:]
                                 if item.winfo_manager()), None)
            if packed:
                play_label.pack(anchor="w", padx=22, pady=(0, 8),
                                before=packed[0])
            else:
                play_label.pack(anchor="w", padx=22, pady=(0, 8))
            if first_system is not None:
                divider.pack(fill="x", padx=20, pady=(16, 10), before=first_system)
                system_label.pack(anchor="w", padx=22, pady=(0, 8),
                                  before=first_system)
            else:
                divider.pack(fill="x", padx=20, pady=(16, 10))
                system_label.pack(anchor="w", padx=22, pady=(0, 8))
            bottom.pack(side="bottom", fill="x", padx=14, pady=(0, 16))
            for item in nav_items:
                if item.winfo_manager():
                    item.pack_configure(padx=10)
            badge.grid(row=0, column=0, sticky="n", padx=(0, 9))
            title_rule.pack(anchor="w", pady=(3, 0))
            titles.grid_configure(padx=GUTTER_X)
            anchor = update_pill if update_pill.winfo_manager() else (
                status_pill if status_pill.winfo_manager() else None)
            if anchor is not None:
                command_pill.pack(side="left", padx=(0, 10), before=anchor)
            else:
                command_pill.pack(side="left", padx=(0, 10))
            status_pill.pack(side="left")
            actions.grid_configure(padx=GUTTER_X, pady=(16, 0))
        if not narrow:
            fit_rail()

    app.bind("<Configure>", fit_chrome, add="+")
    app.after_idle(fit_chrome)

    return Shell(
        rail=rail,
        content=content,
        nav=nav,
        page_icon=page_icon,
        page_icons=page_icons,
        rail_dot=rail_dot,
        rail_state=rail_state,
        status_pill=status_pill,
        update_pill=update_pill,
        mode_switch=mode_switch,
        rail_play_label=play_label,
        rail_divider=divider,
        rail_system_label=system_label,
        title_lbl=title_lbl,
        title_rule=title_rule,
    )
