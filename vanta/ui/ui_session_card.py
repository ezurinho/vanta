"""The session card and its map, clock and brawler."""
from __future__ import annotations

import os
import tkinter as tk

from ..core import mapdata
from . import mark as markart
from . import theme as T
from .map_sizes import MINI_SIZE
from .ui_card_data import record_numbers
from .ui_map import MapThumb
from .ui_tokens import (
    fit,
)


class SessionCard(T.Panel):
    # The row's widths: Start is the card's one primary action and the two
    # ghosts beside it are peers, so Pause and Stop share one width. It
    # lives on the card, not in the shared tokens: only this row uses it.
    GHOST_W = 100

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self._note_shown = True
        self._sub_shown = True
        self._map_shown = True
        self._live = False
        self._paused = False
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.card_heading(head, app.t("card.session"), side="left")

        self.badge = T.Pill(head, app.t("badge.idle"), tone=T.MUTED)
        self.badge.pack(side="right")
        # The map is part of the session, not a row that appears only on a
        # tall card: a 30x30 map belongs in the header, beside the badge,
        # so the dashboard always shows where the match is played.
        self.header_map = MapThumb(
            head, app, size=MINI_SIZE, bg=T.SURFACE,
            fill=T.SURFACE2, outline=T.mix(T.LINE, T.ACCENT, 0.25),
            command=app.next_map)
        self.header_map.pack(side="right", padx=(0, 7))

        row = self.row = tk.Frame(b, bg=T.SURFACE)
        row.pack(fill="x", pady=(6, 0))
        self.state = T.label(row, app.t("home.ready"), size=T.METRIC,
                              weight="bold", fg=T.TEXT)
        self.state.pack(side="left", anchor="s")
        clock = tk.Frame(row, bg=T.SURFACE)
        clock.pack(side="right", anchor="s")
        self.clock = tk.Label(clock, text="0:00", bg=T.SURFACE, fg=T.TEXT,
                              font=T.font(T.DISPLAY, "bold", face=T.MONO), anchor="e")
        self.clock.pack(anchor="e")
        self.clock_note = tk.Label(clock, text=app.t("session.clock"), bg=T.SURFACE,
                                   fg=T.DIM, font=T.font(T.EYEBROW), anchor="e")
        self.clock_note.pack(anchor="e")

        self.sub = T.label(b, "", size=T.SMALL, fg=T.MUTED)
        self.sub.pack(fill="x", pady=(2, 0))
        self._clock_shown = True

        # The header chip already carries the map, so this row keeps the
        # map's name and no second copy of the same picture. A stream reads
        # where the match is played once, not twice on one card.
        self.map_name = tk.Label(b, text="", bg=T.SURFACE,
                                  fg=T.DIM, font=T.font(T.EYEBROW), anchor="w",
                                  cursor="hand2", takefocus=True)
        self.map_name.pack(fill="x", pady=(4, 0))
        self.map_name.bind("<Button-1>", lambda e: self.app.next_map())
        self.map_name.bind("<space>", lambda e: self.app.next_map())
        self.map_name.bind("<Return>", lambda e: self.app.next_map())
        self.map_name.bind("<FocusIn>", lambda e: self.map_name.configure(fg=T.TEXT))
        self.map_name.bind("<FocusOut>", lambda e: self.map_name.configure(fg=T.DIM))
        self.map_row = self.map_name
        self._map_id = ""

        # A raised pick row on the session card: one clear fill step, no
        # outline, so it reads as an inset instead of a second box.
        mini_fill = T.RAISED
        # The pick's inset sizes from its two lines, not from a guessed
        # constant: at 150% the name is 30 px and the file's line 23, so a
        # fixed 54 cut five pixels off the file and a fixed 56 still cut
        # three. The height follows the two fonts it carries.
        name_line = T.font(T.LABEL, "bold").metrics("linespace") + 2
        file_line = T.font(T.SMALL).metrics("linespace") + 2
        card = self.mini_card = T.Panel(
            b, fill=mini_fill, border=None, radius=T.RADIUS_INSET, pad=4,
            bg=T.SURFACE, height=max(54, 8 + name_line + file_line + 2))
        card.pack(fill="x", pady=(8, 0))
        inner = card.body
        avatar = self.avatar = tk.Canvas(inner, width=36, height=36,
                                        bg=mini_fill, highlightthickness=0,
                                        bd=0)
        avatar.pack(side="left")
        # The pick's own face, not the app's mark: a card that says «Darryl»
        # over the brand reads as a mock-up. The mark stays when the art is
        # missing, so a slot is never blank.
        self._face = None
        self._face_id = ""
        self._draw_face()
        names = tk.Frame(inner, bg=mini_fill)
        names.pack(side="left", padx=(10, 0), fill="y")
        self.brawler = tk.Label(names, text=app.pick.name, bg=mini_fill,
                                fg=T.TEXT,
                                font=T.font(T.LABEL, "bold"), anchor="w")
        self.brawler.pack(anchor="w")
        self.playstyle = tk.Label(names, text=os.path.basename(app.playstyle_file),
                                  bg=mini_fill, fg=T.DIM, font=T.font(T.SMALL),
                                  anchor="w")
        self.playstyle.pack(anchor="w")
        self._playstyle_shown = True
        inner.bind("<Configure>", self._fit_playstyle)
        goals = tk.Frame(inner, bg=mini_fill)
        goals.pack(side="right")
        self.goals = tk.Label(goals, text="0", bg=mini_fill, fg=T.TEXT,
                              font=T.font(T.TITLE, "bold"))
        self.goals.pack(side="left")
        self.goal_word = tk.Label(goals, text=app.t("session.goals"),
                                  bg=mini_fill, fg=T.DIM,
                                  font=T.font(T.EYEBROW, "bold"))
        self.goal_word.pack(side="left", padx=(5, 0))

        # width=1: the card's width decides, not the canvas default.
        self.progress = tk.Canvas(b, height=4, width=1, bg=T.SURFACE,
                                  highlightthickness=0, bd=0)
        self.progress.pack(fill="x", pady=(4, 0))
        self.progress.bind("<Configure>", lambda e: self._draw_progress())
        self._progress = 0.0
        self._progress_now = 0.0
        self._progress_job = None

        self.note = tk.Label(b, text=app.t("session.note"),
                             bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.note.pack(side="bottom", fill="x", pady=(5, 0))
        self.buttons = tk.Frame(b, bg=T.SURFACE)
        self.buttons.pack(side="bottom", fill="x", pady=(6, 0))
        self.start_btn = T.Button(self.buttons, app.t("home.start"), app.start,
                                  width=116,
                                  height=T.BUTTON_H, icon_name="play",
                                  bg=T.SURFACE)
        self.start_btn.pack(side="left")
        # The two ghost actions are peers: one width, so the row reads as
        # Start and two equal alternatives instead of three sizes.
        self.pause_btn = T.Button(self.buttons, app.t("action.pause"),
                                  app.toggle_pause, variant="ghost",
                                  width=self.GHOST_W, height=T.BUTTON_H,
                                  icon_name="pause", bg=T.SURFACE)
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = T.Button(self.buttons, app.t("home.stop"),
                                 self._stop_or_close, variant="ghost",
                                 width=self.GHOST_W, height=T.BUTTON_H,
                                 icon_name="stop", bg=T.SURFACE)
        self.stop_btn.pack(side="left", padx=(8, 0))
        # The key is an inset like the one on Home, not a lowercase word:
        # the two shortcuts are the same control and read the same way.
        self.space_hint = tk.Label(
            self.buttons, text=app.t("session.space_hint"), bg=T.SURFACE,
            fg=T.DIM, font=T.font(T.EYEBROW))
        # The key is a control and keeps its own size; the sentence beside
        # it is prose and goes when the row cannot hold both. The key is
        # packed first, so the packer reserves its width instead of cutting
        # the last widget in the row.
        self.space_key = T.Keycap(
            self.buttons, app.t("session.space").lower(),
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.space_key.pack(side="right", pady=(2, 0))
        self.space_hint.pack(side="right", padx=(0, 4), pady=(2, 0))
        self._hint_shown = True
        self.buttons.bind("<Configure>", self._fit_shortcut)
        self.bind("<Configure>", self._fit_note)
        # The first paint is an idle shell too: Pause and Stop are built for
        # a session that does not exist yet, so the card starts them off.
        self.set_live(False)

    def _stop_or_close(self):
        """Stop a live run; close the app when the run cannot be stopped."""
        if not self.app.primary_action():
            self.app.stop()

    def _fit_playstyle(self, event):
        """The file name goes before it is cut through the middle."""
        # The name keeps its own line, so the file keeps its own line: a
        # three-quarter share was enough to show it and not to fit it.
        room = event.height - self.brawler.winfo_reqheight()
        want = room >= self.playstyle.winfo_reqheight()
        if want == self._playstyle_shown:
            return
        self._playstyle_shown = want
        if want:
            self.playstyle.pack(anchor="w")
        else:
            self.playstyle.pack_forget()

    def _fit_shortcut(self, event=None):
        """The key stays whole; the sentence beside it goes without room.

        At 150 % in Spanish the row is 11 px short. The key used to be the
        last widget packed, so the packer cut ESPACIO itself; the key is
        packed first now, and the prose is the one that gives way.
        """
        try:
            room = self.buttons.winfo_width()
            need = (self.start_btn.winfo_reqwidth()
                    + self.pause_btn.winfo_reqwidth()
                    + self.stop_btn.winfo_reqwidth() + 16
                    + self.space_key.winfo_reqwidth() + 4
                    + self.space_hint.winfo_reqwidth())
        except tk.TclError:
            return
        want = room >= need
        if want == self._hint_shown:
            return
        self._hint_shown = want
        if want:
            self.space_hint.pack(side="right", padx=(0, 4), pady=(2, 0))
        else:
            self.space_hint.pack_forget()

    def _fit_note(self, event):
        """The card folds its prose before the packer cuts a control.

        From the quietest line down: the clock's caption, the map's name,
        the note and the mode line. The buttons are never folded: at the
        1120x700 minimum at 150 % the packer used to cut their 30 px to
        26, and the card gives that room back by dropping a caption.
        """
        body = event.height - 2 * self.pad
        # The body's own lines first: the head, the state and the clock,
        # the pick, the progress and the buttons, with their gaps.
        row_h = max(self.state.winfo_reqheight(),
                    self.clock.winfo_reqheight())
        clock_h = max(self.state.winfo_reqheight(),
                      self.clock.winfo_reqheight()
                      + self.clock_note.winfo_reqheight())
        need = (self.head.winfo_reqheight() + 6 + row_h
                + 8 + self.mini_card.winfo_reqheight() + 4
                + self.progress.winfo_reqheight() + 6
                + self.buttons.winfo_reqheight())
        want_clock = body >= need + (clock_h - row_h)
        if want_clock != self._clock_shown:
            self._clock_shown = want_clock
            if want_clock:
                self.clock_note.pack(anchor="e")
            else:
                self.clock_note.pack_forget()
        if want_clock:
            need += clock_h - row_h
        map_h = self.map_row.winfo_reqheight() + 4
        want_map = body >= need + map_h
        if want_map != self._map_shown:
            self._map_shown = want_map
            if want_map:
                self.map_row.pack(fill="x", pady=(4, 0), before=self.mini_card)
            else:
                self.map_row.pack_forget()
        if want_map:
            need += map_h
        note_h = self.note.winfo_reqheight() + 5
        want = body >= need + note_h
        if want != self._note_shown:
            self._note_shown = want
            if want:
                self.note.pack(side="bottom", fill="x", pady=(5, 0),
                               before=self.buttons)
            else:
                self.note.pack_forget()
        if want:
            need += note_h
        # A mode line on the last pixels reads as a cut: the buttons need
        # breathing room under it, not only the space the line itself takes.
        sub_h = self.sub.winfo_reqheight() + 2
        want_sub = body >= need + sub_h + 8
        if want_sub != self._sub_shown:
            self._sub_shown = want_sub
            if want_sub:
                self.sub.pack(fill="x", pady=(2, 0), before=self.mini_card)
            else:
                self.sub.pack_forget()

    def _draw_face(self):
        """The pick's portrait on its tint, or the mark when it is missing."""
        avatar = self.avatar
        avatar.delete("all")
        T.rounded(avatar, 1, 1, 35, 35, 9, fill=T.ACCENT_TINT, outline="")
        if self._face is not None:
            avatar.create_image(18, 18, image=self._face)
        else:
            markart.draw(avatar, 24, 6, 6, color=markart.GOLD)

    def _name_state(self, text, tone):
        """Name a state at once and let its colour settle.

        The label is the session's primary state, so its words cannot wait
        for a fade; only the ink moves. A plain Tk root says no, and then
        the label takes the colour in one frame.
        """
        self.state.configure(text=text)
        fade = getattr(self, "_state_fade", None)
        if fade is None:
            current = self.state.cget("fg")
            fade = self._state_fade = T.ColorFade(current, current, current)
            self._state_job = None
            self.bind("<Destroy>", self._stop_state_fade, add="+")
        fade.to(tone, tone, tone)
        if not getattr(self.app, "animations", False):
            fade.finish()
            self.state.configure(fg=tone)
            return
        if self._state_job is None:
            self._state_job = self.after(16, self._state_step)

    def _state_step(self):
        self._state_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        fade = getattr(self, "_state_fade", None)
        if not alive or fade is None:
            return
        if fade.step():
            self.state.configure(fg=fade.shown[0])
        if fade.left and self._state_job is None:
            self._state_job = self.after(16, self._state_step)

    def _stop_state_fade(self, _event=None):
        job, self._state_job = getattr(self, "_state_job", None), None
        T.cancel(self, job)
        fade = getattr(self, "_state_fade", None)
        if fade is not None:
            fade.finish()
        clock, self._progress_job = getattr(self, "_progress_job", None), None
        T.cancel(self, clock)

    def set_state(self, key, tone=None):
        """The status line in the app's words; `tone` colours it."""
        self._name_state(self.app.t(key), tone or T.TEXT)

    def set_badge(self, key, tone=None, fill=None, border=None):
        """The badge through its key, so no call site writes a literal."""
        self.badge.set(self.app.t(key), tone=tone or T.MUTED, fill=fill,
                       border=border)

    def set_mode(self, mode):
        # The win condition in the reader's words: a card that says
        # «mode.brawl_ball.win» is showing its translation key.
        self.sub.configure(text=fit("%s \u00b7 %s" % (
            mode.name, self.app.t(mode.win)), 540, T.SMALL))

    def set_brawler(self, pick):
        """The pick's name and its face: the card shows who plays."""
        self.brawler.configure(text=pick.name)
        if pick.id == self._face_id:
            return
        self._face_id = pick.id
        self._face = self.app.portrait(pick.id, 34)
        self._draw_face()

    def set_map(self, map_id):
        """The real map of this session, its render and its name."""
        if map_id == self._map_id:
            return
        self._map_id = map_id or ""
        self.header_map.set_map(self._map_id)
        name = ""
        if self._map_id:
            found = mapdata.by_id(self._map_id)
            name = found.name if found is not None else self._map_id
        self.map_name.configure(text=fit(name, 300, T.EYEBROW))

    def set_playstyle(self, label):
        self.playstyle.configure(text=fit(label, 240, T.SMALL))

    def set_clock(self, text, fraction):
        """The clock names the second, its bar eases to it."""
        self.clock.configure(text=text)
        self._progress = max(0.0, min(1.0, fraction))
        if not getattr(self.app, "animations", False):
            self._progress_now = self._progress
            clock, self._progress_job = self._progress_job, None
            T.cancel(self, clock)
            self._draw_progress()
            return
        if self._progress_job is None:
            self._progress_job = self.after(16, self._glide_progress)

    def _glide_progress(self):
        self._progress_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            return
        gap = self._progress - self._progress_now
        if abs(gap) < 0.003:
            self._progress_now = self._progress
        else:
            self._progress_now += gap * 0.28
        self._draw_progress()
        if self._progress_now != self._progress and self._progress_job is None:
            self._progress_job = self.after(16, self._glide_progress)

    def set_goals(self, goals):
        self.goals.configure(text=str(goals))
        self.goal_word.configure(
            text=self.app.t("session.goal" if goals == 1 else "session.goals"))

    def _draw_progress(self):
        cv = self.progress
        cv.delete("all")
        w = cv.winfo_width()
        if w <= 2:
            return
        T.rounded(cv, 0, 1, w, 5, 2, fill=T.SURFACE3, outline="")
        if self._progress_now > 0.01:
            T.rounded(cv, 0, 1, max(3, w * self._progress_now), 5, 2,
                      fill=T.ACCENT, outline="")

    def set_stopping(self):
        """The session is leaving: one state on the card, like the pill."""
        self._name_state(self.app.t("state.stopping"), T.ACCENT)
        self.badge.set(self.app.t("badge.stopping"), tone=T.ACCENT,
                       fill=T.ACCENT_TINT,
                       border=T.mix(T.LINE, T.ACCENT, 0.4))
        self.start_btn.set_enabled(False)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)

    def set_live(self, live: bool):
        self._live = bool(live)
        if live:
            self.note.configure(text=self.app.t("session.note"), fg=T.DIM)
        # P has nothing to hold before the session starts: the card names
        # the one key an idle shell answers, and both pages agree.
        self.space_hint.configure(
            text=self.app.t("home.space" if live
                             else "session.space_hint"))
        if not live:
            self._paused = False
        self._name_state(self.app.t("home.running") if live
                        else self.app.t("home.ready"), T.TEXT)
        self.badge.set(self.app.t("badge.live") if live
                       else self.app.t("badge.idle"),
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The card's badge repeats the top pill while there is no session:
        # Ready is the card's one word for an idle shell, so the badge
        # returns with the session it names.
        if live:
            if not self.badge.winfo_manager():
                self.badge.pack(side="right")
        else:
            self.badge.pack_forget()
        self.start_btn.set_enabled(not live)
        self.stop_btn.set_enabled(live)
        self.pause_btn.set_enabled(live)
        if live:
            self.stop_btn.set_label(self.app.t("home.stop"), "stop")
        if not live:
            self.pause_btn.set_label(self.app.t("action.pause"), "pause")
        elif self._paused:
            # A tick must not relabel a held clock as running.
            self.set_paused(True)

    def set_result(self, result: str, ended: bool = False, pending: bool = False,
                   failed: bool = False, summary: dict | None = None):
        """A finished sandbox match leaves its result on the card.

        `open` with `ended` is a clock timeout with no decidable winner: the
        match is over, but it is not a loss. Without `ended` it is an early
        Stop and the card simply goes back to Ready. A failed engine owns the
        card just as it owns the top status: Retrying while a retry is queued,
        Failed when it is not.
        """
        if result not in ("win", "loss", "open"):
            result = "open"
        # One row per terminal state: (text, text colour, badge, badge tone,
        # badge fill, badge border). The buttons and the pending-next tail are
        # the same for all of them, so they are written once below.
        if failed:
            row = (self.app.t("state.retrying") if pending
                   else self.app.t("state.failed"),
                   T.ACCENT if pending else T.BAD,
                   self.app.t("badge.retry") if pending
                   else self.app.t("badge.fail"),
                   T.ACCENT if pending else T.BAD,
                   T.ACCENT_TINT if pending else T.mix(T.SURFACE, T.BAD, 0.10),
                   (T.mix(T.LINE, T.ACCENT, 0.4) if pending
                    else T.mix(T.LINE, T.BAD, 0.35)))
        elif result == "open" and not ended:
            # An early Stop returns to Ready; an engine failure with auto-next
            # on is a Retry, and the same Stop button cancels the wait.
            row = (self.app.t("state.retrying") if pending
                   else self.app.t("home.ready"),
                   T.ACCENT if pending else T.TEXT,
                   self.app.t("badge.retry") if pending
                   else self.app.t("badge.idle"),
                   T.ACCENT if pending else T.MUTED,
                   T.ACCENT_TINT if pending else T.SURFACE2,
                   T.mix(T.LINE, T.ACCENT, 0.4) if pending else T.LINE)
        elif result == "open":
            row = (self.app.t("state.open"), T.MUTED, self.app.t("badge.open"),
                   T.MUTED, T.SURFACE2, T.LINE)
        else:
            color = T.OK if result == "win" else T.BAD
            row = (self.app.t("state.won") if result == "win"
                   else self.app.t("state.lost"), color,
                   self.app.t("badge.win") if result == "win"
                   else self.app.t("badge.loss"), color,
                   T.mix(T.SURFACE, color, 0.10),
                   T.mix(T.LINE, color, 0.35))
        text, fg, badge, tone, fill, border = row
        self._name_state(text, fg)
        self.badge.set(badge, tone=tone, fill=fill, border=border)
        numbers = record_numbers(self.app, summary or {})
        self.note.configure(text=numbers or self.app.t("session.note"),
                            fg=T.DIM)
        self.start_btn.set_enabled(True)
        self.stop_btn.set_enabled(False)
        self.pause_btn.set_enabled(False)
        self.pause_btn.set_label(self.app.t("action.pause"), "pause")
        self.set_pending_next(pending)

    def set_pending_next(self, pending: bool):
        """During the auto-next wait, Stop means cancel the next match."""
        if pending:
            self.stop_btn.set_enabled(True)
            self.stop_btn.set_label(self.app.t("action.cancel"), "stop")
        elif not self._live:
            self.stop_btn.set_enabled(False)
            self.stop_btn.set_label(self.app.t("home.stop"), "stop")

    def set_paused(self, paused: bool):
        """Pause is a state, not a second stop: the world holds its clock."""
        if not self._live:
            return
        self._paused = bool(paused)
        if paused:
            self._name_state(self.app.t("home.paused"), T.ACCENT)
            self.badge.set(self.app.t("badge.paused"), tone=T.ACCENT,
                           fill=T.ACCENT_TINT,
                           border=T.mix(T.LINE, T.ACCENT, 0.4))
            self.pause_btn.set_label(self.app.t("action.resume"), "play")
        else:
            self._name_state(self.app.t("home.running"), T.TEXT)
            self.badge.set(self.app.t("badge.live"), tone=T.OK,
                           fill=T.mix(T.SURFACE, T.OK, 0.10),
                           border=T.mix(T.LINE, T.OK, 0.35))
            self.pause_btn.set_label(self.app.t("action.pause"), "pause")


