"""The pick, why it fits, and the 109-brawler roster."""
from __future__ import annotations

import os
import tkinter as tk

from ...core import brawler_styles
from ...core.brawlers import BY_ID, ROLE_COLOR, ROSTER, resolve, search_roster
from ...core.farmplan import (
    ladder_plan,
    next_matches_for,
    next_streak_for,
    next_target,
    next_wins_for,
    normalise_plan,
    parse_plan_text,
    plan_counts,
    plan_kind,
    plan_needs_ledger,
    plan_needs_trophies,
    plan_progress,
    plan_row_text,
    plan_target,
    plan_text,
    push_all_plan,
    set_matches,
    set_streak,
    set_target,
    set_wins,
    sort_plan,
)
from ...core.farmstats import read_grid_trophies, stats_paths
from ...core.history_week import farm_ledger_rows
from ...core.modes import get
from ...core.picker import reasons_for
from ...core.recommend import playstyle_path_for
from .. import theme as T
from ..ui_shell import PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    local_reach,
    local_reasons,
    local_role,
)
from ..ui_widgets import (
    BrawlerCard,
)


class BrawlersPage(tk.Frame):
    """The pick, why it fits, and the whole roster as one tap-away grid."""

    MAX_COLUMNS = 6
    NARROW_COLUMNS = 5
    WIDE_AT = 940

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.header = PageHeader(
            self, app.t("page.brawlers.sub", n=len(ROSTER)))
        self.header.pack(fill="x", padx=gx, pady=(pad, T.GAP_ROW))
        # The roster search lives on the header line: the grid keeps every
        # row it had at 700 px, and the field sits where the eye looks for
        # it. It matches a name, an id or a role, ignoring case and accents.
        self.search_clear = T.Button(
            self.header.right, app.t("brawlers.search.clear"),
            self._clear_search, variant="quiet", width=56,
            height=T.BUTTON_H_TINY, font_size=T.EYEBROW, bg=T.STAGE)
        self.search_clear.pack(side="right", padx=(T.GAP_CONTROL, 0))
        self.search_count = T.label(self.header.right, "", size=T.EYEBROW,
                                    fg=T.MUTED, bg=T.STAGE, anchor="e")
        self.search_count.pack(side="right", padx=(T.GAP_CONTROL, 0))
        self.search_field = tk.Frame(self.header.right, bg=T.SURFACE,
                                     highlightthickness=1,
                                     highlightbackground=T.EDGE,
                                     highlightcolor=T.ACCENT)
        self.search_field.pack(side="right", padx=(T.GAP_CONTROL, 0))
        self.search_var = tk.StringVar(value="")
        self.search_entry = tk.Entry(
            self.search_field, textvariable=self.search_var, bg=T.SURFACE,
            fg=T.TEXT, insertbackground=T.ACCENT,
            selectbackground=T.SURFACE3, selectforeground=T.TEXT,
            relief="flat", bd=0, highlightthickness=0, font=T.font(T.SMALL),
            width=18, exportselection=False)
        self.search_entry.pack(fill="x", expand=True, padx=T.GAP_CONTROL,
                               pady=3)
        self.search_field.bind(
            "<Button-1>", lambda _e: self.search_entry.focus_set())
        self.search_entry.bind("<KeyRelease>", self._search_changed)
        self.search_entry.bind("<Return>", self._search_changed)
        self.search_entry.bind("<Escape>", self._clear_search)
        self.search_entry.bind(
            "<FocusIn>",
            lambda _e: self.search_field.configure(
                highlightbackground=T.ACCENT), add="+")
        self.search_entry.bind(
            "<FocusOut>",
            lambda _e: self.search_field.configure(
                highlightbackground=T.EDGE), add="+")
        T.label(self.header.right, app.t("brawlers.search.label"),
                size=T.EYEBROW, weight="bold", fg=T.DIM,
                bg=T.STAGE).pack(side="right", padx=(0, T.GAP_CONTROL))
        self.hero = T.Panel(self)
        self.hero.pack(fill="x", padx=gx,
                       pady=(T.GAP_ROW, T.GAP_ROW))
        b = self.hero.body

        head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, app.t("brawlers.auto"), T.EYEBROW, weight="bold",
                fg=T.DIM).pack(side="left")
        self.toggle = T.Toggle(head, app.autopick, app.set_autopick)
        self.toggle.pack(side="right")
        self.badge = T.Pill(head, "auto", tone=T.OK)
        self.badge.pack(side="right", padx=(0, 10))
        self.unpin = T.Button(head, app.t("brawlers.unpin"),
                              lambda: app.set_pinned(""),
                              variant="ghost", width=64,
                              height=T.BUTTON_H_TINY,
                              font_size=T.EYEBROW, bg=T.SURFACE)

        row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(7, 0))
        self.tile = tk.Canvas(row, width=58, height=58, bg=T.SURFACE,
                              highlightthickness=0, bd=0)
        self.tile.pack(side="left")
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(T.GAP_CARD, 0), fill="y")
        self.name = tk.Label(names, text="", bg=T.SURFACE, fg=T.TEXT,
                             font=T.font(T.METRIC, "bold"), anchor="w")
        self.name.pack(anchor="w")
        self.role = tk.Label(names, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=T.font(T.SMALL), anchor="w")
        self.role.pack(anchor="w")
        self.why = tk.Label(names, text="", bg=T.SURFACE, fg=T.DIM,
                            font=T.font(T.SMALL), anchor="w")
        self.why.pack(anchor="w", pady=(2, 0))
        right = tk.Frame(row, bg=T.SURFACE)
        right.pack(side="right")
        self.match = tk.Label(right, text="", bg=T.SURFACE, fg=T.ACCENT,
                              font=T.font(T.HERO, "bold"), anchor="e")
        self.match.pack(anchor="e")
        self.fit_note = tk.Label(right, text="", bg=T.SURFACE, fg=T.MUTED,
                                 font=T.font(T.SMALL), anchor="e")
        self.fit_note.pack(anchor="e")

        self.hint = tk.Label(b, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="w")
        self.hint.pack(fill="x", pady=(7, 0))
        self.reco_row = tk.Frame(b, bg=T.SURFACE)
        self.reco_row.pack(fill="x", pady=(T.GAP_CARD // 2, 0))
        self.reco = tk.Label(self.reco_row, text="", bg=T.SURFACE, fg=T.MUTED,
                             font=T.font(T.EYEBROW), anchor="w")
        self.reco.pack(side="left", fill="x", expand=True)
        self.style_btn = T.Button(
            self.reco_row, "", self._cycle_style, variant="ghost",
            width=96, height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
            bg=T.SURFACE)
        self.style_btn.pack(side="right")
        self.plan_btn = T.Button(
            self.reco_row, "", self._cycle_plan, variant="ghost",
            width=84, height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
            bg=T.SURFACE)
        self.plan_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.streak_btn = T.Button(
            self.reco_row, "", self._cycle_streak, variant="ghost",
            width=84, height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
            bg=T.SURFACE)
        self.streak_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.sort_btn = T.Button(
            self.reco_row, app.t("brawlers.plan_sort"), self._sort_plan,
            variant="ghost", width=64, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.sort_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.paste_btn = T.Button(
            self.reco_row, app.t("brawlers.plan_paste"), self._paste_plan,
            variant="ghost", width=64, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.paste_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.copy_btn = T.Button(
            self.reco_row, app.t("brawlers.plan_copy"), self._copy_plan,
            variant="ghost", width=64, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.copy_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.goal_row = tk.Frame(b, bg=T.SURFACE)
        self.goal_row.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        self.goal_hint = tk.Label(
            self.goal_row, text=app.t("brawlers.goal_hint"), bg=T.SURFACE,
            fg=T.MUTED, font=T.font(T.EYEBROW), anchor="w")
        self.goal_hint.pack(side="left", fill="x", expand=True)
        self.matches_btn = T.Button(
            self.goal_row, "", self._cycle_matches, variant="ghost",
            width=84, height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
            bg=T.SURFACE)
        self.matches_btn.pack(side="right")
        self.wins_btn = T.Button(
            self.goal_row, "", self._cycle_wins, variant="ghost",
            width=84, height=T.BUTTON_H_TINY, font_size=T.EYEBROW,
            bg=T.SURFACE)
        self.wins_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.push_btn = T.Button(
            self.goal_row, app.t("brawlers.push_all"), self._push_all,
            variant="ghost", width=84, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.push_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.ladder_btn = T.Button(
            self.goal_row, app.t("brawlers.ladder"), self._ladder_plan,
            variant="ghost", width=84, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.ladder_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.clear_btn = T.Button(
            self.goal_row, app.t("brawlers.clear_plan"), self._clear_plan,
            variant="ghost", width=84, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.clear_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        # The card's foot pairs the note with the next pick: the left and
        # the right of the card end on one line, instead of leaving the
        # bottom-right corner empty under the score.
        foot = tk.Frame(b, bg=T.SURFACE)
        foot.pack(fill="x", pady=(2, 0))
        self.note = tk.Label(foot, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="w")
        self.next = tk.Label(foot, text="", bg=T.SURFACE, fg=T.DIM,
                             font=T.font(T.EYEBROW), anchor="e")
        # The pick is a control's word and keeps its whole line; the note
        # is prose and takes what is left, then wraps inside it. Packing
        # the note first let it eat the pick down to a clipped half at 150%.
        self.next.pack(side="right", padx=(T.GAP_CONTROL, 0))
        self.note.pack(side="left", fill="x", expand=True)
        # A scaled font makes the note wider than its share of the foot:
        # wrap it instead of letting Tk cut the last words off, and let the
        # hero re-fit the canvas it sizes from the note's new height.
        self.note.bind("<Configure>", lambda e: self._wrap_note(e))
        # A packed Panel sizes from its canvas: without this the hero is 1 px.
        self.hero.fit()

        # 109 faces do not fit in six rows at the supported 700 px window:
        # the grid scrolls instead of clipping the last sixty. The viewport
        # is the page's remaining room and the grid keeps all its rows.
        # The scroll rail is the one column that is not a card: it takes
        # the last ten pixels and the four beside it, so the roster's right
        # edge is the content column's, while the search still ends on the
        # page's 20 px margin.
        self.roster_rail = T.ScrollRail(self, self._scroll_roster,
                                        width=10, bg=T.STAGE)
        self.roster_rail.pack(side="right", fill="y", padx=(0, gx),
                              pady=(T.GAP_ROW, pad))
        self.roster_view = tk.Canvas(self, bg=T.STAGE, highlightthickness=0,
                                      bd=0, height=1,
                                      yscrollcommand=self.roster_rail.set)
        self.roster_view.pack(side="left", fill="both", expand=True,
                              padx=(gx, T.GAP_ROW), pady=(T.GAP_ROW, pad))
        self.roster = tk.Frame(self.roster_view, bg=T.STAGE)
        self._roster_window = self.roster_view.create_window(
            0, 0, window=self.roster, anchor="nw")
        self.roster_view.bind("<Configure>", self._resize_roster, add="+")
        self.roster.bind("<Configure>", lambda e: self._scroll_region(), add="+")
        # The wheel belongs to the viewport, not only to the cards: the gaps
        # between cells and the empty band under the last row are part of
        # the same roster, and they used to swallow the notch.
        for widget in (self.roster_view, self.roster):
            for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(event, self._wheel, add="+")
        # Six wider cells on the 1320 window, five on the 1120 minimum:
        # a literal six everywhere cut "Cordelius" to "Cordeli..." at the
        # minimum, and five everywhere made the 1320 grid too narrow to read
        # as art. The grid still scrolls every card.
        self.columns = self.MAX_COLUMNS
        for index in range(self.columns):
            self.roster.grid_columnconfigure(index, weight=1, uniform="col")
        self.cards = []
        self._faces_job = None
        self._face_at = 0
        self._card_job = None
        self._card_queue = []
        self.dirty = True
        self._fit_job = None
        self.bind("<Destroy>", self._stop_fit, add="+")
        self.by_id = {}
        self._gridded = False
        self.query = ""
        self.empty = tk.Label(self.roster, text="", bg=T.STAGE, fg=T.DIM,
                              font=T.font(T.SMALL), anchor="w")
        for brawler in app.picker.roster:
            card = BrawlerCard(self.roster, brawler, app)
            self.cards.append(card)
            self.by_id[brawler.id] = card
            for event, job in (("<MouseWheel>", self._wheel),
                               ("<Button-4>", self._wheel),
                               ("<Button-5>", self._wheel)):
                card.bind(event, job, add="+")
        self._pad = pad
        self._row_h = 0
        self._rows = 0
        self.bind("<Configure>", self._resize)
        # The page starts hidden: paint its hero, leave the 109-card pass for
        # the first real show instead of taxing the app's startup click.
        self.refresh_hero()
        self.dirty = True

    def _scroll_roster(self, *args):
        self.roster_view.yview(*args)

    def _wheel(self, event):
        """One wheel notch is three rows, anywhere over the roster."""
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        self.roster_view.yview_scroll(3 * step, "units")
        return "break"

    def _search_changed(self, _event=None):
        """Filter the roster as the words are typed."""
        query = self.search_var.get().strip()
        if query == self.query:
            return
        self.query = query
        self._apply_search()

    def _clear_search(self, _event=None):
        """Esc or the clear button: empty the field and show every card."""
        self.search_var.set("")
        if self.query:
            self.query = ""
            self._apply_search()
        self.search_entry.focus_set()
        return "break"

    def _apply_search(self):
        """Re-grid the matches, land on the first row and say the count."""
        self._set_columns(self.columns, force=True)
        self._fit_rows()
        self._update_search()
        # The scroll region reads the grid's requested height, which the
        # grid only recomputes on the next idle pass.
        self.roster.update_idletasks()
        self._scroll_region()
        self.roster_view.yview_moveto(0.0)

    def _update_search(self, visible=None):
        """The count beside the field and the empty line under it."""
        visible = self._visible_cards() if visible is None else visible
        if not self.query:
            self.search_count.configure(text="", fg=T.MUTED)
        elif not visible:
            self.search_count.configure(text=self.app.t("brawlers.search.none"),
                                        fg=T.BAD)
        else:
            self.search_count.configure(
                text=self.app.t("brawlers.search.count", n=len(visible),
                                total=len(self.cards)),
                fg=T.MUTED)
        if visible:
            self.empty.grid_remove()
        else:
            self.empty.configure(text=self.app.t("brawlers.search.empty"))
            self.empty.grid(row=0, column=0,
                            columnspan=max(1, self.columns),
                            sticky="w", padx=6, pady=10)

    def _visible_cards(self):
        """The cards the search keeps, in the roster's ranked order."""
        if not self.query:
            return list(self.cards)
        allowed = {unit.id for unit in search_roster(
            [card.brawler for card in self.cards], self.query)}
        return [card for card in self.cards if card.brawler.id in allowed]

    def _set_columns(self, columns, force=False):
        """Re-grid the visible cells when the viewport or the search changes.

        The rows carry the count, so the cells are laid out with one
        column count at every width instead of keeping the first count
        after the viewport changes. A hidden card leaves the grid so the
        scroll region is only as tall as the matches.
        """
        if columns == self.columns and self._gridded and not force:
            return
        self.columns = columns
        for index in range(self.MAX_COLUMNS):
            self.roster.grid_columnconfigure(index, weight=0, uniform="")
        for index in range(columns):
            self.roster.grid_columnconfigure(index, weight=1, uniform="col")
        visible = self._visible_cards()
        shown = set()
        for position, card in enumerate(visible):
            card.grid(row=position // columns, column=position % columns,
                      sticky="nsew", padx=3, pady=2)
            shown.add(card)
        for card in self.cards:
            if card not in shown:
                card.grid_remove()
        self._gridded = True
        self._row_h = 0
        self._rows = 0

    def _scroll_region(self):
        if not self.roster.winfo_exists():
            return
        width = max(self.roster_view.winfo_width(),
                    self.roster.winfo_reqwidth())
        self.roster_view.configure(scrollregion=(
            0, 0, width, self.roster.winfo_reqheight()))

    def _columns_for(self, width):
        """One breakpoint for the first show and every later resize."""
        return (self.MAX_COLUMNS if width >= self.WIDE_AT
                else self.NARROW_COLUMNS)

    def _resize_roster(self, event):
        if event.width <= 2:
            return
        self._set_columns(self._columns_for(event.width))
        self.roster_view.itemconfigure(self._roster_window, width=event.width)
        self._scroll_region()
        # The viewport's height is known here. Re-fit the rows now, not only
        # after the page's next resize, or the first paint stays on 56 px.
        self._fit_rows()

    def _wrap_note(self, event):
        """The note re-wraps; the hero sizes from it again, next idle."""
        if not T.rewrap(self.note, event.width - 2):
            return
        # The hero's canvas was fitted to the note's old wrap: a new wrap
        # is new content, and the six rows re-split the new height.
        # Deferred, because a fit inside Configure would re-enter the idle
        # loop that is already delivering this event. The job is kept so a
        # page that leaves before the idle runs cancels it instead of Tk
        # calling a command whose widget is already gone.
        self._fit_hero_soon()

    def on_show(self):
        if not self._gridded:
            # First show: the 109 fixed slots enter the grid through the
            # same one owner that re-grids them when the count changes.
            # The page's own width is real here; a viewport still one pixel
            # wide falls back to five, never to six at the 1120 minimum.
            self._set_columns(self._columns_for(self.winfo_width()))
        if self.dirty:
            self.refresh()
        # The Home screen does not need 109 roster faces decoded before its
        # first paint. The 30 ms leaves Tk room to paint the grid and the
        # hero first (the window test pins that no face is loaded when the
        # page is first shown); the cache still means each face is read
        # once, and leaving the page cancels the rest.
        if self._faces_job is None and not all(c._photo_loaded
                                               for c in self.cards):
            self._face_at = 0
            self._faces_job = self.after(30, self._load_faces)

    def _load_faces(self):
        self._faces_job = None
        # Six faces per 8 ms: the first paint is not held for 109 PNG
        # decodes, and every row is filled before the eye reaches it.
        for card in self.cards[self._face_at:self._face_at + 6]:
            card.load_photo()
        self._face_at += 6
        if self._face_at < len(self.cards):
            self._faces_job = self.after(8, self._load_faces)

    def on_hide(self):
        self._stop_fit()
        if self._card_queue:
            # Leaving mid-batch leaves cells on the old ranking: the page is
            # still dirty, and showing it again resumes from scratch.
            self.dirty = True

    def _resize(self, event):
        """Keep the header and the grid on one readable column."""
        # 1200 is the reading column, not the page: on a wider window the
        # extra margin is split on both sides, so the header, the hero and
        # the rail stay together on the centred column.
        pad = max(GUTTER_X, (event.width - 1200) // 2)
        if pad != self._pad:
            self._pad = pad
            # The header is the page's first line, so it follows the same
            # column as the hero and roster instead of running edge to edge
            # while the cards stop at 1200 px.
            self.header.pack_configure(padx=pad)
            self.hero.pack_configure(padx=pad)
            self.roster_rail.pack_configure(padx=(0, pad))
            self.roster_view.pack_configure(padx=(pad, T.GAP_ROW))
        self._fit_rows()

    def _fit_hero_soon(self):
        """Re-fit the hero next idle; one job, never a queue of them."""
        T.cancel(self, self._fit_job)
        self._fit_job = self.after_idle(self._fit_hero)

    def _fit_hero(self):
        """The hero sizes from its own note, then the rows re-split."""
        self._fit_job = None
        if not self.winfo_exists():
            return
        self.hero.fit()
        self._fit_rows()

    def _stop_fit(self, _event=None):
        """Cancel every job this page queued, numbered or not."""
        for name in ("_fit_job", "_card_job", "_faces_job"):
            T.cancel(self, getattr(self, name, None))
            setattr(self, name, None)

    def _fit_rows(self):
        """All 109 cards, with whole rows instead of a sliced last one.

        The viewport is not always a multiple of the old 56 px row, so the
        bottom card used to end halfway through its face. A row grows to
        divide the room it has, and the grid then scrolls by whole rows.
        """
        height = self.roster_view.winfo_height()
        # Keep the six-row size as the floor; the +4 is the card's two
        # 2 px gaps, which the grid counts outside its minsize.
        visible = max(1, (height + 4) // 60) if height > 60 else 1
        # The cell is the card plus its 4 px gap and the grid starts the
        # first card 2 px in, so five whole rows need 5 * (row + 4) + 2.
        # Round the height down: a pixel over the viewport leaves the next
        # row's foot under the window as a cut-off line at the page's edge.
        floor = 64 if T.is_scaled(self) else 56
        row_h = (max(floor, (height - 2 - 4 * (visible - 1)) // visible)
                 if height > 60 else 56)
        cards = self._visible_cards()
        rows = max(1, (len(cards) + self.columns - 1) // self.columns)
        if row_h != self._row_h or rows != self._rows:
            old_rows = max(self._rows, self.roster.grid_size()[1])
            self._row_h = row_h
            self._rows = rows
            for index in range(max(rows, old_rows)):
                self.roster.grid_rowconfigure(
                    index, weight=0, minsize=row_h if index < rows else 0)
            for card in cards:
                card.configure(height=row_h)
            self._scroll_region()

    def _cycle_style(self):
        """Cycle the picked brawler through use global and every file."""
        cycle = getattr(self.app, "cycle_brawler_style", None)
        if callable(cycle):
            cycle(self.app.pick.id)
            self.refresh_hero()

    def _cycle_plan(self):
        """Cycle the picked brawler's trophy target in the farm plan."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        target = next_target(plan_target(plan, self.app.pick.id))
        settings["farm_plan"] = set_target(plan, self.app.pick.id, target)
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()

    def _cycle_streak(self):
        """Cycle the picked brawler's win-streak target in the farm plan."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        streak = next_streak_for(plan, self.app.pick.id)
        settings["farm_plan"] = set_streak(plan, self.app.pick.id, streak)
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()

    def _cycle_wins(self):
        """Cycle the picked brawler's wins target in the farm plan."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        wins = next_wins_for(plan, self.app.pick.id)
        settings["farm_plan"] = set_wins(plan, self.app.pick.id, wins)
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()

    def _cycle_matches(self):
        """Cycle the picked brawler's matches target in the farm plan."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        matches = next_matches_for(plan, self.app.pick.id)
        settings["farm_plan"] = set_matches(plan, self.app.pick.id, matches)
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()

    def _push_all(self):
        """Fill the farm plan with every known brawler under 1000 trophies."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        trophies = read_grid_trophies(stats_paths())
        plan, skipped = push_all_plan(trophies)
        if not plan:
            known = [name for name in trophies if resolve(name) is not None]
            key = "log.plan_push_done" if known else "log.plan_push_empty"
            self.app._log(self.app.t(key), "dim")
            return
        settings["farm_plan"] = plan
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()
        if skipped:
            self.app._log(self.app.t("log.plan_pushed_skipped", n=len(plan),
                                     skipped=skipped), "ok")
        else:
            self.app._log(self.app.t("log.plan_pushed", n=len(plan)), "ok")

    def _ladder_plan(self):
        """Fill the farm plan with the next target above each brawler."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        trophies = read_grid_trophies(stats_paths())
        plan, skipped = ladder_plan(trophies)
        if not plan:
            known = [name for name in trophies if resolve(name) is not None]
            key = "log.plan_ladder_done" if known else "log.plan_ladder_empty"
            self.app._log(self.app.t(key), "dim")
            return
        settings["farm_plan"] = plan
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()
        if skipped:
            self.app._log(self.app.t("log.plan_laddered_skipped",
                                     n=len(plan), skipped=skipped), "ok")
        else:
            self.app._log(self.app.t("log.plan_laddered", n=len(plan)), "ok")

    def _clear_plan(self):
        """Empty the farm plan in one click."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        if not plan:
            self.app._log(self.app.t("log.plan_clear_empty"), "dim")
            return
        settings["farm_plan"] = []
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()
        self.app._log(self.app.t("log.plan_cleared", n=len(plan)), "ok")

    def _copy_plan(self):
        """Put the farm plan on the clipboard as one short line."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        if not plan:
            self.app._log(self.app.t("log.plan_copy_empty"), "dim")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(plan_text(plan))
        except tk.TclError:
            self.app._log(self.app.t("log.plan_copy_empty"), "dim")
            return
        self.app._log(self.app.t("log.plan_copied", n=len(plan)), "ok")

    def _paste_plan(self):
        """Replace the farm plan with one plain line from the clipboard."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        if not str(text or "").strip():
            self.app._log(self.app.t("log.plan_paste_empty"), "dim")
            return
        try:
            plan = parse_plan_text(str(text))
        except ValueError as error:
            self.app._log(
                self.app.t("log.plan_bad", error=str(error)), "err")
            return
        settings["farm_plan"] = plan
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()
        self.app._log(self.app.t("log.plan_pasted", n=len(plan)), "ok")

    def _sort_plan(self):
        """Sort the saved farm plan by target, lowest first."""
        settings = getattr(self.app, "settings", None)
        if settings is None:
            return
        plan = normalise_plan(settings.get("farm_plan"))
        if not plan:
            self.app._log(self.app.t("log.plan_sort_empty"), "dim")
            return
        settings["farm_plan"] = sort_plan(plan, "target")
        save = getattr(self.app, "_save", None)
        if callable(save):
            save()
        self.refresh_hero()
        self.app._log(self.app.t("log.plan_sorted", n=len(plan)), "ok")

    def _plan_text(self, plan):
        """The plan line with the brawlers' names, not their ids."""
        parts = []
        for row in plan:
            brawler = BY_ID.get(row["brawler"])
            name = brawler.name if brawler is not None else row["brawler"]
            parts.append(plan_row_text(row, name))
        return "  \u00b7  ".join(parts)

    def _plan_note(self, plan):
        """The plan line, plus how far the saved data got."""
        text = self.app.t("brawlers.plan_note", plan=self._plan_text(plan))
        plan = normalise_plan(plan)
        trophies = read_grid_trophies(stats_paths())
        if plan_needs_trophies(plan) and not trophies:
            return text
        counts = {}
        if plan_needs_ledger(plan):
            counts = plan_counts(plan, farm_ledger_rows())
        progress = plan_progress(plan, trophies, **counts)
        if not progress["total"]:
            return text
        text += "  \u00b7  " + self.app.t(
            "brawlers.plan_done", done=progress["done"],
            total=progress["total"])
        if progress["next"]:
            unit = BY_ID.get(progress["next"])
            name = unit.name if unit is not None else progress["next"]
            text += "  \u00b7  " + self.app.t("brawlers.plan_next", name=name)
        return text

    def refresh_pick(self):
        """A pin or autopick change moves the marks, not the ranking."""
        for card in self.cards:
            card.set_match(card.match, best=card.best, form=card.form,
                           learned=card.learned, reasons=card.reasons)
        self.refresh(cards=False)

    def refresh_hero(self):
        pick = self.app.pick
        mode = get(self.app.mode_id)
        color = ROLE_COLOR[pick.brawler.role]
        self.name.configure(text=pick.name)
        self.role.configure(text="%s  \u00b7  %s"
                            % (local_role(self.app, pick.brawler.role),
                               local_reach(self.app, pick.brawler.reach)))
        why = local_reasons(self.app, pick.reasons)
        if pick.evidence:
            # The coach's line already carries the edge and the sample it is
            # built on ("3 of 4 recent \u00b7 coach +4% on 4 finished"): printing
            # the bare +4% beside it would say the same thing twice.
            why = (why + "  \u00b7  " if why else "") + pick.evidence
        elif pick.learned:
            learned = self.app.t(
                "brawlers.in_form" if pick.learned > 0 else "brawlers.coach",
                n=abs(pick.learned))
            why = (why + "  \u00b7  " if why else "") + learned
        self.why.configure(text=self.app.t("brawlers.why", why=why) if why else "")
        self.match.configure(text="%d%%" % pick.match)
        self.fit_note.configure(
            text=self.app.t("brawlers.match" if pick.confident else "brawlers.closest",
                            mode=mode.name))
        alternatives = self.app.picker.alternatives(
            mode.id, 2, skip=pick.id, learning=self.app.learning)
        self.next.configure(text=self.app.t("brawlers.next") + "   " + "   ".join(
            "%s %d%%" % (brawler.name, match)
            for match, _score, brawler in alternatives))
        if pick.pinned:
            self.badge.set(self.app.t("brawlers.pinned"), tone=T.ACCENT,
                           fill=T.ACCENT_TINT, border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.unpin.pack(side="right", padx=(0, T.GAP_CONTROL), before=self.badge)
        elif pick.manual:
            self.badge.set(self.app.t("brawlers.manual"), tone=T.MUTED,
                           fill=T.SURFACE2, border=T.LINE)
            self.unpin.pack_forget()
        else:
            self.badge.set(self.app.t("brawlers.best_fit") if pick.confident
                           else self.app.t("brawlers.best_available"),
                           tone=T.OK if pick.confident else T.MUTED,
                           fill=T.mix(T.SURFACE, T.OK, 0.10)
                           if pick.confident else T.SURFACE2,
                           border=T.mix(T.LINE, T.OK, 0.35)
                           if pick.confident else T.LINE)
            self.unpin.pack_forget()
        if not self.app.autopick:
            hint = self.app.t("brawlers.hint_auto_off")
        elif pick.pinned:
            hint = self.app.t("brawlers.hint_pinned")
        else:
            hint = self.app.t("brawlers.hint_auto")
        self.hint.configure(text=hint)
        reco = os.path.basename(playstyle_path_for(mode.id))
        self.reco.configure(text=self.app.t("brawlers.reco", mode=mode.name,
                                            playstyle=reco))
        mapping = getattr(self.app, "settings", {}) or {}
        chosen = brawler_styles.style_for(
            mapping.get("brawler_playstyles"), pick.id)
        self.style_btn.set_label(
            self.app.t("brawlers.style_set", file=chosen) if chosen
            else self.app.t("brawlers.style_global"))
        plan = normalise_plan(mapping.get("farm_plan"))
        target = plan_target(plan, pick.id)
        kind = plan_kind(plan, pick.id)
        self.plan_btn.set_label(
            self.app.t("brawlers.plan_set", target=target)
            if target and kind == "trophies"
            else self.app.t("brawlers.plan_off"))
        self.streak_btn.set_label(
            self.app.t("brawlers.streak_set", target=target)
            if target and kind == "streak"
            else self.app.t("brawlers.streak_off"))
        self.wins_btn.set_label(
            self.app.t("brawlers.wins_set", target=target)
            if target and kind == "wins"
            else self.app.t("brawlers.wins_off"))
        self.matches_btn.set_label(
            self.app.t("brawlers.matches_set", target=target)
            if target and kind == "matches"
            else self.app.t("brawlers.matches_off"))
        self.note.configure(
            text=self._plan_note(plan) if plan else self.app.t("brawlers.note"))
        # The note's height is what the hero sizes from: refresh once more
        # on the next idle pass, after the label has laid its text out.
        if self.winfo_ismapped():
            self._fit_hero_soon()
        self.toggle.set(self.app.autopick)
        self._draw_tile(color)

    def refresh(self, cards=True):
        self.refresh_hero()
        if cards:
            entries = []
            self.by_id = {}
            for index, (match, _score, brawler) in enumerate(
                    self.app.picker.ranked(self.app.mode_id,
                                           self.app.learning)):
                card = self.cards[index]
                card.set_brawler(brawler, load=self.winfo_ismapped())
                self.by_id[brawler.id] = card
                edge = self.app.learning.bonus(self.app.mode_id, brawler.id)
                entries.append((card, match, index == 0, edge,
                                reasons_for(brawler, self.app.mode_id)))
            self._queue_cards(entries)
            if self.query:
                # A mode change re-ranks the slots: the matches move with
                # the brawlers they hold, so the grid is laid out again.
                self._set_columns(self.columns, force=True)
                self._fit_rows()
                self._update_search()
                self.roster.update_idletasks()
                self._scroll_region()
            if (self.winfo_ismapped() and self._faces_job is None
                    and not all(card._photo_loaded for card in self.cards)):
                self._face_at = 0
                self._faces_job = self.after(120, self._load_faces)
        else:
            if self._card_job is None and not self._card_queue:
                self.dirty = False

    def _queue_cards(self, entries):
        """Apply card values in small batches, after the page has painted.

        A mode change re-ranks all 109 cards. Doing that inside the click
        held the window for most of a second; the hero and the order change
        at once, the cells catch up six at a time over the next frames.
        """
        T.cancel(self, self._card_job)
        self._card_job = None
        self._card_queue = list(entries)
        self.dirty = True
        self._card_job = self.after(1, self._apply_cards)

    def _apply_cards(self):
        self._card_job = None
        if not self.winfo_exists():
            return
        # Six cards is one frame of work; the gap lets Tk paint and take
        # input between batches instead of freezing while all 109 redraw.
        batch, self._card_queue = self._card_queue[:6], self._card_queue[6:]
        for card, match, best, edge, reasons in batch:
            card.set_match(match, best=best, form=edge > 0.005,
                           learned=round(100.0 * edge), reasons=reasons)
        if self._card_queue:
            self._card_job = self.after(24, self._apply_cards)
        else:
            self.dirty = False

    def _draw_tile(self, color):
        self.tile.delete("all")
        T.rounded(self.tile, 0.5, 0.5, 57.5, 57.5, 12,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        brawler = self.app.pick.brawler
        photo = self.app.portrait(brawler.id, 50)
        if photo is not None:
            self.tile.create_image(29, 29, image=photo)
            self._tile_photo = photo
        else:
            self.tile.create_text(29, 29, text=brawler.initials,
                                  fill=color, font=T.font(T.DISPLAY, "bold"))
