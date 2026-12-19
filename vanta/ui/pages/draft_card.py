"""The draft co-pilot card: local meta snapshot plus the own match record."""
from __future__ import annotations

import os
import tkinter as tk

from ...core import draft, mapdata
from ...core.modes import get as get_mode
from ...core.resources import logs_dir
from .. import theme as T
from ..ui_section import card_title
from ..ui_tokens import local_reasons


class DraftCard(T.Panel):
    """Top picks for the current mode and map, with the reason on each row.

    The snapshot lives in `draft-meta.json` inside the logs folder: **meta**
    writes the loaded snapshot or an editable template there, **load** reads
    it back. No network and no hidden files: the same folder History opens.
    **plan** swaps the three rows for the six-slot Ranked plan (allies and
    foes) and back; **ban** swaps them for the strongest threats to ban
    (the full pool, owned filter lifted) and back; a snapshot may carry
    `bans` (map id -> brawler ids).
    """

    ROWS = 3

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        self._snapshot = draft.empty_snapshot()
        self._loaded = False
        self._notice = ""
        self._notice_tone = T.DIM
        self._data = None
        self._plan = None
        self._bans = None
        self._brief = None
        self._history_key = None
        self._live = None
        self._winrate = None
        self._foes = []
        self._show_plan = False
        self._show_bans = False
        self._fit_job = None
        self._pool = ()
        self.map_id = ""
        self._reset_map()
        self._autoload()

        head = tk.Frame(self.body, bg=T.SURFACE)
        head.pack(fill="x")
        card_title(head, app.t("draft.title"))
        # Five header buttons have to fit the card at 390 px: 44 px each plus
        # the 8 px gaps stays inside the 265 px card body.
        self.load_btn = T.Button(
            head, app.t("draft.load"), self._load_meta,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.load_btn.pack(side="right")
        self.export_btn = T.Button(
            head, app.t("draft.export"), self._export_meta,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.export_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.map_btn = T.Button(
            head, app.t("draft.map"), self._cycle_map,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.map_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.plan_btn = T.Button(
            head, app.t("draft.plan"), self._toggle_plan,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.plan_btn.pack(side="right", padx=(0, T.GAP_CONTROL))
        self.ban_btn = T.Button(
            head, app.t("draft.ban"), self._toggle_bans,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.ban_btn.pack(side="right", padx=(0, T.GAP_CONTROL))

        self.sub = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.MUTED,
            font=T.font(T.SMALL), anchor="w", justify="left")
        self.sub.pack(fill="x", pady=(5, 0))
        self.sub.bind("<Configure>", self._wrap_sub)
        self.status = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.DIM,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.status.pack(fill="x", pady=(2, T.GAP_CARD // 2))
        self.status.bind("<Configure>", self._wrap_status)
        self.brief = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.MUTED,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.brief.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.brief.bind("<Configure>", self._wrap_brief)
        self.history = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.DIM,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.history.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.history.bind("<Configure>", self._wrap_history)
        self.why = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.DIM,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.why.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.why.bind("<Configure>", self._wrap_why_line)
        self.live = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.MUTED,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.live.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.live.bind("<Configure>", self._wrap_why_line)
        self.winrate = tk.Label(
            self.body, text="", bg=T.SURFACE, fg=T.DIM,
            font=T.font(T.EYEBROW), anchor="w", justify="left")
        self.winrate.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.winrate.bind("<Configure>", self._wrap_why_line)
        foe_row = tk.Frame(self.body, bg=T.SURFACE)
        foe_row.pack(fill="x", pady=(0, T.GAP_CONTROL))
        self.foe_entry = tk.Entry(
            foe_row, bg=T.SURFACE2, fg=T.TEXT, insertbackground=T.ACCENT,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=T.EDGE, highlightcolor=T.ACCENT,
            font=T.font(T.EYEBROW))
        self.foe_entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.foe_entry.bind("<Return>", self._add_foe)
        self.foe_add = T.Button(
            foe_row, app.t("draft.foe_add"), self._add_foe,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.foe_add.pack(side="left", padx=(T.GAP_CONTROL, 0))
        self.foe_clear = T.Button(
            foe_row, app.t("draft.foe_clear"), self._clear_foes,
            variant="ghost", width=44, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.foe_clear.pack(side="left", padx=(T.GAP_CONTROL, 0))

        self.rows = []
        for index in range(self.ROWS):
            row = tk.Frame(self.body, bg=T.SURFACE)
            row.pack(fill="x", pady=2)
            top = tk.Frame(row, bg=T.SURFACE)
            top.pack(fill="x")
            rank = tk.Label(
                top, text="%d" % (index + 1), bg=T.SURFACE, fg=T.ACCENT,
                font=T.font(T.SMALL, "bold"), width=2, anchor="w")
            rank.pack(side="left")
            name = tk.Label(
                top, text="", bg=T.SURFACE, fg=T.TEXT,
                font=T.font(T.SMALL, "bold"), anchor="w")
            name.pack(side="left")
            tag = tk.Label(
                top, text="", bg=T.SURFACE, fg=T.DIM,
                font=T.font(T.EYEBROW), anchor="e")
            tag.pack(side="right", padx=(T.GAP_CONTROL, 0))
            pct = tk.Label(
                top, text="", bg=T.SURFACE, fg=T.ACCENT,
                font=T.font(T.SMALL, "bold"), anchor="e")
            pct.pack(side="right")
            why = tk.Label(
                row, text="", bg=T.SURFACE, fg=T.DIM,
                font=T.font(T.EYEBROW), anchor="w", justify="left")
            why.pack(fill="x", padx=(24, 0))
            why.bind("<Configure>", lambda e, label=why: self._wrap_why(label, e))
            self.rows.append({
                "frame": row, "rank": rank, "name": name,
                "tag": tag, "pct": pct, "why": why,
            })

    def _fit_soon(self):
        if not self.winfo_exists():
            return
        T.cancel(self, self._fit_job)
        self._fit_job = self.after_idle(self._fit_now)

    def _fit_now(self):
        self._fit_job = None
        if self.winfo_exists():
            self.fit()

    def _wrap_sub(self, event):
        self.sub.configure(wraplength=max(160, event.width - 2))
        self._fit_soon()

    def _wrap_status(self, event):
        self.status.configure(wraplength=max(160, event.width - 2))
        self._fit_soon()

    def _wrap_brief(self, event):
        self.brief.configure(wraplength=max(160, event.width - 2))
        self._fit_soon()

    def _wrap_history(self, event):
        self.history.configure(wraplength=max(160, event.width - 2))
        self._fit_soon()

    def _wrap_why_line(self, event):
        event.widget.configure(wraplength=max(160, event.width - 2))
        self._fit_soon()

    def _wrap_why(self, label, event):
        label.configure(wraplength=max(140, event.width - 2))
        self._fit_soon()

    # ---------- snapshot and map state ----------
    def _reset_map(self):
        self._pool = tuple(mapdata.for_mode(self.app.mode_id))
        ids = [entry.id for entry in self._pool]
        wanted = str(getattr(self.app, "map_id", "") or "")
        if wanted not in ids:
            fallback = mapdata.default(self.app.mode_id)
            wanted = fallback.id if fallback is not None else ""
        self.map_id = wanted

    def _autoload(self):
        path = draft.path_in(logs_dir())
        if not os.path.isfile(path):
            return
        snapshot, error = draft.load_snapshot(path)
        if error:
            self._notice = self.app.t("draft.invalid", error=error)
            self._notice_tone = T.BAD
            return
        self._snapshot = snapshot
        self._loaded = True

    def _meta_text(self):
        if not self._loaded:
            return self.app.t("draft.no_snapshot")
        snap = self._snapshot
        text = self.app.t(
            "draft.meta_line", source=snap.get("source") or "local",
            brawlers=len(snap.get("brawlers") or {}),
            maps=len(snap.get("maps") or {}))
        if snap.get("updated"):
            text += " \u00b7 " + str(snap["updated"])
        if snap.get("owned"):
            text += " \u00b7 " + self.app.t("draft.owned", n=len(snap["owned"]))
        count = len((snap.get("bans") or {}).get(self.map_id) or ())
        if count:
            text += " \u00b7 " + self.app.t("draft.bans", n=count)
        return text

    def _why_text(self, row, mode_name):
        parts = [self.app.t("draft.fit", match=row.get("base_match", 0))]
        reasons = local_reasons(self.app, row.get("reasons") or ())
        if reasons:
            parts.append(reasons)
        own = row.get("own") or {}
        if own.get("finished", 0) >= draft.OWN_MIN_FINISHED:
            parts.append(self.app.t(
                "draft.own", wins=own.get("wins", 0),
                losses=own.get("losses", 0), mode=mode_name))
        elif own.get("sessions", 0):
            parts.append(self.app.t(
                "draft.own_need", finished=own.get("finished", 0),
                need=draft.OWN_MIN_FINISHED))
        meta = row.get("meta") or {}
        if meta.get("tier"):
            parts.append(self.app.t("draft.meta_tier", tier=meta["tier"]))
        if meta.get("score") is not None:
            parts.append(self.app.t(
                "draft.meta_score", score=round(float(meta["score"]) * 100)))
        if row.get("map_rank"):
            parts.append(self.app.t("draft.map_pick", rank=row["map_rank"]))
        if not parts:
            parts.append(self.app.t("draft.fit_only"))
        if row.get("counter_names"):
            parts.append(self.app.t(
                "draft.counters", names=", ".join(row["counter_names"])))
        if row.get("synergy_names"):
            parts.append(self.app.t(
                "draft.synergy", names=", ".join(row["synergy_names"])))
        return " \u00b7 ".join(parts)

    def refresh(self):
        if not self.winfo_exists():
            return
        pool_ids = [entry.id for entry in mapdata.for_mode(self.app.mode_id)]
        if self.map_id not in pool_ids:
            self._reset_map()
        self._pool = tuple(mapdata.for_mode(self.app.mode_id))
        self._data = draft.recommend(
            self.app.learning, self.app.mode_id, self.map_id, self._snapshot,
            foes=self._foes)
        self._plan = None
        self._bans = None
        if self.app.mode_id in draft.RANKED_MODES:
            self._bans = draft.ban_advice(
                self.app.learning, self.app.mode_id, self.map_id, self._snapshot)
            if not self._bans.get("bans"):
                self._show_bans = False
        else:
            self._show_bans = False
        if self._show_plan:
            self._plan = draft.team_plan(
                self.app.learning, self.app.mode_id, self.map_id, self._snapshot,
                foes=self._foes)
            if not self._plan.get("plan"):
                self._show_plan = False
        mode_name = get_mode(self.app.mode_id).name
        map_name = self._data.get("map_name") or self.app.t("draft.no_map")
        self.sub.configure(text="%s  \u00b7  %s" % (mode_name, map_name))
        self.status.configure(
            text=self._notice or self._meta_text(),
            fg=self._notice_tone if self._notice else T.DIM)
        self._brief = draft.team_brief(
            self.app.learning, self.app.mode_id, self.map_id, self._snapshot,
            foes=self._foes)
        brief_line = self._brief.get("line") or self.app.t("draft.no_pick")
        self.brief.configure(text=self.app.t("draft.brief", line=brief_line))
        why = self._brief.get("why") or {}
        why_parts = []
        if why.get("ban"):
            why_parts.append("ban " + why["ban"])
        if why.get("pick"):
            why_parts.append("pick " + why["pick"])
        if why.get("answer"):
            why_parts.append("answer " + why["answer"])
        self.why.configure(text=self.app.t(
            "draft.why", line=" \u00b7 ".join(why_parts) or self.app.t("draft.why_none")))
        self._live = draft.live_draft(
            self.app.learning, self.app.mode_id, self.map_id, self._snapshot,
            foes=self._foes)
        live_line = self._live.get("line") or ""
        self.live.configure(text=self.app.t(
            "draft.live", line=live_line) if live_line else self.app.t("draft.live_none"))
        self._winrate = draft.winrate_table(
            self.app.learning, self.app.mode_id, self.map_id, self._snapshot)
        self.winrate.configure(text=self.app.t(
            "draft.winrate", line=self._winrate.get("line") or ""))
        self.foe_clear.set_enabled(bool(self._foes))
        key = (self.app.mode_id, self.map_id, brief_line)
        if self._history_key != key:
            self._history_key = key
            draft.history_add(logs_dir(), self._brief)
        entries = draft.load_history(draft.history_path(logs_dir()))
        history_text = " \u00b7 ".join(part for part in (
            draft.history_line(entries), draft.history_summary_line(entries)) if part)
        self.history.configure(text=self.app.t(
            "draft.history", line=history_text))
        if self._show_plan and self._plan is not None:
            picks = [{
                "name": (entry.get("pick") or {}).get("name") or "",
                "draft_match": (entry.get("pick") or {}).get("draft_match", 0),
                "why": (entry.get("pick") or {}).get("why") or entry.get("reason") or "",
                "why_text": (entry.get("pick") or {}).get("why") or entry.get("reason") or "",
                "tag_text": self.app.t("draft.side_%s" % entry.get("side", "ally")),
            } for entry in self._plan.get("slots") or []]
        elif self._show_bans and self._bans is not None:
            picks = list(self._bans.get("bans") or [])
        else:
            picks = self._data.get("picks") or []
        for index, widgets in enumerate(self.rows):
            if index >= len(picks):
                widgets["frame"].pack_forget()
                continue
            if not widgets["frame"].winfo_manager():
                widgets["frame"].pack(fill="x", pady=2)
            row = picks[index]
            widgets["rank"].configure(text="%d" % (index + 1))
            widgets["name"].configure(text=row["name"] or self.app.t("draft.none"))
            if self._show_bans and not self._show_plan:
                tags = []
                meta = row.get("meta") or {}
                if meta.get("tier"):
                    tags.append(self.app.t("draft.tag_meta", tier=meta["tier"]))
                if row.get("map_rank"):
                    tags.append(self.app.t("draft.tag_map", rank=row["map_rank"]))
                widgets["tag"].configure(text=self.app.t("draft.tag_ban"))
                widgets["pct"].configure(text=self.app.t(
                    "draft.score", score=row.get("draft_match", 0)))
                why = self._why_text(row, mode_name)
                if tags:
                    why = " \u00b7 ".join(tags) + " \u00b7 " + why
                widgets["why"].configure(text=why)
                continue
            if self._show_plan:
                widgets["tag"].configure(text=row.get("tag_text", ""))
                widgets["pct"].configure(text=self.app.t(
                    "draft.score", score=row.get("draft_match") or 0))
                widgets["why"].configure(text=row.get("why_text", ""))
                continue
            tags = []
            meta = row.get("meta") or {}
            if meta.get("tier"):
                tags.append(self.app.t("draft.tag_meta", tier=meta["tier"]))
            if row.get("map_rank"):
                tags.append(self.app.t("draft.tag_map", rank=row["map_rank"]))
            widgets["tag"].configure(text=" \u00b7 ".join(tags))
            widgets["pct"].configure(text=self.app.t(
                "draft.score", score=row.get("draft_match", 0)))
            widgets["why"].configure(text=self._why_text(row, mode_name))
        self.map_btn.set_enabled(len(self._pool) > 1)
        self.plan_btn.set_enabled(bool(self._data.get("picks"))
                                  and self.app.mode_id in draft.RANKED_MODES)
        self.ban_btn.set_enabled(bool((self._bans or {}).get("bans"))
                                 and self.app.mode_id in draft.RANKED_MODES)

    # ---------- live enemies ----------
    def _add_foe(self, _event=None):
        text = str(self.foe_entry.get() or "").strip().lower()
        if not text:
            return "break"
        bid = text if text in draft.BY_ID else ""
        if not bid:
            for brawler in draft.BY_ID.values():
                if brawler.name.lower() == text or brawler.name.lower().startswith(text):
                    bid = brawler.id
                    break
        if not bid or bid in self._foes:
            self.foe_entry.selection_range(0, "end")
            return "break"
        if len(self._foes) >= 5:
            self._foes.pop(0)
        self._foes.append(bid)
        self.foe_entry.delete(0, "end")
        self._notice = ""
        self._notice_tone = T.DIM
        self.refresh()
        self.fit()
        return "break"

    def _clear_foes(self):
        if not self._foes:
            return
        self._foes = []
        self.refresh()
        self.fit()

    # ---------- actions ----------
    def _toggle_bans(self):
        if self._show_bans:
            self._show_bans = False
        elif (self._bans or {}).get("bans") and self.app.mode_id in draft.RANKED_MODES:
            self._show_bans = True
            self._show_plan = False
        else:
            return
        self._notice = ""
        self._notice_tone = T.DIM
        self.app._log(self.app.t(
            "log.draft_bans" if self._show_bans else "log.draft_picks"), "dim")
        self.refresh()
        self.fit()

    def _toggle_plan(self):
        if self._show_plan:
            self._show_plan = False
        elif (self._data or {}).get("picks") and self.app.mode_id in draft.RANKED_MODES:
            self._show_plan = True
            self._show_bans = False
        else:
            return
        self._notice = ""
        self._notice_tone = T.DIM
        self.app._log(self.app.t(
            "log.draft_plan" if self._show_plan else "log.draft_picks"), "dim")
        self.refresh()
        self.fit()

    def _cycle_map(self):
        pool = list(mapdata.for_mode(self.app.mode_id))
        if len(pool) <= 1:
            return
        ids = [entry.id for entry in pool]
        try:
            at = ids.index(self.map_id)
        except ValueError:
            at = -1
        found = pool[(at + 1) % len(pool)]
        self.map_id = found.id
        self._notice = ""
        self._notice_tone = T.DIM
        self.app._log(self.app.t("log.draft_map", map=found.name), "dim")
        self.refresh()
        self.fit()

    def _export_meta(self):
        directory = logs_dir()
        try:
            if self._loaded:
                result = draft.export_snapshot(self._snapshot, directory)
            else:
                result = draft.write_template(
                    directory, self.app.mode_id, self.map_id)
        except (OSError, ValueError) as exc:
            self._notice = self.app.t("draft.save_failed", error=exc)
            self._notice_tone = T.BAD
            self.app._log(self.app.t("log.draft_meta_failed", error=exc), "err")
            self.refresh()
            self.fit()
            return
        name = os.path.basename(result["path"])
        self._notice = self.app.t("draft.saved", name=name)
        self._notice_tone = T.OK
        self.app._log(self.app.t("log.draft_meta_saved", path=result["path"]), "dim")
        self.refresh()
        self.fit()

    def _load_meta(self):
        path = draft.path_in(logs_dir())
        if not os.path.isfile(path):
            self._notice = self.app.t("draft.missing")
            self._notice_tone = T.BAD
            self.app._log(self.app.t("log.draft_meta_missing"), "err")
            self.refresh()
            self.fit()
            return
        snapshot, error = draft.load_snapshot(path)
        if error:
            self._notice = self.app.t("draft.invalid", error=error)
            self._notice_tone = T.BAD
            self.app._log(self.app.t("log.draft_meta_invalid", error=error), "err")
            self.refresh()
            self.fit()
            return
        self._snapshot = snapshot
        self._loaded = True
        self._notice = self.app.t(
            "draft.loaded", brawlers=len(snapshot["brawlers"]),
            maps=len(snapshot["maps"]))
        self._notice_tone = T.OK
        self.app._log(
            self.app.t("log.draft_meta_loaded",
                       brawlers=len(snapshot["brawlers"]),
                       maps=len(snapshot["maps"])), "dim")
        self.refresh()
        self.fit()
