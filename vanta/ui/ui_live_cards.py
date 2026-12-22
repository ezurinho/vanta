"""The live field card, its details and its readings."""
from __future__ import annotations

import re
import tkinter as tk
import tkinter.font as tkfont

from . import theme as T
from .ui_pitch import Pitch
from .ui_tokens import (
    fmt_ammo,
    fmt_pct,
    fmt_time,
)


class SituationCard(T.Panel):
    def __init__(self, master, app):
        # Same inset as SessionCard beside it, so both eyebrows start on one line.
        super().__init__(master)
        self.app = app
        self._footer_shown = True
        self._meters_shown = ()
        self._big_note_shown = True
        b = self.body
        head = self.head = tk.Frame(b, bg=T.SURFACE)
        head.pack(fill="x")
        T.card_heading(head, app.t("card.situation"), side="left")
        self.badge = T.Pill(head, app.t("badge.idle"), tone=T.MUTED,
                            size=T.EYEBROW)
        self.badge.pack(side="right")

        mid = self.mid = tk.Frame(b, bg=T.SURFACE)
        # The card keeps its four meters when the page header is fixed: the
        # three pixels between the header and the radar are the cheapest
        # room in the card, and no reading loses its name for them.
        mid.pack(fill="x", pady=(0, 0))
        left = tk.Frame(mid, bg=T.SURFACE)
        left.pack(side="left", fill="both", expand=True)
        tk.Label(left, text=app.t("situation.objective"), bg=T.SURFACE, fg=T.MUTED,
                 font=T.font(T.SMALL), anchor="w").pack(anchor="w", pady=(3, 0))
        self.big = tk.Label(left, text="\u2014", bg=T.SURFACE, fg=T.TEXT,
                            font=T.font(T.METRIC, "bold"), anchor="w")
        self.big.pack(anchor="w")
        self.big_note = tk.Label(left, text=app.t("situation.waiting"), bg=T.SURFACE,
                                 fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.big_note.pack(anchor="w")
        self.radar = T.Radar(mid, size=64, bg=T.SURFACE)
        self.radar.pack(side="right", padx=(6, 0))

        self.meters = {}
        for key, label_text, color in (("objective", app.t("situation.objective"), T.ACCENT),
                                       ("threat", app.t("situation.threat"), T.BAD),
                                       ("health", app.t("situation.health"), T.OK),
                                       ("super", app.t("situation.super"), T.INFO)):
            # A meter is a hairline, not a row: at 150% four full bars and
            # the footer are one pixel taller than the card body, so the
            # compact bar is what keeps all four readings and the foot.
            meter = T.Meter(b, label_text, bg=T.SURFACE, color=color, height=3)
            meter.pack(fill="x")
            self.meters[key] = meter
        self._meters_shown = tuple(self.meters)

        self.footer = tk.Label(b, text=app.t("situation.meters")
                               % ("\u2014", "\u2014", "\u2014", ""),
                               bg=T.SURFACE, fg=T.DIM, font=T.font(T.EYEBROW), anchor="w")
        self.footer.pack(side="bottom", fill="x", pady=(2, 0))
        self.bind("<Configure>", self._fit_footer)
        # Rings before the first frame: an empty canvas read as a broken
        # instrument, not as a radar waiting for a session.
        self.radar.set_state({})
        # The first frame is idle too: one owner for its badge and foot,
        # like the Stop path that calls set_idle later.
        self.set_idle()
        self._mid_full_req = self.mid.winfo_reqheight()

    # What a short card gives up, in order. Health is the reading a player
    # acts on, so it outlives Threat and Super; Objective is the plan.
    METER_DROP = ("super", "threat")

    def _fit_footer(self, event):
        # A meter keeps its full height: a meter goes before its scale loses
        # its name. The meters keep the footer's room when they can, and a
        # short card keeps the reading a player acts on (Health) before
        # Threat and Super; the slack is two pixels, the price of a border.
        body = event.height - 2 * self.pad
        meters = self.meters
        if self._mid_full_req <= 1:
            # The first Configure is the first time Tk has measured the
            # packed objective block; the constructor's request is still 1.
            self._mid_full_req = self.mid.winfo_reqheight()
        # The objective's note is the first line to go: at 150% the head,
        # the big figure and the note ask for 197 px in a 205 px body, and
        # the packer cut the label above them to keep the note. The note is
        # secondary; the objective and its figure stay whole.
        want_note = (body >= (self.head.winfo_reqheight() + 2
                              + self._mid_full_req + 16)
                     and not (T.is_scaled(self) and body < 240))
        if want_note != self._big_note_shown:
            self._big_note_shown = want_note
            if want_note:
                self.big_note.pack(anchor="w")
            else:
                self.big_note.pack_forget()
        head = self.head.winfo_reqheight() + 2 + self.mid.winfo_reqheight()
        footer = self.footer.winfo_reqheight() + 1
        # One pixel is the price of a border, not a reason to hide a meter:
        # the drop below and the footer above have to give it the same
        # slack, or the card kept Super off for want of one pixel.
        slack = 2
        # At 200% the objective meter and Health together are 44 px taller
        # than the 46 px the card has left; Health is the one reading a
        # player acts on, so the objective bar is the third to go there.
        drop = (("super", "threat", "objective")
                if T.is_scaled(self) else self.METER_DROP)
        hidden = set()
        while len(hidden) < len(drop):
            total = head + sum(m.winfo_reqheight()
                               for key, m in meters.items() if key not in hidden)
            if body + slack >= total + footer:
                break
            hidden.add(drop[len(hidden)])
        shown = tuple(key for key in meters if key not in hidden)
        if shown != self._meters_shown:
            self._meters_shown = shown
            for meter in meters.values():
                meter.pack_forget()
            for key in shown:
                meters[key].pack(fill="x")
        # The footer only returns when every meter and the footer fit.
        need = head + sum(m.winfo_reqheight() for m in meters.values()) + footer
        want = len(shown) == len(meters) and body + slack >= need
        if want == self._footer_shown:
            return
        self._footer_shown = want
        if want:
            self.footer.pack(side="bottom", fill="x", pady=(2, 0))
        else:
            self.footer.pack_forget()

    def set_live(self, live: bool):
        """A stopped session leaves the card at rest, not on its last frame."""
        if not live:
            self.set_idle()

    def set_idle(self):
        self.badge.set(self.app.t("badge.idle"), tone=T.MUTED, fill=T.SURFACE2,
                       border=T.LINE)
        # The card's big dash and its note already say waiting: the badge
        # would be the third word for a state the page has not entered.
        self.badge.pack_forget()
        self.big.configure(text="\u2014")
        self.big_note.configure(text=self.app.t("situation.waiting"))
        for meter in self.meters.values():
            meter.set(0.0, "\u2014")
            # A session that ended while a reading was held must not leave the
            # card looking held into the next idle.
            meter.val.configure(fg=T.TEXT)
        self.radar.set_state({})
        self._readout()

    def _readout(self, msg=None):
        """One owner for the reading foot, live and idle alike.

        An unknown reading is the dash the field draws, never a 0.0 that
        reads like a measurement: Start clears the card through `set_idle`,
        so that path and `_update_readings` must format the foot the same.
        """
        msg = msg or {}
        held = msg.get("stale") or ()
        suffix = ("  \u00b7  " + self.app.t("situation.held") % ", ".join(held)
                  if held else "")
        pressure = msg.get("pressure")
        self.footer.configure(
            text=self.app.t("situation.meters")
            % (fmt_pct(msg.get("hp")), fmt_ammo(msg.get("ammo")),
               "\u2014" if pressure is None else "%d%%" % round(pressure * 100),
               suffix))

    def update_from(self, msg):
        # The chip says which stage the bot is in, so its colour must mean that
        # and not "a session is running": green is a live match, copper is a
        # decided one, blue is the lobby, and nothing else is grey.
        if not self.badge.winfo_manager():
            self.badge.pack(side="right")
        stage = msg.get("stage")
        tone = {"match": T.OK, "result": T.ACCENT,
                "lobby": T.INFO}.get(stage, T.MUTED)
        self.badge.set(self.app.t("stage.%s" % (stage or "idle")), tone=tone,
                       fill=T.mix(T.SURFACE, tone, 0.10),
                       border=T.mix(T.LINE, tone, 0.35))
        urgency = msg.get("urgency")
        if urgency is not None:
            self.big.configure(text="%d%%" % round(urgency * 100))
        distance = msg.get("distance")
        self.big_note.configure(
            text="\u2014" if distance is None
            else self.app.t("situation.tiles") % distance)
        self.meters["objective"].set(urgency or 0.0,
                                     fmt_pct(urgency))
        threat = msg.get("threat") or 0.0
        self.meters["threat"].set(threat, fmt_pct(threat))
        self._update_readings(msg)
        self.radar.set_state({
            "live": True,
            "player": msg.get("player"),
            "enemies": [e[:2] for e in msg.get("enemies") or []],
            "teammates": msg.get("teammates") or [],
            "ball": msg.get("ball"),
            "objective": msg.get("objective"),
            "range": msg.get("range") or 300.0,
        })

    def _update_readings(self, msg):
        """The card's half of the reading: same numbers, same held state.

        The card dims the readings the field dashes: held is a state of the
        reading, not of one surface. An unreadable bar is unknown, not empty:
        the dash the field shows by drawing no ring, never a 0% as death.
        """
        held = msg.get("stale") or ()
        hp = msg.get("hp")
        self.meters["health"].set(hp or 0.0, fmt_pct(hp))
        self.meters["health"].val.configure(
            fg=T.MUTED if "hp" in held else T.TEXT)
        sup = msg.get("super")
        self.meters["super"].set(sup or 0.0, fmt_pct(sup))
        self.meters["super"].val.configure(
            fg=T.MUTED if "super" in held else T.TEXT)
        self._readout(msg)


class LiveStatsCard(T.Panel):
    """The live run at a glance: fps, clock, goal, result and last actions.

    The numbers come from the child process's own JSONL, not from a guess in
    the window: fps is a frame delta, the clock is time in a real match and
    the actions are the taps the input gate actually sent.
    """

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        root = self.body
        row = tk.Frame(root, bg=T.SURFACE)
        row.pack(fill="x")
        values = tk.Frame(row, bg=T.SURFACE)
        values.pack(side="left")
        self._values = {}
        for key, size in (("fps", T.TITLE), ("time", T.TITLE),
                          ("objective", T.BODY), ("result", T.BODY)):
            cell = tk.Frame(values, bg=T.SURFACE)
            cell.pack(side="left", padx=(0, T.GAP_CARD))
            T.label(cell, app.t("live.stats." + key), size=T.EYEBROW,
                    weight="bold", fg=T.DIM,
                    bg=T.SURFACE).pack(anchor="w")
            value = T.label(cell, "\u2014", size=size, weight="bold",
                            fg=T.TEXT, bg=T.SURFACE)
            value.pack(anchor="w")
            self._values[key] = value
        # The actions sit on the same line as the readings: the strip is one
        # row, so it takes no field area from the live card below it.
        self._actions = tk.Frame(row, bg=T.SURFACE)
        self._actions.pack(side="right")
        actions = self._actions
        self._pills = []
        for _ in range(4):
            pill = T.Pill(actions, "\u2014", tone=T.DIM, fill=T.SURFACE2,
                          border=T.LINE, dot=False, size=T.EYEBROW,
                          bg=T.SURFACE)
            pill.pack(side="left", padx=(0, T.GAP_CONTROL))
            self._pills.append(pill)
        # The child names why the run ended. The line exists only when it
        # wrote a reason; a result without one shows no motive, not a guess.
        self._reason = T.label(root, "", size=T.EYEBROW, fg=T.MUTED,
                               bg=T.SURFACE, anchor="w")
        self._divider = T.divider(root)
        self._divider.pack(fill="x", pady=(T.GAP_ROW, 0))
        self._compact = None
        self.fit()
        self.bind("<Configure>", self._fit, add="+")

    def _fit(self, event=None):
        """A narrow strip keeps the readings, not a clipped action row."""
        compact = self.winfo_width() < 500
        if compact == self._compact:
            return
        self._compact = compact
        if compact:
            self._actions.pack_forget()
        else:
            self._actions.pack(side="right")
        self.fit()

    def _set(self, key, text):
        self._values[key].configure(text=str(text))

    def _result_text(self, outcome):
        key = "live.result.%s" % (outcome or "ended")
        text = self.app.t(key)
        return text if text != key else str(outcome or "\u2014")

    def _action_text(self, kind):
        key = "live.action.%s" % kind
        text = self.app.t(key)
        return text if text != key else str(kind)

    # The child's own words. These are the exact codes LiveSession writes;
    # an unknown code is shown as it came, lowercased and short.
    REASON_CODES = {
        "time": "time",
        "stopped": "stopped",
        "result screen": "result",
        "esc pressed": "stopped",
        "player lost": "lost",
        "frame size changed": "frame",
    }
    REASON_LIMIT = 28

    def _reason_text(self, reason):
        """The short motive the child wrote, in the window's language."""
        raw = " ".join(str(reason or "").split()).lower()
        if not raw:
            return ""
        for prefix, code in (("capture:", "connection"),
                             ("device:", "connection"),
                             ("engine:", "engine")):
            if raw.startswith(prefix):
                return self.app.t("live.reason." + code)
        code = self.REASON_CODES.get(raw)
        if code is not None:
            key = "live.reason.%s" % code
            text = self.app.t(key)
            if text != key:
                return text
        # The child may append a path to an error. Never put an account name
        # in the window; the rest of the sentence is still the child's.
        raw = re.sub(r"((?:[a-z]:)?[\\/]users[\\/])[^\\/\s]+", "\\1…", raw)
        raw = re.sub(r"(/home/)[^/\s]+", "\\1…", raw)
        if len(raw) > self.REASON_LIMIT:
            return raw[:self.REASON_LIMIT - 1].rstrip() + "\u2026"
        return raw

    def _set_reason(self, reason):
        text = self._reason_text(reason)
        if not text:
            self._reason.configure(text="")
            if self._reason.winfo_manager():
                self._reason.pack_forget()
            return
        self._reason.configure(text="%s \u00b7 %s"
                              % (self.app.t("live.stats.reason"), text))
        if not self._reason.winfo_manager():
            self._reason.pack(anchor="w", pady=(2, 0),
                              before=self._divider)

    def set_idle(self, objective=""):
        self._set("fps", "\u2014")
        self._set("time", "00:00")
        self._set("objective", objective or "\u2014")
        self._set("result", "\u2014")
        # A new run must not inherit the green or red of the last result.
        self._values["result"].configure(fg=T.TEXT)
        self._set_reason("")
        for pill in self._pills:
            pill.set("\u2014", tone=T.DIM, fill=T.SURFACE2, border=T.LINE,
                     dot=False)

    def set_waiting(self, seconds):
        """The lobby clock: no frame yet, so no match reading is invented."""
        self._set("fps", "\u2014")
        self._set("time", "00:00")
        self._set("objective", self.app.t("live.stats.lobby") % max(0, int(seconds)))
        self._set("result", "\u2014")

    def set_telemetry(self, data):
        fps = float(data.get("fps") or 0.0)
        self._set("fps", "%.1f" % fps if fps else "\u2014")
        self._set("time", fmt_time(data.get("match_s") or 0.0))
        self._set("objective", str(data.get("objective") or "").lower()
                  or "\u2014")
        outcome = data.get("outcome")
        self._set("result", self._result_text(outcome) if outcome else "\u2014")
        tone = {"victory": T.OK, "defeat": T.BAD,
                "draw": T.ACCENT}.get(str(outcome), T.MUTED
                if outcome else T.TEXT)
        self._values["result"].configure(fg=tone)
        self._set_reason(data.get("reason"))
        actions = list(data.get("actions") or [])
        for index, pill in enumerate(self._pills):
            if index < len(actions):
                kind = str(actions[index].get("kind") or "")
                pill.set(self._action_text(kind), tone=T.TEXT,
                         fill=T.SURFACE3, border=T.CONTROL, dot=False)
                if not pill.winfo_manager():
                    pill.pack(side="left", padx=(0, T.GAP_CONTROL))
            else:
                # One pill per action sent: an empty slot would look like a
                # fifth kind the child never reported.
                pill.pack_forget()

    def set_finished(self, data, *, stopped=False):
        data = dict(data or {})
        if not data.get("outcome"):
            data["outcome"] = "stopped" if stopped else "ended"
        self.set_telemetry(data)


class LiveCard(T.Panel):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        b = self.body
        self.head = tk.Frame(b, bg=T.SURFACE)
        self.head.pack(fill="x", pady=(0, 10))
        T.card_heading(self.head, app.t("card.live"), side="left")
        self.hint = tk.Label(self.head, text=app.t("live.sandbox"), bg=T.SURFACE,
                               fg=T.DIM,
                             font=T.font(T.EYEBROW))
        self.hint.pack(side="right")
        self.badge = T.Pill(self.head, app.t("badge.idle"), tone=T.MUTED,
                            size=T.EYEBROW)
        self.badge.pack(side="right", padx=(0, 8))
        # The field is 16:9 and the card is not: the key can sit under the
        # field (full width, one row less height) or beside it (full height,
        # one column less width). Which one leaves a bigger arena depends on
        # the card, so the card measures both and picks the winner.
        self.pitch = Pitch(b, app=app)
        self.pitch.idle_title = app.t("live.idle.title")
        self.pitch.idle_hint = app.t("live.idle.hint")
        self.legend = tk.Label(b, text=app.t("live.legend"), bg=T.SURFACE,
                               fg=T.DIM, font=T.font(T.EYEBROW), justify="left",
                               anchor="nw")
        self._legend_beside = None
        self._legend_shown = True
        self._legend_font = tkfont.Font(font=self.legend.cget("font"))
        self._place_legend(False)
        b.bind("<Configure>", self._fit)

    def _key_metrics(self, width):
        """The key wrapped at this width: (widest line, height) in pixels."""
        lines, line = [], ""
        for word in self.legend.cget("text").split():
            trial = (line + " " + word).strip()
            if line and self._legend_font.measure(trial) > width - 4:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
        return (max(self._legend_font.measure(part) for part in lines),
                len(lines) * self._legend_font.metrics("linespace") + 6)

    def _fit(self, event):
        """Give the key the side that leaves the bigger field."""
        if event.width <= 2 or event.height <= 2:
            return
        key_w = self._key_metrics(140)[0] + 10
        beside_h = self._key_metrics(140)[1]
        bottom_h = self._key_metrics(event.width)[1]
        head = self.head.winfo_reqheight() + 10
        space = event.height - head
        # A key taller than the card is not a key: at 150% it was 230 px in
        # a 135 px card and the field lost half its height to a clipped
        # legend. The field is the reading; the key gives way.
        if beside_h > space and bottom_h > space:
            self._hide_legend()
            return
        if not self._legend_shown:
            self._legend_shown = True
            self._legend_beside = None
        # The body loses a few pixels before pack hands the rest over.
        inside = 6
        bottom = (Pitch.arena_size(event.width,
                                   event.height - head - bottom_h - inside)
                  if bottom_h <= space else (0, 0))
        beside = (Pitch.arena_size(event.width - key_w,
                                   event.height - head - inside)
                  if beside_h <= space else (0, 0))
        self._place_legend(beside[0] * beside[1] > bottom[0] * bottom[1])

    def _hide_legend(self):
        if not self._legend_shown:
            return
        self._legend_shown = False
        self.legend.pack_forget()
        self.pitch.pack_forget()
        self.pitch.pack(fill="both", expand=True)

    def _place_legend(self, beside):
        if beside == self._legend_beside:
            if not beside:
                T.rewrap(self.legend, self.body.winfo_width() - 4, 120)
            return
        self._legend_beside = beside
        self.pitch.pack_forget()
        self.legend.pack_forget()
        if beside:
            self.legend.configure(wraplength=140)
            self.legend.pack(side="right", fill="y", padx=(10, 0))
            self.pitch.pack(side="left", fill="both", expand=True)
        else:
            self.legend.configure(wraplength=max(120, self.body.winfo_width() - 4))
            self.legend.pack(side="bottom", fill="x", pady=(6, 0))
            self.pitch.pack(fill="both", expand=True)

    def set_live(self, live: bool):
        # Same fill and border rule as the session chip, so the three chips on
        # the dashboard read as one family.
        self.badge.set(self.app.t("badge.live") if live
                       else self.app.t("badge.idle"),
                       tone=T.OK if live else T.MUTED,
                       fill=T.mix(T.SURFACE, T.OK, 0.10) if live else T.SURFACE2,
                       border=T.mix(T.LINE, T.OK, 0.35) if live else T.LINE)
        # The frame rate lives on the stat card above, once and at one size.
        # This line says where the field comes from, which that card cannot.
        self.hint.configure(text=self.app.t("live.field" if live
                                           else "live.sandbox"))


