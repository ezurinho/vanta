"""The options a playstyle header declares, with their saved values.

One card on the Playstyles page. It reads the active file's header, draws one
row per declared option (toggle, number, select or text) and saves every
change to the playstyle options file. The engine reads the same file, so the
next session starts with the values shown here.
"""
from __future__ import annotations

import os
import tkinter as tk

from ..core import playstyle_options as store
from ..core.pyla import PylaError, parse_file
from . import theme as T


class PlaystyleOptionsPanel(T.Panel):
    """The saved option values for the active playstyle."""

    def __init__(self, master, app):
        super().__init__(master, pad=T.PAD_TIGHT)
        self.app = app
        self.path = ""
        self.document = None
        self.controls = {}
        body = self.body
        head = tk.Frame(body, bg=T.SURFACE)
        head.pack(fill="x")
        T.label(head, app.t("playstyles.options.title"), T.EYEBROW,
                weight="bold", fg=T.DIM).pack(side="left")
        self.file = T.label(head, "", T.EYEBROW, fg=T.MUTED)
        self.file.pack(side="left", padx=(8, 0))
        self.reset_btn = T.Button(
            head, app.t("playstyles.options.reset"), self._reset,
            variant="ghost", width=56, height=T.BUTTON_H_TINY,
            font_size=T.EYEBROW, bg=T.SURFACE)
        self.reset_btn.pack(side="right")
        self.rows_frame = tk.Frame(body, bg=T.SURFACE)
        self.rows_frame.pack(fill="x", pady=(4, 0))
        self.note = T.label(body, "", T.EYEBROW, fg=T.DIM, anchor="w",
                            justify="left")
        self.note.pack(fill="x", pady=(4, 0))
        self.note.bind("<Configure>",
                       lambda e: T.rewrap(self.note, max(120, e.width - 2)))

    @property
    def visible(self) -> bool:
        return self.document is not None and bool(store.declared(self.document))

    def refresh(self, path):
        """Read the active file's header and rebuild the rows."""
        self.path = str(path or "")
        self.document = None
        if self.path and os.path.isfile(self.path):
            try:
                self.document = parse_file(self.path)
            except (OSError, PylaError, ValueError):
                self.document = None
        self._rebuild()

    def _log(self, message_key, level="dim", **fmt):
        log = getattr(self.app, "_log", None)
        if callable(log):
            log(self.app.t(message_key, **fmt), level)

    def _rebuild(self):
        for child in self.rows_frame.winfo_children():
            child.destroy()
        self.controls = {}
        if not self.visible:
            self.file.configure(text="")
            self.note.configure(text="")
            self._update_reset()
            self.fit()
            return
        self.file.configure(text=os.path.basename(self.path))
        values = store.values_for(self.document)
        for option in store.declared(self.document):
            self._build_row(option, values.get(option["key"]))
        self.note.configure(text="")
        self._update_reset()
        self.fit()

    def _build_row(self, option, value):
        key = option["key"]
        row = tk.Frame(self.rows_frame, bg=T.SURFACE)
        row.pack(fill="x", pady=3)
        left = tk.Frame(row, bg=T.SURFACE)
        left.pack(side="left", fill="x", expand=True)
        T.label(left, str(option.get("label") or key), T.SMALL,
                fg=T.TEXT).pack(anchor="w")
        hint_text = str(option.get("help") or "")
        if not hint_text and option.get("type") == "number":
            low, high = option.get("min"), option.get("max")
            if low is not None and high is not None:
                hint_text = "%s to %s" % (store.format_number(low),
                                          store.format_number(high))
        if hint_text:
            hint = T.label(left, hint_text, T.EYEBROW, fg=T.DIM, anchor="w",
                           justify="left")
            hint.pack(anchor="w")
            hint.bind("<Configure>",
                      lambda e, w=hint: T.rewrap(w, max(80, e.width - 2)))
        kind = option.get("type")
        if kind == "toggle":
            control = T.Toggle(
                row, bool(value),
                lambda on, k=key: self._set(k, on), bg=T.SURFACE)
            control.pack(side="right")
            self.controls[key] = {"option": option, "kind": kind,
                                  "control": control}
        elif kind == "number":
            box = tk.Frame(row, bg=T.SURFACE)
            box.pack(side="right")
            minus = T.Button(
                box, "\u2212", lambda k=key: self._step(k, -1),
                variant="ghost", width=26, height=T.BUTTON_H_TINY,
                font_size=T.SMALL, bg=T.SURFACE)
            minus.pack(side="left")
            shown = T.label(box, store.format_value(option, value), T.SMALL,
                            fg=T.TEXT)
            shown.pack(side="left", padx=6)
            plus = T.Button(
                box, "+", lambda k=key: self._step(k, 1),
                variant="ghost", width=26, height=T.BUTTON_H_TINY,
                font_size=T.SMALL, bg=T.SURFACE)
            plus.pack(side="left")
            self.controls[key] = {"option": option, "kind": kind,
                                  "value": shown, "minus": minus, "plus": plus}
        elif kind == "select":
            control = T.Button(
                row, store.format_value(option, value),
                lambda k=key: self._cycle(k), variant="ghost", width=96,
                height=T.BUTTON_H_TINY, font_size=T.EYEBROW, bg=T.SURFACE)
            control.pack(side="right")
            self.controls[key] = {"option": option, "kind": kind,
                                  "control": control}
        elif kind == "text":
            entry = tk.Entry(
                row, width=18, bg=T.SURFACE2, fg=T.TEXT,
                insertbackground=T.TEXT, relief="flat", font=T.font(T.SMALL),
                highlightthickness=1, highlightbackground=T.LINE,
                highlightcolor=T.ACCENT)
            entry.insert(0, str(value if value is not None else ""))
            entry.pack(side="right")
            entry.bind("<Return>", lambda e, k=key: self._set(k, e.widget.get()))
            entry.bind("<FocusOut>",
                       lambda e, k=key: self._set(k, e.widget.get()))
            self.controls[key] = {"option": option, "kind": kind,
                                  "control": entry}
        else:
            shown = T.label(row, store.format_value(option, value), T.SMALL,
                            fg=T.MUTED)
            shown.pack(side="right")
            self.controls[key] = {"option": option, "kind": kind,
                                  "value": shown}

    def _current(self, key):
        if self.document is None:
            return None
        return store.values_for(self.document).get(key)

    def _set(self, key, value):
        if self.document is None:
            return
        entry = self.controls.get(key)
        if entry is None:
            return
        option = entry["option"]
        cleaned = store.clean_value(option, value)
        if cleaned == self._current(key):
            self._show_value(key, cleaned)
            return
        cleaned, ok = store.update_value(self.document, key, value)
        if cleaned is None:
            return
        if not ok:
            self._log("log.option_failed", "err", name=key)
            return
        self._show_value(key, cleaned)
        self._log("log.option_set", "dim", name=key,
                  value=store.format_value(option, cleaned))
        self._update_reset()

    def _show_value(self, key, value):
        entry = self.controls.get(key)
        if entry is None:
            return
        option = entry["option"]
        kind = entry["kind"]
        if kind == "toggle":
            entry["control"].set(bool(value))
        elif kind == "number":
            entry["value"].configure(text=store.format_value(option, value))
        elif kind == "select":
            entry["control"].set_label(store.format_value(option, value))
        elif kind == "text":
            if entry["control"].get() != str(value):
                entry["control"].delete(0, "end")
                entry["control"].insert(0, str(value))

    def _step(self, key, direction):
        entry = self.controls.get(key)
        if entry is None:
            return
        option = entry["option"]
        current = self._current(key)
        try:
            step = float(option.get("step") or 1.0)
            base = float(current)
        except (TypeError, ValueError):
            return
        value = round(base + direction * step, 6)
        self._set(key, value)

    def _cycle(self, key):
        entry = self.controls.get(key)
        if entry is None:
            return
        choices = entry["option"].get("choices") or []
        if not choices:
            return
        current = self._current(key)
        index = choices.index(current) if current in choices else -1
        self._set(key, choices[(index + 1) % len(choices)])

    def _reset(self):
        if self.document is None:
            return
        if not store.reset_values(self.document):
            self._log("log.option_failed", "err", name="reset")
            return
        self._rebuild()
        self._log("log.option_reset", "dim")

    def _update_reset(self):
        if self.document is None:
            self.reset_btn.set_enabled(False)
            return
        self.reset_btn.set_enabled(store.has_saved(self.document))
