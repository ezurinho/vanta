"""The coach: the wins, the form and what it learned."""
from __future__ import annotations

import tkinter as tk

from ...core import coach as coach_core
from ...core.brawlers import BY_ID, ROLE_COLOR
from ...core.modes import MODES as MODE_TABLE
from .. import folds
from .. import theme as T
from ..ui_section import card_title
from ..ui_shell import EmptyState, PageHeader
from ..ui_tokens import (
    GUTTER,
    GUTTER_X,
    fmt_count,
    fmt_duration,
    local_role,
)
from ..ui_widgets import (
    CoachRow,
    FormStrip,
)


class TrendSpark(tk.Canvas):
    """A flat win-rate sparkline: one point per window of decided matches."""

    def __init__(self, master, *, bg=None):
        bg = T.SURFACE if bg is None else bg
        super().__init__(master, width=64, height=16, bg=bg,
                         highlightthickness=0, bd=0)
        self._points: list = []
        self._enough = False
        self.bind("<Configure>", lambda e: self._draw())

    def set_data(self, trend):
        trend = trend if isinstance(trend, dict) else {}
        self._points = list(trend.get("points") or [])
        self._enough = bool(trend.get("enough"))
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 2:
            w = int(float(self.cget("width")))
        if h <= 2:
            h = int(float(self.cget("height")))
        if w <= 2 or h <= 2 or len(self._points) < 2:
            return
        pad = 3.0
        span = max(1, len(self._points) - 1)
        coords = []
        for index, point in enumerate(self._points):
            rate = max(0.0, min(1.0, float(point.get("rate") or 0.0)))
            x = pad + (w - 2 * pad) * index / span
            y = h - pad - (h - 2 * pad) * rate
            coords.extend((x, y))
        color = T.ACCENT if self._enough else T.DIM
        self.create_line(*coords, fill=color, width=1.5, smooth=False)
        last_x, last_y = coords[-2], coords[-1]
        self.create_oval(last_x - 2.5, last_y - 2.5, last_x + 2.5,
                         last_y + 2.5, fill=color, outline="")


class ProfilePage(tk.Frame):
    """The coach: what the bot actually learned from its sessions."""

    def __init__(self, master, app):
        super().__init__(master, bg=T.STAGE)
        self.app = app
        pad = GUTTER
        gx = GUTTER_X
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self.header = PageHeader(self, app.t("page.profile.sub"))
        self.header.grid(row=0, column=0, sticky="ew", padx=gx,
                         pady=(pad, T.GAP_ROW))
        self.badge = T.Pill(self.header.right, app.t("profile.badge"), tone=T.OK)
        self.badge.pack(side="right")

        stats = tk.Frame(self, bg=T.STAGE)
        self.header.body_grid(stats, sticky="ew", padx=gx, bottom=0)
        for index in range(5):
            stats.grid_columnconfigure(index * 2, weight=1, uniform="pstat")
            if index:
                stats.grid_columnconfigure(index * 2 - 1, minsize=T.GAP_CARD)
        self.cards = {}
        for index, (key, label_text) in enumerate((
                ("sessions", app.t("profile.sessions")),
                ("won", app.t("profile.won")),
                ("goals", app.t("profile.goals")),
                ("win", app.t("profile.win")),
                ("time", app.t("profile.time")))):
            card = T.StatCard(stats, label_text, "0",
                              icon_name=T.METRIC_ICONS[key])
            card.grid(row=0, column=index * 2, sticky="nsew")
            self.cards[key] = card
        stats.bind("<Configure>", lambda e: T.fit_stat_row(self.cards.values()))
        stats.grid_rowconfigure(0, minsize=78, weight=0)
        self.stats = stats

        self.record_note = tk.Label(
            self, text=app.t("profile.no_matches"),
            bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.record_note.grid(row=2, column=0, sticky="ew", padx=gx,
                              pady=(T.GAP_SECTION, 0))

        body = tk.Frame(self, bg=T.STAGE)
        self.body = body
        # The form keeps the page's section gap above the foot: without it
        # the cards ended seven pixels lower than every other page.
        body.grid(row=3, column=0, sticky="nsew", padx=gx,
                  pady=(T.GAP_CONTROL, T.GAP_SECTION))
        body.grid_columnconfigure(0, weight=4, uniform="coach")
        body.grid_columnconfigure(1, weight=6, uniform="coach")
        body.grid_rowconfigure(0, weight=1)

        left_col = tk.Frame(body, bg=T.STAGE)
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, T.GAP_CARD // 2))
        form = T.Panel(left_col, pad=T.PAD_TIGHT)
        form.pack(fill="x")
        card_title(form.body, app.t("profile.form"))
        note_row = tk.Frame(form.body, bg=T.SURFACE)
        note_row.pack(fill="x", pady=(0, 5))
        self._note_row = note_row
        self.form_note = tk.Label(note_row, text="", bg=T.SURFACE, fg=T.DIM,
                                  font=T.font(T.EYEBROW), anchor="w")
        self.form_note.pack(side="left", fill="x", expand=True)
        self.trend_label = tk.Label(note_row, text="", bg=T.SURFACE, fg=T.DIM,
                                    font=T.font(T.EYEBROW), anchor="e")
        self.trend_label.pack(side="right", padx=(T.GAP_ROW, 0))
        self.trend_spark = TrendSpark(note_row)
        self.trend_spark.pack(side="right", padx=(T.GAP_CONTROL, 0))
        self._trend_spark_shown = True
        self._trend_label_shown = True
        note_row.bind("<Configure>", self._fit_trend_row, add="+")
        self.form = FormStrip(form.body, height=30)
        self.form.pack(fill="x")
        legend = tk.Frame(form.body, bg=T.SURFACE)
        legend.pack(fill="x", pady=(7, 0))
        for text, color in ((app.t("profile.win_legend"), T.OK),
                            (app.t("profile.loss_legend"), T.BAD),
                            (app.t("profile.open_legend"), T.SURFACE3)):
            dot = tk.Canvas(legend, width=8, height=8, bg=T.SURFACE,
                            highlightthickness=0)
            dot.pack(side="left")
            T.rounded(dot, 1, 1, 7, 7, 2, fill=color, outline="")
            tk.Label(legend, text=text, bg=T.SURFACE, fg=T.DIM,
                     font=T.font(T.EYEBROW)).pack(side="left", padx=(T.GAP_ROW, T.GAP_CONTROL))
        self.legend = legend
        self.legend_last = tk.Label(
            legend, text=app.t("profile.last") % 25, bg=T.SURFACE,
            fg=T.DIM, font=T.font(T.EYEBROW))
        self.legend_last.pack(side="right")
        self._legend_last_shown = True
        legend.bind("<Configure>", self._fit_legend, add="+")

        best = T.Panel(left_col, pad=T.PAD_TIGHT)
        best.pack(fill="x", pady=(T.GAP_CONTROL, 0))
        card_title(best.body, app.t("profile.best"))
        row = tk.Frame(best.body, bg=T.SURFACE)
        row.pack(fill="x", pady=(3, 0))
        self.best_tile = tk.Canvas(row, width=46, height=46, bg=T.SURFACE,
                                   highlightthickness=0)
        self.best_tile.pack(side="left")
        # The rate reserves its width before the name column expands: the
        # old order let the name eat the rate's last pixels at 150%.
        self.best_rate = tk.Label(row, text="\u2014", bg=T.SURFACE,
                                  fg=T.ACCENT,
                                  font=T.font(T.METRIC, "bold", face=T.MONO),
                                  anchor="e")
        self.best_rate.pack(side="right", padx=(T.GAP_CONTROL, 0))
        names = tk.Frame(row, bg=T.SURFACE)
        names.pack(side="left", padx=(10, 0), fill="x", expand=True)
        self.best_name = tk.Label(names, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                                  font=T.font(T.TITLE, "bold"), anchor="w")
        self.best_name.pack(anchor="w")
        self.best_role = tk.Label(names, text=app.t("profile.waiting"),
                                  bg=T.SURFACE, fg=T.DIM,
                                  font=T.font(T.EYEBROW), anchor="w")
        self.best_role.pack(anchor="w")

        edge = self.edge_panel = T.Panel(left_col, pad=T.PAD_TIGHT)
        edge.pack(fill="both", expand=True, pady=(T.GAP_CONTROL, 0))
        card_title(edge.body, app.t("profile.edge"))
        self.form_panel = form
        self.best_panel = best
        self._edge_state = "full"
        self._edge_copy_shown = True
        self.edge_copy = T.label(
            edge.body, app.t("profile.edge_copy"),
            T.SMALL, fg=T.MUTED, wraplength=280)
        self.edge_copy.pack(anchor="w", pady=(1, T.GAP_CARD // 2))
        self.edge_rows = []
        for label_text, value_text in (
                (app.t("profile.sample"), app.t("profile.sample_value")),
                (app.t("profile.ranking"), app.t("profile.ranking_value")),
                (app.t("profile.risk"), app.t("profile.risk_value")),
                (app.t("profile.pinned"), app.t("profile.pinned_value"))):
            line = tk.Frame(edge.body, bg=T.SURFACE)
            line.pack(fill="x", pady=2)
            self.edge_rows.append(line)
            T.label(line, label_text, T.EYEBROW, fg=T.DIM).pack(side="left")
            T.label(line, value_text, T.SMALL, fg=T.TEXT).pack(side="right")

        coach = T.Panel(body, pad=T.PAD_TIGHT)
        coach.grid(row=0, column=1, sticky="nsew", padx=(T.GAP_CARD // 2, 0))
        coach_head = tk.Frame(coach.body, bg=T.SURFACE)
        coach_head.pack(fill="x")
        title_wrap = tk.Frame(coach_head, bg=T.SURFACE)
        title_wrap.pack(side="left", fill="x", expand=True)
        card_title(title_wrap, app.t("profile.learned"))
        self.export_btn = T.Button(
            coach_head, app.t("brawlers.coach.export"), self._export_coach,
            variant="ghost", width=74, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.export_btn.pack(side="right")
        self.html_btn = T.Button(
            coach_head, app.t("profile.export_html"), self._export_coach_html,
            variant="ghost", width=52, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.html_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.pin_best_btn = T.Button(
            coach_head, app.t("brawlers.coach.pin"), self._pin_coach_best,
            variant="ghost", width=86, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.coach_note = tk.Label(
            coach.body, text=app.t("profile.coach_note"),
            bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.coach_note.pack(fill="x", pady=(0, T.GAP_CARD // 2))
        # Wrapped to the panel: at 150% the sentence was 13 px too wide for
        # the coach column and Tk cut it mid-word.
        self.coach_note.bind("<Configure>", lambda e: self.coach_note.configure(
            wraplength=max(200, e.width - 2)))
        self.rows = []
        for _ in range(6):
            self.rows.append(CoachRow(coach.body, app))
        # Six empty rows are not a page: the grid stays hidden until it has
        # something to say, and the empty block takes its place.
        self.empty = EmptyState(
            coach.body, "profile", app.t("empty.coach.title"),
            app.t("empty.coach.hint"), bg=T.SURFACE,
            action=app.t("empty.start"), command=self.app.start)
        self._rows_shown = False
        self.coach_foot = tk.Label(coach.body, text="", bg=T.SURFACE, fg=T.DIM,
                                   font=T.font(T.EYEBROW), anchor="w")
        self.coach_foot.pack(side="bottom", fill="x", pady=(T.GAP_ROW, 0))
        # An empty foot is not a line: it was asking 38 px and being cut to
        # ten under the coach. It packs back when a session gives it words.
        self.coach_foot.pack_forget()
        edge.fit()
        self._edge_full_req = edge.body.winfo_reqheight() + 2 * edge.pad
        self._form_shown = True
        # Bound only once everything it measures exists: edge.fit() runs an
        # idle pass, and a Configure delivered there must not find half a page.
        left_col.bind("<Configure>", self._fit_edge)
        for panel in (form, best, coach):
            panel.fit()

        note = tk.Label(self, text=self.app.t("profile.sandbox_note"),
                        bg=T.STAGE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        note.grid(row=4, column=0, sticky="ew", padx=gx,
                  pady=(T.GAP_SECTION, pad))
        # The disclaimer is prose, so it wraps to the page's column instead
        # of asking for a 961 px line inside an 842 px slot at 150%.
        note.bind("<Configure>", lambda e: T.rewrap(note, e.width - 2))
        self._note_line = note
        self._record_shown = True
        self._sandbox_shown = True
        self.bind("<Configure>", self._fit_record, add="+")

    def _fit_record(self, event=None):
        """The empty-state note is the first line to go at scaled density."""
        if event is not None and event.widget is not self:
            return
        if not self.winfo_exists():
            return
        want = not (T.is_scaled(self) and self.winfo_height() < 660)
        if want != self._record_shown:
            self._record_shown = want
            if want:
                self.record_note.grid(row=2, column=0, sticky="ew", padx=GUTTER_X,
                                      pady=(T.GAP_SECTION, 0))
            else:
                self.record_note.grid_remove()
        # The sandbox disclaimer is prose under the page. At scaled density
        # it is also the last 76 px: it goes with the empty-state note.
        if want == self._sandbox_shown:
            return
        self._sandbox_shown = want
        if want:
            self._note_line.grid(row=4, column=0, sticky="ew", padx=GUTTER_X,
                                 pady=(T.GAP_SECTION, GUTTER))
        else:
            self._note_line.grid_remove()

    def _fit_trend_row(self, event):
        """The sparkline and its label give way before the session count."""
        if event.width <= 1:
            return
        want_spark = event.width >= 300
        if want_spark != self._trend_spark_shown:
            self._trend_spark_shown = want_spark
            if want_spark:
                self.trend_spark.pack(side="right", padx=(T.GAP_CONTROL, 0))
            else:
                self.trend_spark.pack_forget()
        want_label = event.width >= 230
        if want_label != self._trend_label_shown:
            self._trend_label_shown = want_label
            if want_label:
                self.trend_label.pack(side="right", padx=(T.GAP_ROW, 0))
            else:
                self.trend_label.pack_forget()

    def _fit_legend(self, event):
        """The window count is the legend's last line: hide it before a cut."""
        if event.width <= 1:
            return
        need = (sum(child.winfo_reqwidth()
                    for child in self.legend.winfo_children())
                + 3 * 12 + 4)
        want = event.width >= need
        if want == self._legend_last_shown:
            return
        self._legend_last_shown = want
        if want:
            self.legend_last.pack(side="right")
        else:
            self.legend_last.pack_forget()

    def _fit_edge(self, event):
        """The edge keeps its numbers: the paragraph goes first, then the panel."""
        form_need = self.form_panel.winfo_reqheight() + 8
        best_need = self.best_panel.winfo_reqheight() + 8
        want_form = event.height >= form_need + best_need
        if want_form != self._form_shown:
            self._form_shown = want_form
            if want_form:
                self.form_panel.pack(fill="x", before=self.best_panel)
                self.best_panel.pack_configure(pady=(T.GAP_CONTROL, 0))
            else:
                self.form_panel.pack_forget()
                self.best_panel.pack_configure(pady=0)
        fixed = (form_need if want_form else 0) + best_need
        copy_h = self.edge_copy.winfo_reqheight() + 7
        state = folds.edge_state(event.height, fixed, self._edge_full_req,
                                 copy_h)
        if state == self._edge_state:
            return
        self._edge_state = state
        if state == "hidden":
            self.edge_panel.pack_forget()
            # The flag tracks the packed copy, not the last visible state:
            # a hidden panel must not claim its prose is on screen.
            if self._edge_copy_shown:
                self._edge_copy_shown = False
                self.edge_copy.pack_forget()
            return
        if not self.edge_panel.winfo_ismapped():
            self.edge_panel.pack(fill="both", expand=True, pady=(T.GAP_CONTROL, 0))
        want_copy = state == "full"
        if want_copy != self._edge_copy_shown:
            self._edge_copy_shown = want_copy
            if want_copy:
                self.edge_copy.pack(anchor="w", pady=(1, T.GAP_CARD // 2),
                                    before=self.edge_rows[0])
            else:
                self.edge_copy.pack_forget()
            self.edge_panel.fit()

    def _export_coach(self):
        if hasattr(self.app, "export_coach"):
            self.app.export_coach()

    def _export_coach_html(self):
        if hasattr(self.app, "export_coach_html"):
            self.app.export_coach_html()

    def _pin_coach_best(self):
        if hasattr(self.app, "pin_coach_best"):
            self.app.pin_coach_best()
            self.refresh()

    def _show_rows(self, show: bool):
        if show == self._rows_shown:
            return
        self._rows_shown = show
        for row_widget in self.rows:
            if show:
                row_widget.pack(fill="x", pady=(0, T.GAP_ROW))
            else:
                row_widget.pack_forget()

    def on_show(self):
        self.refresh()

    def refresh(self):
        summary = self.app.learning.summary()
        sessions = summary["sessions"]
        goals = summary["goals"]
        finished = summary["finished"]
        wins = summary["wins"]
        losses = summary["losses"]
        win_rate = summary["win_rate"]
        seconds = summary["seconds"]
        self.cards["sessions"].set(fmt_count(sessions))
        self.cards["won"].set(fmt_count(wins))
        self.cards["goals"].set(fmt_count(goals))
        self.cards["win"].set("%d%%" % round(win_rate * 100) if finished else "\u2014")
        self.cards["time"].set(fmt_duration(seconds))
        T.fit_stat_row(self.cards.values())
        if finished:
            parts = [self.app.t("profile.record", finished=finished,
                                 wins=wins, losses=losses,
                                 es="" if finished == 1 else "es")]
            streak = summary["streak"]
            if streak:
                parts.append(self.app.t("profile.streak", n=streak))
            self.record_note.configure(text="  \u00b7  ".join(parts))
        else:
            self.record_note.configure(text=self.app.t("profile.open"))
        self.form_note.configure(
            text=self.app.t("profile.no_sessions") if not sessions
            else self.app.t("profile.form_note") % (
                sessions, "" if sessions == 1 else "s",
                " \u00b7 %d-%d" % (wins, losses) if finished else ""))
        self.form.set_items(summary["recent"])
        trend = coach_core.win_trend(self.app.learning)
        self.trend_spark.set_data(trend)
        if trend["enough"] and trend["delta"] is not None:
            old = int(round(trend["points"][-2]["rate"] * 100))
            new = int(round(trend["points"][-1]["rate"] * 100))
            tone = T.OK if trend["delta"] > 0 else (T.BAD if trend["delta"] < 0 else T.DIM)
            self.trend_label.configure(
                text=self.app.t("profile.trend", old=old, new=new), fg=tone)
        elif trend["decided"]:
            self.trend_label.configure(
                text=self.app.t("profile.trend_need", n=trend["need"]), fg=T.DIM)
        else:
            self.trend_label.configure(text="", fg=T.DIM)
        base_note = self.app.t("profile.coach_note")
        note_lines = []
        last = getattr(self.app, "last_session_summary", None)
        if not isinstance(last, dict):
            last = self.app.settings.get("last_session_summary")
        if isinstance(last, dict) and int(last.get("matches") or 0) > 0:
            rate = last.get("win_rate")
            rate_text = ("%d%%" % round(rate * 100)) if rate is not None else "\u2014"
            parts = []
            for row in (last.get("brawlers") or [])[:3]:
                parts.append("%s %s" % (row.get("name") or row.get("id"),
                                         fmt_duration(row.get("seconds") or 0)))
            note_lines.append(self.app.t(
                "profile.last_session", matches=int(last.get("matches") or 0),
                rate=rate_text, goals=int(last.get("goals") or 0),
                brawlers=", ".join(parts) or "\u2014"))
        plan = coach_core.training_plan(self.app.learning, self.app.mode_id)
        if plan["has_plan"]:
            focus = plan["focus"]
            style = plan["style"]
            rate_text = "%d%%" % round((focus["win_rate"] or 0.0) * 100)
            if style is not None:
                note_lines.append(self.app.t(
                    "profile.focus", brawler=focus["name"],
                    wins=focus["wins"], losses=focus["losses"],
                    rate=rate_text, style=style["id"]))
            else:
                note_lines.append(self.app.t(
                    "profile.focus_plain", brawler=focus["name"],
                    wins=focus["wins"], losses=focus["losses"],
                    rate=rate_text))
        mode_pick = coach_core.mode_brawler_report(self.app.learning,
                                                   self.app.mode_id)
        if mode_pick["has_pick"]:
            item = mode_pick["pick"]
            known_mode = MODE_TABLE.get(str(self.app.mode_id or ""))
            note_lines.append(self.app.t(
                "profile.mode_pick",
                mode=known_mode.name if known_mode is not None
                else str(self.app.mode_id or "—"),
                brawler=item["name"], wins=item["wins"], losses=item["losses"],
                rate="%d%%" % round((item["win_rate"] or 0.0) * 100)))
        form = coach_core.form_comparison(self.app.learning)
        if form["enough"]:
            delta = int(round((form["delta_rate"] or 0.0) * 100))
            note_lines.append(self.app.t(
                "profile.form_compare", n=form["window"],
                new=int(round(form["recent"]["rate"] * 100)),
                old=int(round(form["prior"]["rate"] * 100)),
                delta="%+d%%" % delta))
        week = coach_core.weekly_recap(self.app.learning)
        if week["matches"]:
            rate_text = ("%d%%" % round(week["win_rate"] * 100)
                         if week["win_rate"] is not None else "\u2014")
            if week["enough"]:
                delta = int(round((week["delta_rate"] or 0.0) * 100))
                note_lines.append(self.app.t(
                    "profile.week", matches=week["matches"],
                    wins=week["wins"], losses=week["losses"],
                    rate=rate_text, goals=week["goals"],
                    old=int(round(week["prior"]["win_rate"] * 100)),
                    delta="%+d%%" % delta))
            else:
                note_lines.append(self.app.t(
                    "profile.week_plain", matches=week["matches"],
                    wins=week["wins"], losses=week["losses"],
                    rate=rate_text, goals=week["goals"]))
        modes = coach_core.mode_breakdown(self.app.learning)
        decided_modes = [row for row in modes["rows"]
                         if row["decided"] and row["win_rate"] is not None]
        if len(decided_modes) >= 2:
            parts = ["%s %d-%d (%s)" % (
                row["mode"], row["wins"], row["losses"],
                "%d%%" % round(row["win_rate"] * 100))
                for row in decided_modes[:3]]
            note_lines.append(self.app.t(
                "profile.modes", modes=" \u00b7 ".join(parts)))
        tilt = coach_core.tilt_guard(self.app.learning)
        if tilt["tilted"]:
            note_lines.append(self.app.t("profile.tilt", n=tilt["losing"]))
        best_time = coach_core.best_time_report(self.app.learning)
        if best_time["enough"] and best_time["best"] is not None:
            band = best_time["best"]
            note_lines.append(self.app.t(
                "profile.best_time", band=band["band"],
                rate="%d%%" % round((band["win_rate"] or 0.0) * 100),
                wins=band["wins"], losses=band["losses"]))
        streaks = coach_core.brawler_streaks(self.app.learning)
        if streaks["top"] is not None:
            top = streaks["top"]
            note_lines.append(self.app.t(
                "profile.streak_top", brawler=top["name"],
                n=top["best"], decided=top["decided"]))
        note_lines.append(base_note)
        self.coach_note.configure(text="\n".join(note_lines))

        progress = {row["id"]: row for row in
                    coach_core.brawler_progress(self.app.learning)["rows"]}
        best = summary["best"]
        if best is not None and hasattr(self.app, "learning"):
            if not self.pin_best_btn.winfo_manager():
                self.pin_best_btn.pack(side="right", padx=(0, T.GAP_CONTROL),
                                       before=self.export_btn)
        else:
            self.pin_best_btn.pack_forget()
        brawler = BY_ID.get(best["id"]) if best else None
        if best is None or brawler is None:
            self.best_name.configure(text="\u2014")
            self.best_role.configure(text=self.app.t("profile.waiting"))
            self.best_rate.configure(text="\u2014", fg=T.MUTED)
            self._draw_best_tile(None)
        else:
            color = ROLE_COLOR.get(brawler.role, T.ACCENT)
            self.best_name.configure(text=brawler.name)
            role_text = local_role(self.app, brawler.role)
            if best["finished"] >= 2:
                self.best_role.configure(
                    text=self.app.t("profile.best_record", role=role_text,
                                     wins=best["wins"], losses=best["losses"],
                                     n=best["finished"],
                                     es="" if best["finished"] == 1 else "es"))
                self.best_rate.configure(text="%d%%" % round(best["win_rate"] * 100),
                                         fg=color)
            else:
                self.best_role.configure(
                    text=self.app.t("profile.best_goals", role=role_text,
                                     goals=best["goals"],
                                     n=best["sessions"],
                                     es="" if best["sessions"] == 1 else "es",
                                     s="" if best["sessions"] == 1 else "s",
                                     es_g="" if best["goals"] == 1 else "es",
                                     s_g="" if best["goals"] == 1 else "s"))
                self.best_rate.configure(text="%d" % round(best["rate"]), fg=color)
            self._draw_best_tile(brawler)

        rows = summary["brawlers"][:6]
        use_wins = finished > 0
        if use_wins:
            top_metric = max((row["win_rate"] for row in rows
                              if row["finished"]), default=0.0) or 1.0
        else:
            top_metric = max((row["rate"] for row in rows), default=0.0) or 1.0
        for index, widget in enumerate(self.rows):
            if index >= len(rows):
                widget.clear()
                continue
            row = rows[index]
            brawler = BY_ID.get(row["id"])
            if brawler is None:
                widget.clear()
                continue
            if use_wins:
                fraction = (row["win_rate"] / top_metric
                            if row["finished"] else 0.0)
            else:
                fraction = row["rate"] / top_metric
            block = progress.get(row["id"])
            widget.set(index + 1, brawler, row["sessions"], row["goals"],
                       row["wins"], row["finished"], row["rate"],
                       row["win_rate"], fraction, use_wins,
                       block_done=(block["done"] if block else 0),
                       block_size=(block["block_size"] if block else 5))
        if rows:
            self.empty.pack_forget()
            self._show_rows(True)
            if not self.coach_foot.winfo_ismapped():
                self.coach_foot.pack(side="bottom", fill="x", pady=(T.GAP_ROW, 0))
            self.coach_foot.configure(
                text=self.app.t("profile.foot")
                     % (len(summary["brawlers"]),
                        "" if len(summary["brawlers"]) == 1 else "s",
                        self.app.t("profile.win_label") if use_wins
                        else self.app.t("profile.goals_label")))
        else:
            self._show_rows(False)
            # No rows leave the coach card with room the empty block can
            # take: filling it centres the invitation in the panel rather
            # than leaving the card as one sentence over a blank half.
            self.empty.pack(fill="both", expand=True, pady=(T.GAP_CARD // 2, 0))
            self.coach_foot.configure(text="")
            self.coach_foot.pack_forget()

    def _draw_best_tile(self, brawler):
        self.best_tile.delete("all")
        if brawler is None:
            T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                      fill=T.SURFACE2, outline=T.LINE_SOFT)
            T.icon(self.best_tile, "profile", 23, 23, size=18,
                   color=T.DIM, width=1.4)
            return
        color = ROLE_COLOR.get(brawler.role, T.ACCENT)
        T.rounded(self.best_tile, 0.5, 0.5, 45.5, 45.5, 10,
                  fill=T.mix(T.SURFACE2, color, 0.22),
                  outline=T.mix(T.LINE, color, 0.35))
        photo = self.app.portrait(brawler.id, 38)
        if photo is not None:
            self.best_tile.create_image(23, 23, image=photo)
            self._best_photo = photo
        else:
            self.best_tile.create_text(23, 23, text=brawler.initials, fill=color,
                                       font=T.font(T.TITLE, "bold"))
