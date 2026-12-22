"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""

from __future__ import annotations

import ctypes
import gc
import math
import os
import time
import tkinter as tk
import webbrowser

from ..core.logview import unique_log_name
from ..core.resources import (
    logs_dir,
    playstyles_dirs,
    settings_path,
    window_geometry,
)
from . import rgb_palette as _rgb
from . import theme as T
from .pages import PAGE_CLASSES
from .ui_tokens import (
    LOG_LINES,
    LOG_TRIM,
    REPO_URL,
    STALL_SECONDS,
    ease_enemies,
    field_view,
    fmt_count,
)
from .ui_widgets import (
    _ORPHAN_IMAGE_TK,
)

# The page classes are exported here for the old `vanta.ui` API, but their
# one owner is `pages.PAGE_CLASSES`; this keeps `__all__` and the bindings
# from drifting when a page is added.
for _key, _page in PAGE_CLASSES:
    globals()[_page.__name__] = _page
del _key, _page

# The layout's floor, in px at 100 %, and the desk margin the restore keeps
# around a window. The default size and the saved size use the same pair.
WINDOW_MIN = (1120, 700)
DESK_MARGIN = (80, 120)


def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass


class LifecycleMixin:
    """Animation, logs, links, close and geometry."""

    def _visible(self) -> bool:
        """The window can actually show a frame (not iconic or withdrawn)."""
        try:
            return self.state() != "iconic" and bool(self.winfo_viewable())
        except tk.TclError:
            return False

    def _tick(self):
        # Frozen when no session runs: the last drawn frame stays on screen.
        # One bad frame must not stop the animation for the rest of the run.
        try:
            self._ticks += 1
            if getattr(self, "_panic_pending", False):
                self.panic_stop()
            if self.updates.poll():
                self._paint_update_state()
            # Ten-minute automatic update ask while the window is open.
            self.auto_update_tick()
            # A staged zip can already be ready before the first tick; this
            # runs every tick and applies it at most once (`_auto_applied`).
            self._maybe_apply_update()
            if self._stalled():
                self.controller._watchdog()
            visible = self._visible()
            if (visible and self.theme == "rgb"
                    and getattr(self, "animations", False)
                    and not _rgb.reduced_motion()):
                _rgb.apply(T, _rgb.hue_at(
                    time.monotonic() - getattr(self, "_rgb_since", 0.0)))
                shell = getattr(self, "shell", None)
                rule = getattr(shell, "title_rule", None)
                if rule is not None:
                    rule._draw()
            if self.runner and self.snaps:
                self._ease_view(self.snaps[-1])
                if self.current_page == "dashboard" and visible:
                    alpha = max(0.0, 1.0 - (time.perf_counter() - self.goal_at) / 1.4)
                    self.pitch.set_view(self.view or None, list(self.trail), alpha)
                    self.draws += 1
                    self._ease_stats()
                    if self._ticks % 2 == 0:
                        self.situation_card.radar.rotate(0.09)
                if time.perf_counter() - self._pulse_at > 0.08:
                    self._pulse_at = time.perf_counter()
                    self._pulse()
        finally:
            # A live match only needs 60 Hz when its field is on screen. On
            # Home the engine keeps running, but repainting a hidden pitch is
            # wasted work and made the whole app feel heavy.
            fast = self.runner is not None and self.current_page == "dashboard" and visible
            self._tick_job = self.after(16 if fast else 50, self._tick)

    def _stalled(self) -> bool:
        """A stall is a live thread that stopped producing frames.

        A finished thread is not stalled: its summary is already queued and
        the poll will paint the real result. Asking `is_alive()` keeps a slow
        moment of Tk from turning a match that was already decided into a
        fake stall that throws the result away.
        """
        runner = self.runner
        if not runner or self.controller._watchdogged or self.paused:
            return False
        gap = time.monotonic() - getattr(runner, "last_progress", 0.0)
        if gap < STALL_SECONDS:
            return False
        return bool(getattr(runner, "is_alive", lambda: True)())

    def _ease_view(self, snap):
        """The field's view: positions glide, readings ease, keys are declared.

        A hand-kept list of eased keys silently dropped `stale` once, so the
        keys come from `FIELD_KEYS` and a test walks that tuple: a drop fails
        the suite instead of vanishing from the screen.
        """
        if not self.view:
            self.view = field_view(snap)
            return
        v = self.view
        k = 0.34

        def glide(a, b):
            return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)

        eased = {}
        if snap.get("player"):
            eased["player"] = (
                glide(v["player"], snap["player"]) if v.get("player") else snap["player"]
            )
        else:
            eased["player"] = None
        eased["enemies"] = ease_enemies(v.get("enemies") or [], snap.get("enemies") or [], k=k)

        ball = snap.get("ball")
        eased["ball"] = glide(v["ball"], ball) if ball and v.get("ball") else ball
        # The ring and the pips glide like the bodies do: a reading that jumps
        # by a tenth of a bar every frame reads as flicker, not as damage.
        for key in ("hp", "ammo", "super"):
            value = snap.get(key)
            old = v.get(key)
            eased[key] = value if value is None or old is None else old + (value - old) * k
        v.clear()
        v.update(field_view(snap))
        v.update(eased)
        v["move"] = snap.get("move") or (0.0, 0.0)

    def _ease_stats(self):
        for key, card in (
            ("fps", self.stat_cards[0]),
            ("frames", self.stat_cards[1]),
            ("actions", self.stat_cards[2]),
        ):
            self.shown[key] += (self.targets[key] - self.shown[key]) * 0.28
            value = int(round(self.shown[key]))
            card.set(fmt_count(value) if key != "fps" else str(value))
        T.fit_stat_row(self.stat_cards)

    def _pulse(self):
        if not self.runner:
            return
        # Breathe the chip's own dot, in its own colour: a paused session must
        # not pulse green just because a thread exists.
        wave = 0.5 + 0.5 * math.sin(time.perf_counter() * 4.0)
        self.status_pill.set_dot_tone(T.mix(self.status_pill.tone, T.TEXT, 0.32 * wave))
        self.status_pill.beat(time.perf_counter())

    # ---------- logging ----------
    def _log(self, key, level="txt", **fmt):
        """A `log.*` key translates here: no caller writes a sentence."""
        self._log_text(self.t(key, **fmt) if key.startswith("log.") else key, level)

    def _log_text(self, text, level="txt"):
        """The engine's own line, relayed as written."""
        stamp = time.strftime("%H:%M:%S")
        page = self.pages["logs"]
        widget = page.text
        # The empty block goes away with the first real line: it is not a
        # record and it must not stay over the session.
        page.hide_empty()
        widget.configure(state="normal")
        # The page decides whether the reader is following, from the view
        # before the append: Tk holds that view across the append and the
        # trim, so a reader up at an error keeps their line while a match
        # writes under it, and only a reader at the end gets the tail.
        follow = page.follows()
        widget.insert("end", "%s  %s\n" % (stamp, text), level)
        # An overnight playstyle error can produce thousands of lines. Keep the
        # visible panel bounded; MatchLogger still has the full session on disk.
        lines = int(widget.index("end-1c").split(".", 1)[0])
        if lines > LOG_LINES + LOG_TRIM:
            widget.delete("1.0", "%d.0" % (lines - LOG_LINES + 1))
        if follow:
            widget.see("end")
        widget.configure(state="disabled")
        # 0.7.9: a filter that is on keeps hiding the lines that do not
        # match as the engine writes; the new line is already in the widget.
        var = getattr(page, "filter_var", None)
        if var is not None and var.get().strip():
            page.apply_filter()

    def clear_log(self):
        widget = self.pages["logs"].text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")
        # The rail reports like a scrollbar (`set`): the cleared session
        # is told straight to it instead of trusting Tk to report it.
        page = self.pages["logs"]
        page.rail.set(*widget.yview())
        page.placeholder()
        # The filter goes with the console: the next session starts whole.
        if hasattr(page, "reset_filter"):
            page.reset_filter()
        self._noted_save_error = None

    def copy_log(self):
        """0.7.1: the visible console, from the first line to the last, on the
        clipboard. An empty console copies nothing and says so; the count is
        the real number of lines kept in the panel, not the disk log."""
        widget = self.pages["logs"].text
        text = widget.get("1.0", "end-1c").rstrip("\n")
        if not text.strip():
            self._log("log.copy_empty", "dim")
            return
        lines = text.count("\n") + 1
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except tk.TclError:
            return
        self._log("log.copied", "ok", lines=lines)

    def save_log(self):
        """0.7.2: write the visible console to a timestamped file in the logs
        folder. An empty console writes nothing and says so; the file name
        carries the local time so two saves in a row never overwrite."""
        widget = self.pages["logs"].text
        text = widget.get("1.0", "end-1c").rstrip("\n")
        if not text.strip():
            self._log("log.save_empty", "dim")
            return
        try:
            folder = logs_dir()
            os.makedirs(folder, exist_ok=True)
            # 0.7.9: two saves inside the same second used to share one name
            # and overwrite the first file; a taken name now gets -2, -3, ...
            name = unique_log_name(
                time.strftime("%Y%m%d-%H%M%S"),
                lambda candidate: os.path.exists(os.path.join(folder, candidate)))
            with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text + "\n")
        except OSError:
            self._log("log.save_failed", "err")
            return
        self._log("log.saved", "ok", name=name)

    # ---------- folders and links ----------
    def _open(self, path):
        try:
            os.startfile(path)  # noqa: S606 - Explorer for the user's own folder
        except (AttributeError, OSError):
            webbrowser.open(path)

    def open_logs(self):
        self._open(logs_dir())

    def open_session(self, path):
        """Open one recorded session: the file a History row stands for."""
        if not path or not os.path.isfile(path):
            self._log(self.t("log.session_gone"), "err")
            return
        self._open(path)

    def open_data(self):
        self._open(os.path.dirname(settings_path()))

    def open_playstyles(self):
        self._open(playstyles_dirs()[1])

    def open_repo(self):
        webbrowser.open(REPO_URL)

    def open_release(self, url: str = ""):
        """Open the latest release's notes, or the releases list before a check."""
        target = str(url or "").strip()
        if not target.startswith("https://github.com/ezurinho/vanta/releases"):
            target = REPO_URL + "/releases/latest"
        webbrowser.open(target)

    # ---------- command palette ----------
    def toggle_palette(self):
        if self.palette_open:
            self.close_palette()
        else:
            self.palette.open()

    def close_palette(self):
        self.palette.close()

    def _release_pages(self):
        """Drop the pages and the faces they keep, while Tk is alive."""
        for page in list(getattr(self, "pages", {}).values()):
            try:
                T.drop_images(page)
                page.destroy()
            except tk.TclError:
                pass
        self.pages = {}
        self._portraits = {}
        gc.collect()

    def destroy(self):
        self._slide_id += 1
        for job in (
            getattr(self, "_poll_job", None),
            getattr(self, "_tick_job", None),
            getattr(self, "_restart_job", None),
            getattr(self, "_mode_job", None),
        ):
            if job:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.cancel_timer()
        # The pages and the portrait cache hold the PhotoImages; drop both
        # while the interpreter still runs so each image deletes its Tk
        # image here and not from the GC after the root is gone.
        self._release_pages()
        # Cached Font objects belong to this interpreter; let them finalize
        # before the root goes away (Tcl_AsyncDelete at process exit).
        T.clear_fonts()
        # A Tk image whose __del__ runs after the root is gone calls Tcl from
        # the GC and can abort the interpreter with Tcl_AsyncDelete. Delete it
        # while the interpreter is alive, then detach it from Tk.
        icon = getattr(self, "_icon", None)
        if icon is not None:
            try:
                icon.tk.call("image", "delete", icon.name)
            except Exception:
                pass
            icon.tk = _ORPHAN_IMAGE_TK
            self._icon = None
        super().destroy()

    def _restore_geometry(self):
        """Open where the last close left the window, if that place still fits.

        The default above is the layout's size; this only applies after the
        user has closed the window once and the saved place still fits the
        desktop. The floor is the same one the default minimum uses, so a
        saved size below it opens at the floor instead of lying about it.
        """
        saved = window_geometry(self.settings.get("window"))
        if not self._persist or saved is None:
            return
        saved_w, saved_h, saved_x, saved_y = saved
        vx = self.winfo_vrootx()
        vy = self.winfo_vrooty()
        vw = self.winfo_vrootwidth() or self.winfo_screenwidth()
        vh = self.winfo_vrootheight() or self.winfo_screenheight()
        saved_w = min(max(saved_w, min(WINDOW_MIN[0], vw - DESK_MARGIN[0])), vw - DESK_MARGIN[0])
        saved_h = min(max(saved_h, min(WINDOW_MIN[1], vh - DESK_MARGIN[1])), vh - DESK_MARGIN[1])
        saved_x = min(max(saved_x, vx - saved_w + DESK_MARGIN[0]), vx + vw - DESK_MARGIN[0])
        # A monitor above the primary has a negative y; `vy` is the top of the
        # virtual desktop, not the primary's 0, so a window there stays there.
        saved_y = min(max(saved_y, vy - saved_h + DESK_MARGIN[1]), vy + vh - DESK_MARGIN[1])
        # `%+d` writes -1050, not +-1050: a window on a left or top monitor
        # has a negative position, and the saved string has to parse next run.
        self.geometry("%dx%d%+d%+d" % (saved_w, saved_h, saved_x, saved_y))

    def _remember_geometry(self):
        """Save the size and the place; a minimised window has neither."""
        if not self._persist or self.state() != "normal":
            return
        try:
            width, height = self.winfo_width(), self.winfo_height()
            x, y = self.winfo_x(), self.winfo_y()
        except tk.TclError:
            return
        if width < 640 or height < 480:
            return
        self.settings["window"] = "%dx%d%+d%+d" % (width, height, x, y)

    def _close(self):
        self._remember_geometry()
        self.stop_panic_key()
        # Closing the window is a shutdown, not a Stop button: cancel the next
        # match, ask the runner to leave and wait briefly before Tk goes. The
        # controller owns that order so a close cannot skip one of its steps.
        controller = getattr(self, "controller", None)
        if controller is not None:
            try:
                controller.shutdown()
            except Exception as exc:
                # Still close, but leave the failure in the log rather than
                # losing it behind a bare except.
                self._log(self.t("log.ui_error", error=repr(exc)), "err")
        try:
            self.finish_session_summary()
        except Exception as exc:
            self._log(self.t("log.ui_error", error=repr(exc)), "err")
        self._save()
        # The helper starts before Tk goes; it waits for this PID and then
        # applies the verified files. In notify mode it leaves them staged.
        self._apply_staged_update()
        self.destroy()
