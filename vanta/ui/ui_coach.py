"""Own-data playstyle coach card.

Reads `Learning` only. No number exists on this card without a session
recorded by this app; an empty coach says so instead of drawing a fake rate.
"""
from __future__ import annotations

import os
import tkinter as tk

from ..core import coach as C
from ..core.modes import MODES
from . import theme as T


class PlaystyleCoachPanel(T.Panel):
    """Which playstyle file is winning in this mode, with its sample."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        body = self.body
        head = tk.Frame(body, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, app.t("playstyles.coach.title"), T.EYEBROW,
                weight="bold", fg=T.DIM).pack(side="left")
        self.badge = T.Pill(head, app.t("playstyles.coach.badge"), tone=T.MUTED)
        self.badge.pack(side="left", padx=(8, 0))
        self.use_btn = T.Button(
            head, app.t("playstyles.coach.use"), self._use,
            variant="ghost", width=86, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.meta = T.label(body, "", T.EYEBROW, fg=T.MUTED, anchor="w",
                            justify="left")
        self.meta.pack(fill="x", pady=(5, 0))
        self.meta.bind("<Configure>",
                       lambda e: T.rewrap(self.meta, max(120, e.width - 2)))
        self.rows_frame = tk.Frame(body, bg=T.SURFACE)
        self.rows_frame.pack(fill="x")
        self.rows = []
        self._entries = []
        self._best_path = ""

    def _mode_name(self) -> str:
        mode_id = str(getattr(self.app, "mode_id", "") or "")
        if mode_id in MODES:
            return MODES[mode_id].name
        return mode_id or "\u2014"

    def _use(self):
        if self._best_path and hasattr(self.app, "set_playstyle"):
            self.app.set_playstyle(self._best_path)

    def refresh(self, entries=None):
        self._entries = list(entries or [])
        names = [os.path.basename(str(e.get("path") or ""))
                 for e in self._entries if isinstance(e, dict)]
        current = os.path.basename(
            str(getattr(self.app, "playstyle_file", "") or ""))
        report = C.playstyle_report(
            getattr(self.app, "learning", None),
            str(getattr(self.app, "mode_id", "") or ""),
            current=current, available=names or None)
        pick = report.get("pick")
        self._best_path = ""
        if pick is not None:
            key = ("playstyles.coach.pick" if report["confident"]
                   else "playstyles.coach.pick.small")
            self.meta.configure(text=self.app.t(
                key, mode=self._mode_name(), style=pick["id"],
                record="%d-%d" % (pick["wins"], pick["losses"]),
                rate="%d%%" % int(round((pick["win_rate"] or 0.0) * 100.0)),
                finished=pick["finished"]))
            for entry in self._entries:
                if os.path.basename(str(entry.get("path") or "")) == pick["id"]:
                    self._best_path = entry["path"]
                    break
            if self._best_path and pick["id"] != current.strip().lower():
                if not self.use_btn.winfo_manager():
                    self.use_btn.pack(side="right")
            else:
                self.use_btn.pack_forget()
        else:
            self.meta.configure(text=self.app.t(
                "playstyles.coach.none", mode=self._mode_name()))
            self.use_btn.pack_forget()
        for label in self.rows:
            label.destroy()
        self.rows = []
        for row in (report.get("rows") or [])[:3]:
            if row["finished"]:
                text = self.app.t(
                    "playstyles.coach.row", style=row["id"],
                    record="%d-%d" % (row["wins"], row["losses"]),
                    rate="%d%%" % int(round((row["win_rate"] or 0.0) * 100.0)),
                    finished=row["finished"])
            else:
                text = self.app.t("playstyles.coach.row.open",
                                  style=row["id"], n=row["sessions"])
            marks = []
            if row.get("best"):
                marks.append(self.app.t("playstyles.coach.best"))
            if row.get("active"):
                marks.append(self.app.t("playstyles.coach.active"))
            if marks:
                text += "  \u00b7  " + " \u00b7 ".join(marks)
            tone = T.OK if row.get("best") else (
                T.ACCENT if row.get("active") else T.DIM)
            label = T.label(self.rows_frame, text, T.EYEBROW, fg=tone,
                            anchor="w", justify="left")
            label.pack(fill="x", pady=(2, 0))
            label.bind("<Configure>",
                       lambda e, w=label: T.rewrap(w, max(120, e.width - 2)))
            self.rows.append(label)
        self.fit()
