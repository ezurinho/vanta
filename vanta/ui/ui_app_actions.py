"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tkinter as tk

from ..core import brawler_styles, mapdata, panic, playstyle_import
from ..core.brawlers import BY_ID
from ..core.modes import MODES, get
from ..core.recommend import playstyle_path_for
from ..core.resources import (
    AUTO_NEXT_MODES,
    app_data_dir,
    logs_dir,
    playstyles_dirs,
    save_settings,
)
from . import theme as T
from .i18n import LANGUAGES
from .i18n import normalise as normalise_language
from .pages import PAGE_CLASSES, save_error_text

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



class ActionsMixin:
    """Session actions, modes, picks and settings."""

    def start(self, *, _auto: bool = False):
        """Start a session; the controller owns the loop."""
        self.controller.start(_auto=_auto)

    def stop(self):
        """Stop the session, and cancel any mode restart waiting for it."""
        self._mode_restart = False
        job, self._mode_job = getattr(self, "_mode_job", None), None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.controller.stop()

    def toggle_pause(self):
        """Pause the world, not the app: the clock and the taps stop."""
        self.controller.toggle_pause()

    def toggle(self):
        if self.runner:
            # A blocked source has no Stop. Space is not a close key: the
            # named Close VANTA button is, so a held key cannot end the
            # app by surprise.
            if not self.controller._watchdogged:
                self.stop()
        else:
            self.start()

    def primary_action(self) -> bool:
        """Close a source Python cannot join; `False` means use the usual one."""
        if not self.runner or not self.controller._watchdogged:
            return False
        self._close()
        return True





    def _status(self, text, tone, fill=None, border=None, rail=None):
        """One owner for the top status: pill, rail label and rail dot.

        Painting the three from one call means a state cannot show one colour
        in the pill and another in the rail, which is the drift that once left
        a failed session looking retried in one place and failed in the other.
        """
        self.status_pill.set(text, tone=tone,
                             fill=T.SURFACE2 if fill is None else fill,
                             border=T.LINE if border is None else border)
        self._sync_home()
        # The rail's foot names the build, not the session: the top pill and
        # the Home hero already say the state, and three «Idle» read as three
        # owners. The dot still takes the state's colour.
        rail_text = (self.t("rail.local") if text == self.t("stage.idle")
                     else text)
        self._tint_rail(rail_text, tone if rail is None else rail)

    def _tint_rail(self, text, tone):
        """The rail says the state at once and its colours settle with it."""
        self.rail_state.configure(text=text)
        fade = getattr(self, "_rail_fade", None)
        if fade is None:
            current = self.rail_state.cget("fg")
            fade = self._rail_fade = T.ColorFade(current, current, current)
            self._rail_job = None
            self.bind("<Destroy>", self._stop_rail_fade, add="+")
        fade.to(tone, tone, tone)
        if not self.animations:
            fade.finish()
            self.rail_state.configure(fg=tone)
            self.rail_dot.itemconfigure("dot", fill=tone)
            return
        if self._rail_job is None:
            self._rail_job = self.after(16, self._tint_rail_step)

    def _tint_rail_step(self):
        self._rail_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        fade = getattr(self, "_rail_fade", None)
        if not alive or fade is None:
            return
        if fade.step():
            self.rail_state.configure(fg=fade.shown[0])
            self.rail_dot.itemconfigure("dot", fill=fade.shown[0])
        if fade.left and self._rail_job is None:
            self._rail_job = self.after(16, self._tint_rail_step)

    def _stop_rail_fade(self, _event=None):
        job, self._rail_job = getattr(self, "_rail_job", None), None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        fade = getattr(self, "_rail_fade", None)
        if fade is not None:
            fade.finish()

    def _live_ui(self, live: bool):
        if not live:
            self.paused = False
            self._pause_event.clear()
        self.session_card.set_live(live)
        if live:
            self._status(self.t("home.running"), T.OK,
                         fill=T.mix(T.SURFACE, T.OK, 0.10),
                         border=T.mix(T.LINE, T.OK, 0.35), rail=T.TEXT)
        else:
            self._status(self.t("stage.idle"), T.MUTED)
        self.live_card.set_live(live)
        # The situation card is the last frame's readings: at rest it must
        # say waiting, not keep a health bar from a match that already ended.
        self.situation_card.set_live(live)
        if not live:
            self.session_card.set_state("home.ready")
            # A stopped clock is 0:00, so its note cannot keep «de 02:30».
            self.session_card.clock_note.configure(text=self.t("session.open"))
        self._sync_home()

    def _resume_mode(self):
        """Start the mode chosen while the old session was still leaving."""
        if not self._mode_restart:
            return
        self._mode_restart = False
        job, self._mode_job = self._mode_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        if self.runner is None:
            self._mode_job = self.after(10, self.start)

    def _sync_home(self):
        """The start page mirrors the app; it never decides anything itself."""
        page = getattr(self, "pages", {}).get("home")
        if page is not None:
            page.sync()

    def _apply_mode(self, mode_id, restart=True, save=True):
        self.mode_id = mode_id
        mode = get(mode_id)
        found = mapdata.default(mode_id)
        self.map_id = found.id if found is not None else ""
        self.session_card.set_mode(mode)
        if self.current_page == "dashboard":
            # A hidden session card takes its map render on the dashboard's
            # first show: the app starts on Home, and that render decoded
            # there was CPU the user never saw.
            self.session_card.set_map(self.map_id)
        self._refresh_pick()
        self.session_card.set_playstyle(
            os.path.basename(self._effective_playstyle()))
        if self.current_page == "dashboard":
            # A hidden dashboard takes its mode strip's rows on show: a
            # refresh here decoded five map renders on the Home screen.
            self.queue_card.refresh()
        if hasattr(self, "pages"):
            queue = self.pages["queue"]
            if self.current_page == "queue":
                queue.refresh()
            else:
                queue.invalidate()
        # One owner for the mode change: the Home mirrors the app from
        # here, not from a private callback on every rail card.
        self._sync_home()
        if save:
            self.settings["mode"] = mode_id
            self._save()
        if restart and self.runner:
            # The stop is asynchronous now: the new session starts when the
            # old one has really left, not beside a thread still reading.
            # Set the restart after Stop, or Stop would cancel it.
            self.stop()
            self._mode_restart = True

    def set_mode(self, mode_id):
        """Switch mode and let the mode choose both halves of the auto pick.

        A pin is a choice for the mode it was made in. Carrying it into every
        other mode is how the grid ended up looking pinned everywhere, so a
        mode change clears it and the recommendation takes over. The play file
        follows the mode too, unless the loaded file is a custom one.
        """
        if mode_id not in MODES:
            return
        changed = mode_id != self.mode_id
        followed = False
        if changed and self.pinned:
            self.pinned = ""
            self.settings["pinned"] = ""
            self._log(self.t("log.pin_clear"), "dim")
        # Outside `changed`: selecting the mode already active is how a user
        # repairs a stale file. A custom file outside the bundled folder is
        # still theirs and is never replaced.
        bundled = os.path.abspath(playstyles_dirs()[0])
        current_dir = os.path.dirname(os.path.abspath(self.playstyle_file))
        if current_dir == bundled:
            wanted = playstyle_path_for(mode_id)
            if wanted and os.path.abspath(wanted) != os.path.abspath(
                    self.playstyle_file):
                self.playstyle_file = wanted
                self.settings["playstyle"] = os.path.basename(wanted)
                followed = True
        # Re-selecting the active mode is a no-op unless it repaired the file;
        # otherwise it would stop and restart a healthy session for nothing.
        self._apply_mode(mode_id, restart=changed or followed)
        if changed or followed:
            self._log(self.t("log.mode", mode=get(mode_id).name,
                             brawler=self.pick.name,
                             file=os.path.basename(self.playstyle_file)), "ok")
        if self.current_page == "settings":
            self.pages["settings"].refresh_mode()

    def _effective_playstyle(self, brawler_id=None):
        """The file the pick runs: its own override, else the global one."""
        return brawler_styles.effective_playstyle(
            (getattr(self, "settings", {}) or {}).get("brawler_playstyles"),
            brawler_id or getattr(getattr(self, "pick", None), "id", ""),
            self.playstyle_file)

    def set_playstyle(self, path):
        if not os.path.isfile(path):
            return
        self.playstyle_file = path
        bundled = os.path.dirname(os.path.abspath(path)) == os.path.abspath(
            playstyles_dirs()[0])
        self.settings["playstyle"] = os.path.basename(path) if bundled else path
        self.session_card.set_playstyle(
            os.path.basename(self._effective_playstyle()))
        notice = getattr(self, "coach_notice", None)
        if isinstance(notice, dict) and notice.get("new") == os.path.basename(path).strip().lower():
            self.coach_notice = None
        self._save()
        self._log(self.t("log.playstyle", file=os.path.basename(path)), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload_async()
        if self.current_page == "settings":
            self.pages["settings"].refresh_mode()
        if self.runner:
            self.stop()
            self.start()

    def set_brawler_style(self, brawler_id, name):
        """Save one brawler's playstyle override; empty means use global."""
        brawler_id = str(brawler_id or "").strip().lower()
        if brawler_id not in BY_ID:
            return False
        mapping = dict(brawler_styles.normalise(
            (getattr(self, "settings", {}) or {}).get("brawler_playstyles")))
        clean = brawler_styles.normalise({brawler_id: name})
        if clean:
            mapping[brawler_id] = clean[brawler_id]
        else:
            mapping.pop(brawler_id, None)
        self.settings["brawler_playstyles"] = mapping
        self._save()
        return True

    def cycle_brawler_style(self, brawler_id=None):
        """Cycle one brawler through use global and every playstyle file."""
        brawler_id = str(brawler_id or getattr(self.pick, "id", "")).strip().lower()
        if brawler_id not in BY_ID:
            return ""
        styles = (getattr(self, "settings", {}) or {}).get(
            "brawler_playstyles")
        mapping = brawler_styles.normalise(styles)
        names = brawler_styles.available_names()
        chosen = brawler_styles.next_style(mapping, brawler_id, names)
        self.set_brawler_style(brawler_id, chosen)
        if chosen:
            text = self.t("log.brawler_style", brawler=brawler_id, file=chosen)
        else:
            text = self.t("log.brawler_style_global", brawler=brawler_id)
        self._log(text, "dim")
        if hasattr(self, "session_card"):
            self.session_card.set_playstyle(
                os.path.basename(self._effective_playstyle()))
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None and self.current_page == "brawlers":
            page.refresh_hero()
        if self.runner:
            self.stop()
            self.start()
        return chosen

    def reload_playstyles(self):
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload_async()
        self._log(self.t("log.playstyles"), "dim")

    def import_playstyle(self, source=None):
        """Import a .pyla file the user picks into the user playstyles folder.

        The file dialog only opens on a click; tests pass `source` directly.
        A broken file or a used id is refused with the parser's own sentence.
        """
        if source is None:
            from tkinter import filedialog
            source = filedialog.askopenfilename(
                title=self.t("playstyles.import.title"),
                filetypes=[(self.t("playstyles.import.filter"), "*.pyla"),
                           ("*.*", "*.*")])
        if not source:
            return None
        result = playstyle_import.import_playstyle(source)
        if not result.get("ok"):
            self._log(self.t("log.playstyle_import_failed",
                             error=result.get("error", "")), "err")
            return result
        self._log(self.t("log.playstyle_imported",
                         name=os.path.basename(result["path"])), "ok")
        if self.current_page == "playstyles":
            self.pages["playstyles"].reload_async()
        return result

    # ---------- panic key ----------

    def start_panic_key(self):
        """Register the global panic key; a taken key is logged, not fatal."""
        self.stop_panic_key()
        listener = panic.PanicListener(panic.PANIC_KEY, self._panic_fired)
        ok = listener.start()
        self.panic_listener = listener
        chord = panic.label(panic.PANIC_KEY)
        if ok:
            self._log("log.panic_on", "dim", chord=chord)
        else:
            self._log("log.panic_off", "dim", chord=chord,
                      reason=listener.error or "not available")
        return ok

    def stop_panic_key(self):
        listener, self.panic_listener = getattr(self, "panic_listener", None), None
        if listener is not None:
            listener.stop()

    def _panic_fired(self):
        """The listener thread: write the stop file and flag the window."""
        panic.write_stop_file()
        self._panic_pending = True

    def panic_stop(self):
        """Stop the session now; runs on Tk's thread from the tick.

        The listener already wrote the stop file for a standalone live run.
        When this window owns the runner it stops it here and removes the
        file, so a later live run never reads a stale stop request.
        """
        self._panic_pending = False
        if self.runner:
            self._log("log.panic_stop", "ok")
            self.stop()
            panic.clear_stop_file()
            return True
        self._log("log.panic_idle", "dim")
        return False

    def finish_session_summary(self):
        """Write this run's matches and keep a short summary for Profile."""
        if not getattr(self, "_persist", False):
            return None
        controller = getattr(self, "controller", None)
        rows = list(getattr(controller, "run_rows", []) or [])
        if not rows:
            return None
        from ..core import coach as coach_core
        result = coach_core.write_session_summary(rows, logs_dir())
        if controller is not None:
            controller.run_rows = []
        data = result["data"]
        self.last_session_summary = data
        self.settings["last_session_summary"] = data
        rate = data.get("win_rate")
        self._log(self.t(
            "log.session_closed", matches=data["matches"],
            rate=("%d%%" % round(rate * 100)) if rate is not None else "\u2014",
            goals=data["goals"], path=result["markdown"]), "ok")
        self._save()
        return result

    def update_coach_notice(self):
        """Flag a changed own-data playstyle pick in the Playstyles coach."""
        if not getattr(self, "_persist", False):
            return None
        from ..core import coach as coach_core
        from ..core.resources import list_playstyles
        current = os.path.basename(self.playstyle_file or "").strip().lower()
        names = []
        try:
            names = [os.path.basename(entry.get("path") or "")
                     for entry in list_playstyles()]
        except (OSError, TypeError, ValueError):
            names = []
        report = coach_core.playstyle_report(
            self.learning, self.mode_id, current=current,
            available=names or None)
        rec = str(report.get("recommended") or "")
        if not rec:
            return None
        seen = self.settings.get("coach_seen")
        if not isinstance(seen, dict):
            seen = {}
        prev = str(seen.get(self.mode_id) or "")
        if not prev:
            seen[self.mode_id] = rec
            self.settings["coach_seen"] = seen
            return None
        if rec == prev:
            return None
        seen[self.mode_id] = rec
        self.settings["coach_seen"] = seen
        pick = report.get("pick") or {}
        if rec != current:
            self.coach_notice = {
                "mode": self.mode_id, "old": prev, "new": rec,
                "wins": int(pick.get("wins") or 0),
                "losses": int(pick.get("losses") or 0),
                "finished": int(pick.get("finished") or 0),
                "rate": pick.get("win_rate") or 0.0,
            }
            self._log(self.t("log.coach_changed", old=prev, new=rec), "ok")
        return self.coach_notice

    def dismiss_coach_notice(self):
        self.coach_notice = None
        page = getattr(self, "pages", {}).get("playstyles")
        if page is not None and getattr(page, "coach", None) is not None:
            page.coach.refresh()

    def export_coach(self):
        """Write the own-data coach report and name the file in the log."""
        from ..core import coach as coach_core
        result = coach_core.export_coach_report(
            self.learning, self.mode_id, app_data_dir(),
            current_playstyle=os.path.basename(self.playstyle_file or ""))
        self._log(self.t("log.coach_exported", path=result["path"]), "ok")
        return result

    def export_coach_html(self):
        """Write only the self-contained HTML report and log its path."""
        from ..core import coach as coach_core
        result = coach_core.export_coach_html(
            self.learning, self.mode_id, app_data_dir(),
            current_playstyle=os.path.basename(self.playstyle_file or ""))
        self._log(self.t("log.coach_html_exported", path=result["path"]), "ok")
        return result

    def pin_coach_best(self):
        """Pin the brawler the own-data coach trusts; no-op without data."""
        from ..core import coach as coach_core
        best = coach_core.brawler_progress(self.learning, limit=1).get("best")
        if best:
            self.set_pinned(best["id"])
            return best["id"]
        return ""

    def set_recording(self, value):
        self.recording = bool(value)
        self.settings["record"] = self.recording
        self._save()
        self._log(self.t("log.recording_on" if value else "log.recording_off"),
                  "dim")

    def set_dark_mode(self, value):
        """Save the palette. The window keeps its current one until a restart."""
        self.dark_mode = bool(value)
        self.rgb_mode = False
        self.settings["theme"] = "dark" if self.dark_mode else "light"
        self._save()
        self._log(self.t("log.theme_dark" if self.dark_mode else "log.theme_light"),
                  "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_theme"):
            page.refresh_theme()

    def set_rgb_mode(self, value):
        """Save the RGB palette: dark ramp with a hue that walks the wheel."""
        self.rgb_mode = bool(value)
        self.dark_mode = True
        self.settings["theme"] = "rgb" if self.rgb_mode else "dark"
        self._save()
        self._log(self.t("log.theme_rgb" if self.rgb_mode else "log.theme_dark"),
                  "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_theme"):
            page.refresh_theme()

    def set_auto_next_mode(self, mode):
        """Choose what follows a result: off, next match, or a direct rematch.

        One setter owns the boolean, the three-way mode and the pending timer,
        so the window cannot save `off` while a queued match is still armed.
        """
        mode = mode if mode in AUTO_NEXT_MODES else "next"
        self.auto_next_mode = mode
        self.auto_next = mode != "off"
        self.settings["auto_next_mode"] = mode
        self.settings["auto_next"] = self.auto_next
        self._save()
        if not self.auto_next and self.controller._auto_job:
            self.controller._cancel_next()
        self._log(self.t("log.next_mode", mode=self.t("settings.next." + mode)),
                  "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_next_mode"):
            page.refresh_next_mode()

    def set_auto_next(self, value):
        """Backward-compatible boolean switch: off or next match."""
        self.set_auto_next_mode("next" if value else "off")



    # ---------- auto pick ----------
    def _refresh_pick(self, pick_only=False):
        self.pick = self.picker.choose(self.mode_id, pinned=self.pinned,
                                       auto=self.autopick,
                                       learning=self.learning)
        if hasattr(self, "session_card"):
            self.session_card.set_brawler(self.pick)
            self.session_card.set_playstyle(
                os.path.basename(self._effective_playstyle()))
        page = getattr(self, "pages", {}).get("brawlers")
        if page is not None and self.current_page == "brawlers":
            if pick_only:
                page.refresh_pick()
            else:
                page.refresh()
        elif page is not None:
            page.refresh_hero()
            page.dirty = True
        self._sync_home()

    def _pick_changed(self, pick_only=False):
        """One owner for the side effects of changing the pin or the mode."""
        self.settings["autopick"] = self.autopick
        self.settings["pinned"] = self.pinned
        self._save()
        self._refresh_pick(pick_only=pick_only)
        if self.current_page == "settings":
            self.pages["settings"].refresh_brawler()
        if self.runner:
            self.stop()
            self.start()

    def set_pinned(self, brawler_id):
        """Pin a brawler for every mode; the same one again clears the pin."""
        brawler_id = str(brawler_id or "")
        if brawler_id and brawler_id not in BY_ID:
            return
        if brawler_id and not self.autopick:
            self.autopick = True          # a tap is a deliberate choice
        self.pinned = "" if self.pinned == brawler_id else brawler_id
        self._pick_changed(pick_only=True)
        self._log(self.t("log.pin_clear") if not self.pinned
                  else self.t("log.pinned_match", match=self.pick.match), "dim")

    def set_autopick(self, value):
        self.autopick = bool(value)
        if not self.autopick:
            self.pinned = ""
        self._log(self.t("log.autopick_on" if value else "log.autopick_off"),
                  "dim")
        self._pick_changed(pick_only=True)

    def set_language(self, code):
        """Save the next language; the window keeps its current words."""
        code = normalise_language(code)
        self.settings["language"] = code
        self._save()
        self._log(self.t("log.language", code=LANGUAGES[code]), "dim")
        page = getattr(self, "pages", {}).get("settings")
        if page is not None and hasattr(page, "refresh_language"):
            page.refresh_language()

    def restart_app(self):
        """Relaunch the frozen app so the saved language is read again."""
        if self.runner:
            if self.controller._watchdogged:
                self._restart_job = None
                self._log(self.t("log.restart_blocked"), "err")
                return
            if not self.controller._stopping:
                self.stop()
            # Do not start a second process beside a runner still leaving.
            # Check again from Tk instead of waiting on its join.
            if self._restart_job is None:
                self._restart_job = self.after(150, self.restart_app)
            return
        self._restart_job = None
        self._remember_geometry()
        self._save()
        from ..core.updates import pending_update
        waiting = pending_update() is not None
        frozen = bool(getattr(sys, "frozen", False))
        if waiting:
            if not self._apply_staged_update(force=True, relaunch=frozen):
                return
            in_place = (getattr(self, "_last_handoff", None) is not None
                        and self._last_handoff.in_place)
            if frozen:
                if in_place and not self._start_new_exe():
                    return
                # A working helper or the stable launcher applies the files
                # and relaunches; starting a second exe here would race it.
                # A fallback swap has no helper, so this window starts the
                # new exe itself.
                self.destroy()
                return
            self._log(self.t("settings.restart_dev"), "dim")
            # The source helper needs this process to leave before it can
            # replace the files, exactly like the frozen one. Closing only
            # the window would leave the parent alive and the helper waiting.
            self.destroy()
            return
        if not frozen:
            self._log(self.t("settings.restart_dev"), "dim")
            return
        command = [sys.executable]
        try:
            from ..core.input import hidden_kwargs
            from ..core.launcher import launcher_exe
            from ..core.updates import exe_looks_valid
            if exe_looks_valid(launcher_exe()):
                # A plain restart must go back through the stable entry, or
                # the new window would have no launcher to apply an update.
                command = [launcher_exe()]
            subprocess.Popen(command, close_fds=True, **hidden_kwargs())
        except (OSError, ImportError) as exc:
            self._log(self.t("log.restart_failed", error=exc), "err")
            return
        self.destroy()

    def _save(self):
        if not self._persist:
            return
        save_settings(self.settings)
        self._note_save_errors()

    def _note_save_errors(self):
        """Make a failed save visible outside Settings the moment it happens."""
        page = getattr(self, "pages", {}).get("settings")
        if page is not None:
            page.refresh_persistence()
        message = save_error_text(self)
        if not message:
            self._noted_save_error = None
        elif (message != getattr(self, "_noted_save_error", None)
              and "logs" in getattr(self, "pages", {})):
            self._noted_save_error = message
            self._log(self.t("log.save_failed", error=message), "err")

    # ---------- data ----------




