"""The first screen: the stage, the mode and the one button."""
from __future__ import annotations

import os
import tkinter as tk

from .. import theme as T
from ..brawlers import ROLE_COLOR
from ..modes import MODES, get
from ..ui_hero import HeroStage, HomeBackdrop
from ..ui_tokens import (
    HOME_GAP,
    HOME_HERO_W,
    HOME_PAD,
    HOME_STAGE_W,
)


class HomePage(tk.Frame):
    """The whole app in one screen: a lit stage, a mode and one button.

    The dashboard answers every question at once, which is what an operator
    wants and what a new user cannot read. This page answers the only question
    that matters first: what does pressing this do, and what is it doing now.
    """

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app

        self.backdrop = HomeBackdrop(self)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)

        # A wide control deck instead of a tall card: the stage owns the
        # left half (who plays) and the controls the right (which mode and
        # the one button), so the first screen reads in one glance. The
        # backdrop puts its copper light behind the stage and its cool one
        # behind the controls.
        hero = T.Panel(self, fill=T.SURFACE,
                       border=T.mix(T.LINE, T.ACCENT, 0.26),
                       radius=T.RADIUS_HERO, pad=HOME_PAD, bg=T.STAGE)
        hero.place(relx=0.5, rely=0.5, anchor="center", width=HOME_HERO_W)
        self.hero = hero
        body = hero.body
        columns = tk.Frame(body, bg=T.SURFACE)
        columns.pack(fill="both", expand=True)
        left = tk.Frame(columns, bg=T.SURFACE)
        left.pack(side="left", fill="y", anchor="n")
        right = tk.Frame(columns, bg=T.SURFACE)
        right.pack(side="left", fill="y", anchor="n", padx=(HOME_GAP, 0))

        self.stage = HeroStage(left, app)
        self.stage.pack(fill="x")
        T.label(left, self.app.t("home.tagline"), size=T.BODY, fg=T.MUTED,
                wraplength=HOME_STAGE_W, justify="center",
                anchor="center").pack(pady=(8, 0))

        # The pick sits on the column's foot, so both columns end together
        # at every scale.
        pick = tk.Frame(left, bg=T.SURFACE)
        pick.pack(side="bottom", pady=(12, 0))
        self.pick_avatar = tk.Canvas(pick, width=32, height=32, bg=T.SURFACE,
                                     highlightthickness=0, bd=0)
        self.pick_avatar.pack(side="left")
        names = tk.Frame(pick, bg=T.SURFACE)
        names.pack(side="left", padx=(8, 0))
        self.pick_name = T.label(names, "", size=T.BODY, weight="bold", fg=T.TEXT,
                                 bg=T.SURFACE)
        self.pick_name.pack(anchor="w")
        self.pick_file = T.label(names, "", size=T.EYEBROW, fg=T.DIM, bg=T.SURFACE)
        self.pick_file.pack(anchor="w")
        self._pick_photo = None

        # A raised switch on a card does not need its own outline: RAISED
        # lifts it one clear step (1.19:1) instead of the 1.07:1 that read as
        # flat, and a line would make the hero read as two boxes.
        mode_fill = T.RAISED
        mode_card = T.Panel(right, fill=mode_fill, border=None,
                            pad=4, bg=T.SURFACE)
        mode_card.pack(fill="x")
        row = tk.Frame(mode_card.body, bg=mode_fill)
        row.pack()
        T.IconButton(row, "chevron_left", lambda: self.step_mode(-1),
                     size=30, bg=mode_fill).pack(side="left")
        self.mode_icon = tk.Canvas(row, width=30, height=30, bg=mode_fill,
                                   highlightthickness=0, bd=0)
        self.mode_icon.pack(side="left", padx=(6, 2))
        self.mode_lbl = T.label(row, "", size=T.TITLE, weight="bold", fg=T.TEXT,
                                bg=mode_fill)
        self.mode_lbl.pack(side="left", padx=4)
        T.IconButton(row, "chevron", lambda: self.step_mode(1),
                     size=30, bg=mode_fill).pack(side="left")
        mode_card.fit()

        self.status = T.Pill(right, self.app.t("home.ready"), tone=T.MUTED,
                             bg=T.SURFACE)
        self.status.pack(pady=(10, 10))

        self.button = T.Button(right, self.app.t("home.start"), self.app.toggle,
                               variant="primary", width=HOME_STAGE_W, height=56,
                               icon_name="play", font_size=T.TITLE,
                               bg=T.SURFACE)
        self.button.pack()

        # The sandbox line stays under the button: the one promise a new
        # user must read before pressing it. It is a limit, not an action,
        # so the shield and the quiet ink keep the copper for Start.
        sandbox = tk.Frame(right, bg=T.SURFACE)
        sandbox.pack(pady=(9, 0))
        shield = T.IconSlot(sandbox, "safe", size=13, color=T.DIM,
                            bg=T.SURFACE)
        shield.pack(side="left", anchor="n")
        T.label(sandbox, self.app.t("home.sandbox"), size=T.EYEBROW,
                fg=T.MUTED, wraplength=HOME_STAGE_W - 24,
                justify="left").pack(side="left", padx=(6, 0))

        # The secondary row sits on the deck's foot, so both columns end
        # together at every scale.
        advanced = tk.Frame(right, bg=T.SURFACE, cursor="hand2")
        advanced.pack(side="bottom", pady=(12, 0))
        link = T.label(advanced, self.app.t("home.advanced"),
                       size=T.BODY, fg=T.DIM, bg=T.SURFACE)
        link.pack()

        hints = tk.Frame(right, bg=T.SURFACE)
        hints.pack(side="bottom", pady=(9, 0))
        tk.Label(hints, text=self.app.t("key.space"), bg=T.SURFACE2, fg=T.MUTED,
                 font=T.font(T.EYEBROW, face=T.MONO), padx=5, pady=1).pack(
                     side="left", anchor="n", pady=(2, 0))
        # The deck is a fixed 300 px: at 150% the key line wraps under
        # itself instead of running out of the card.
        T.label(hints, self.app.t("home.space"), size=T.EYEBROW,
                fg=T.DIM, wraplength=HOME_STAGE_W - 86,
                justify="left").pack(side="left", anchor="n", padx=(6, 0),
                                     pady=(2, 0))

        def open_advanced(_event=None):
            self.app.show_page("dashboard")
            return "break"

        def mark(on):
            link.configure(fg=T.ACCENT if on else T.DIM)

        advanced.configure(takefocus=True)
        for widget in (advanced, link):
            widget.bind("<Button-1>", open_advanced)
            widget.bind("<Enter>", lambda e: mark(True))
            widget.bind("<Leave>", lambda e: mark(False))
        # It is a link, not a canvas, so its focus cue is the copper the
        # mouse already gets, and Space follows it like a click.
        advanced.bind("<FocusIn>", lambda e: mark(True))
        advanced.bind("<FocusOut>", lambda e: mark(False))
        advanced.bind("<space>", open_advanced)
        advanced.bind("<Return>", open_advanced)

        hero.fit()
        self.sync()

    def step_mode(self, delta: int):
        ids = [mode.id for mode in MODES.values()]
        try:
            index = ids.index(self.app.mode_id)
        except ValueError:
            index = 0
        self.app.set_mode(ids[(index + delta) % len(ids)])
        self.sync()

    def on_show(self):
        self.stage.resume()
        self.sync()

    def on_hide(self):
        self.stage.pause()

    def _draw_mode_icon(self, mode):
        self.mode_icon.delete("all")
        T.rounded(self.mode_icon, 0, 0, 29, 29, 9,
                  fill=T.mix(T.SURFACE2, T.ACCENT, 0.10),
                  outline=T.mix(T.LINE, T.ACCENT, 0.18))
        T.icon(self.mode_icon, T.OBJECTIVE_ICONS.get(mode.objective, "target"),
               15, 15, size=16, color=T.ACCENT, width=1.5)

    def _draw_pick(self, brawler):
        self.pick_avatar.delete("all")
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.pick_avatar, 0, 0, 31, 31, 9,
                  fill=T.mix(T.SURFACE2, color, 0.20),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 26)
        if photo is not None:
            self.pick_avatar.create_image(16, 16, image=photo)
            self._pick_photo = photo
        else:
            self.pick_avatar.create_text(16, 16, text=brawler.initials,
                                         fill=color, font=T.font(T.BODY, "bold"))

    def sync(self):
        """One repaint from the app's own state, never a second copy of it."""
        running = self.app.runner is not None
        # A paused session is still a session (Stop, not Start), and it is
        # not a live one: the chip must not breathe green over a held clock.
        paused = running and bool(getattr(self.app, "paused", False))
        self.stage.set_live(running and not paused)
        self.button.set_label(self.app.t("home.stop") if running
                              else self.app.t("home.start"),
                              "stop" if running else "play")
        if paused:
            self.status.set(self.app.t("home.paused"), tone=T.ACCENT,
                            fill=T.ACCENT_TINT,
                            border=T.mix(T.LINE, T.ACCENT, 0.4))
        elif running:
            self.status.set(self.app.t("home.running"), tone=T.OK,
                            fill=T.mix(T.SURFACE, T.OK, 0.10),
                            border=T.mix(T.LINE, T.OK, 0.35))
        else:
            # At rest the Home says what the pill says: after a failure the
            # hero said «Listo» while the top of the app said «Fallida».
            pill = self.app.status_pill
            self.status.set(pill.text, tone=pill.tone,
                            fill=pill.fill or T.SURFACE,
                            border=pill.border or T.LINE_SOFT)
        mode = get(self.app.mode_id)
        self.mode_lbl.configure(text=mode.name)
        self._draw_mode_icon(mode)
        pick = getattr(self.app, "pick", None)
        if pick is not None:
            self.pick_name.configure(text=pick.name)
            self.pick_file.configure(
                text=os.path.basename(self.app.playstyle_file))
            self._draw_pick(getattr(pick, "brawler", pick))
        else:
            self.pick_name.configure(text="")
            self.pick_file.configure(text="")
            self._pick_photo = None
