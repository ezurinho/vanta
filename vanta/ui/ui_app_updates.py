"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""

from __future__ import annotations

import ctypes
import os
import sys

from . import theme as T
from .pages import PAGE_CLASSES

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


class UpdateFlowMixin:
    """Update state, staged handoff and update policy."""

    def _paint_update_state(self):
        """The header action names the phase and stays in one place."""
        updates = getattr(self, "updates", None)
        pill = getattr(self, "update_pill", None)
        if updates is None or pill is None:
            return
        state = updates.state
        text = self.t("updates.button")
        tone = T.MUTED
        if state.phase == "checking":
            text = self.t("updates.button_checking")
        elif state.phase == "available":
            text = self.t("updates.notice_available", version=state.latest)
            tone = T.ACCENT
        elif state.phase == "downloading":
            text = self.t("updates.notice_downloading", percent=int(round(state.progress * 100)))
            tone = T.INFO
        elif state.phase == "ready":
            text = self.t("updates.notice_ready")
            tone = T.OK
        elif state.phase == "error":
            text = self.t("updates.button_error")
            tone = T.BAD
        # The update action only shows when a newer release really exists:
        # up to date, checking and a failed check keep the header clean.
        newer = state.phase in ("available", "downloading", "ready")
        if newer:
            pill.set(text, tone=tone)
            if not pill.winfo_manager():
                status = getattr(self, "status_pill", None)
                if status is not None and status.winfo_manager():
                    pill.pack(side="left", padx=(0, 10), before=status)
                else:
                    pill.pack(side="left", padx=(0, 10))
        else:
            pill.pack_forget()
        home = getattr(self, "pages", {}).get("home")
        if home is not None and hasattr(home, "set_update_visible"):
            home.set_update_visible(newer, text)
        if getattr(self, "current_page", None) == "updates":
            page = getattr(self, "pages", {}).get("updates")
            if page is not None:
                page.render()

    def update_button(self):
        """One visible action: check, download, apply, then show the notes."""
        state = self.updates.state
        if state.phase in ("idle", "error"):
            self.updates.start_check()
        elif state.phase == "available":
            self.updates.start_download()
        elif state.phase == "ready":
            self._apply_staged_update(force=True, relaunch=True)
        self.show_page("updates")

    def start_update_check(self):
        """The background launch asks once even though its window is hidden."""
        if self.updates.state.phase != "ready":
            self.updates.start_check(background=True)

    def auto_update_tick(self):
        """The ten-minute automatic ask, driven by the idle tick."""
        updates = getattr(self, "updates", None)
        if updates is None or not getattr(self, "_auto_update", False):
            return False
        if updates.auto_check():
            self._paint_update_state()
            return True
        return False

    def _on_update_focus(self, _event=None):
        """The window came back to the front: ask again, at most once a minute."""
        updates = getattr(self, "updates", None)
        if updates is None or not getattr(self, "_auto_update", False):
            return
        if updates.auto_check(focus=True):
            self._paint_update_state()

    def _apply_staged_update(self, *, force=False, relaunch=False):
        """Apply a staged update: helper first, in-place swap as fallback.

        The helper waits for this process to leave and then applies the
        verified files. When it cannot start twice, a frozen app renames its
        running exe and puts the new one in its place; the caller then starts
        it. A session or an armed bot stops the handoff. User policy stops it
        too: notify mode leaves the zip ready and never applies it on a plain
        close.
        """
        if self.runner is not None:
            # The live/shadow route is another process and is covered by the
            # session lock below; this runner is the sandbox match in here.
            return False
        from ..core.session_lock import active_session

        if active_session() is not None:
            # A live or shadow match is a different process; the file is the
            # shared truth that this window cannot see directly.
            return False
        self._last_handoff = None
        from ..core.updates import pending_update

        if pending_update() is None:
            return True
        if not force and self.updates.mode != "stage":
            return True
        # The controller owns the helper and keeps its reason in `state.error`,
        # so a failed handoff paints a sentence instead of a dead button.
        result = self.updates.apply_staged(parent_pid=os.getpid(), relaunch=relaunch)
        self._last_handoff = result
        if not result.ok:
            self._log(self.t("log.update_failed", error=result.error), "err")
            self._paint_update_state()
            page = getattr(self, "pages", {}).get("updates")
            if page is not None:
                page.render()
            return False
        if result.deferred:
            # The stable launcher started this window and is waiting for it.
            # It applies the files after the process is gone and starts the
            # new version; nothing here touches the running exe.
            self._log("update: the launcher applies it when this window closes", "dim")
        elif result.in_place:
            # The helper failed, but the new exe is already on disk. This
            # window still runs the old image, so the caller must start it.
            self._log("update: helper failed, swapped the executable in place", "dim")
        return True

    def _start_new_exe(self) -> bool:
        """Start the executable a fallback swap just wrote."""
        from ..core.update_handoff import relaunch_in_place
        from ..core.updates import install_root

        if relaunch_in_place(install_root()):
            return True
        message = "the new version is on disk, but it did not start; open VANTA again"
        self.updates.state.phase = "error"
        self.updates.state.error = message
        self._paint_update_state()
        page = getattr(self, "pages", {}).get("updates")
        if page is not None:
            page.render()
        self._log("update applied, but the new app did not start; open it again", "err")
        return False

    def _maybe_apply_update(self):
        """Apply a staged update on launch when the saved policy says stage."""
        if self._auto_applied or not self._auto_update:
            return
        if self.updates.mode != "stage" or self.runner is not None:
            return
        if self.updates.state.phase != "ready":
            return
        self._auto_applied = True
        frozen = bool(getattr(sys, "frozen", False))
        if not self._apply_staged_update(force=True, relaunch=frozen):
            return
        if (
            frozen
            and getattr(self, "_last_handoff", None) is not None
            and self._last_handoff.in_place
            and not self._start_new_exe()
        ):
            return
        self.destroy()

    def set_update_mode(self, mode):
        """Save the policy before changing the controller's state."""
        if mode not in ("notify", "stage"):
            return
        self.settings["update_mode"] = mode
        self._save()
        self.updates.set_mode(mode)
        self._paint_update_state()
