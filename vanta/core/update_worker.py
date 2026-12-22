"""The update state shared by the page and the header notice.

This module keeps the network and disk work off the Tk thread. It owns a
small state machine and a queue; the app polls it from its normal tick and
paints the result. Nothing here calls a widget, so a test can drive it with
fakes without creating a window.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from dataclasses import dataclass

from .updates import (
    DEFAULT_REPO,
    ChecksumError,
    Downloaded,
    ReleaseError,
    UpdateCheck,
    UpdateError,
    UpdateNetworkError,
    check_for_update,
    clear_pending,
    compare_versions,
    download_update,
    pending_update,
    read_cached_check,
    stage_update,
    write_cached_check,
)

MODES = ("notify", "stage")

# Automatic checks: one fresh GitHub ask every ten minutes while the window
# is open, and one when the window comes back to the front, but never more
# than once a minute from focus events (alt-tab storms would hammer the API).
AUTO_CHECK_INTERVAL = 10 * 60.0
AUTO_FOCUS_GAP = 60.0


@dataclass
class UpdateState:
    current: str
    phase: str = "idle"
    check: UpdateCheck | None = None
    error: str = ""
    progress: float = 0.0
    pending_version: str = ""
    pending_published: str = ""
    pending_changelog: str = ""

    @property
    def latest(self) -> str:
        if self.check is not None:
            return self.check.version
        return self.pending_version

    @property
    def published(self) -> str:
        if self.check is not None:
            return self.check.published
        return self.pending_published


class UpdateController:
    """One check or download at a time, never on the caller's thread."""

    def __init__(
        self,
        *,
        current: str,
        repo: str,
        mode: str = "notify",
        data_dir: str | None = None,
        target: str | None = None,
        opener=None,
    ):
        self.current = current
        try:
            from .updates import normalise_repo

            self.repo = normalise_repo(os.environ.get("VANTA_UPDATE_REPO") or repo or DEFAULT_REPO)
        except UpdateError:
            self.repo = str(repo or "")
        self.mode = mode if mode in MODES else "notify"
        self.data_dir = data_dir
        self.target = target
        self.opener = opener
        self.state = UpdateState(current=current)
        self._queue: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._download_requested = False
        self._last_auto: float | None = None
        staged = pending_update(data_dir)
        if staged is not None:
            try:
                usable = compare_versions(staged.get("version"), current) > 0
            except UpdateError:
                usable = False
            if not usable:
                # A zip staged by an older install must not downgrade this
                # one. Discard the manifest, not the program or user data.
                clear_pending(data_dir)
            else:
                self._remember_pending(staged)

    # ---------- state ----------
    def _remember_pending(self, manifest: dict) -> None:
        self.state.phase = "ready"
        self.state.pending_version = str(manifest.get("version") or "")
        self.state.pending_published = str(manifest.get("published") or "")
        self.state.pending_changelog = str(manifest.get("changelog") or "")

    @property
    def busy(self) -> bool:
        return bool(self._thread is not None and self._thread.is_alive())

    def _start(self, work) -> bool:
        if self.busy:
            return False
        self._thread = threading.Thread(target=work, daemon=True, name="vanta-updates")
        self._thread.start()
        return True

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            return
        self.mode = mode
        if mode == "stage" and self.state.phase == "available":
            self._download_requested = True
        if mode == "stage" and self.state.phase == "available" and not self.busy:
            self.start_download()

    # ---------- check ----------
    def _adopt_check(self, check: UpdateCheck) -> bool:
        """Paint a check the caller already has (cache or a finished fetch)."""
        self.state.check = check
        self.state.error = ""
        self.state.progress = 0.0
        if check.available and self.mode == "stage":
            self._download_requested = False
            return self.start_download()
        self.state.phase = "available" if check.available else "uptodate"
        return True

    def start_check(self, *, force: bool = False, background: bool = False) -> bool:
        """Ask GitHub, or adopt the six-hour cache unless this is a click.

        `background` is the automatic launch check. Its failure is silence:
        no sentence, no notice; the page stays "not checked yet" instead of
        claiming either an update or an error it cannot see.
        """
        if self.busy:
            return False
        if not force:
            cached = read_cached_check(self.current, repo=self.repo, data_dir=self.data_dir)
            if cached is not None:
                return self._adopt_check(cached)
        self.state.phase = "checking"
        self.state.error = ""
        self.state.progress = 0.0
        self._download_requested = False
        if background:
            # A launch check counts as the last automatic one, so the first
            # tick does not ask GitHub a second time for the same answer.
            self._last_auto = time.monotonic()

        def work():
            try:
                result = check_for_update(self.current, repo=self.repo, opener=self.opener)
            except (UpdateNetworkError, ReleaseError, UpdateError) as exc:
                if background:
                    self._queue.put(("quiet",))
                else:
                    kind = "network" if isinstance(exc, UpdateNetworkError) else "release"
                    self._queue.put(("error", kind, str(exc)))
            except Exception as exc:  # a worker must not kill the app
                if background:
                    self._queue.put(("quiet",))
                else:
                    self._queue.put(("error", "unexpected", str(exc)))
            else:
                self._queue.put(("check", result))

        return self._start(work)

    def auto_check(self, *, now: float | None = None, focus: bool = False,
                   enabled: bool = True) -> bool:
        """Automatic check: ten-minute timer, or a quicker one on focus.

        Returns True when a fresh request was started. Busy work, a staged
        update waiting for a restart and its download are never interrupted;
        the timer is bypassed for a real ask so a stale six-hour cache cannot
        hide a release published while the window stayed open.
        """
        if not enabled or self.busy:
            return False
        if self.state.phase in ("ready", "downloading"):
            return False
        stamp = time.monotonic() if now is None else float(now)
        if self._last_auto is not None:
            gap = AUTO_FOCUS_GAP if focus else AUTO_CHECK_INTERVAL
            if stamp - self._last_auto < gap:
                return False
        started = self.start_check(force=True, background=True)
        if started:
            self._last_auto = stamp
        return started

    # ---------- download ----------
    def start_download(self) -> bool:
        check = self.state.check
        if check is None or not check.available:
            return False
        if self.busy:
            # The check thread may still be leaving when the page paints its
            # result. Keep the request and let poll() start it as soon as the
            # lane is free; the page still names the downloading state.
            self._download_requested = True
            self.state.phase = "downloading"
            self.state.error = ""
            return True
        self._download_requested = False
        self.state.phase = "downloading"
        self.state.error = ""
        self.state.progress = 0.0

        def progress(done: int, total: int) -> None:
            self._queue.put(("progress", done, total))

        def work():
            downloaded: Downloaded | None = None
            try:
                downloaded = download_update(check, opener=self.opener, progress=progress)
                manifest = stage_update(downloaded, data_dir=self.data_dir, target=self.target)
            except ChecksumError as exc:
                self._queue.put(("error", "checksum", str(exc)))
            except ReleaseError as exc:
                self._queue.put(("error", "release", str(exc)))
            except UpdateNetworkError as exc:
                self._queue.put(("error", "network", str(exc)))
            except (UpdateError, OSError) as exc:
                self._queue.put(("error", "download", str(exc)))
            except Exception as exc:
                self._queue.put(("error", "unexpected", str(exc)))
            else:
                self._queue.put(("ready", manifest, check))
            finally:
                if downloaded is not None:
                    downloaded.cleanup()

        return self._start(work)

    # ---------- poll, on the UI thread ----------
    def poll(self) -> bool:
        changed = False
        while True:
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "check":
                check = event[1]
                write_cached_check(check, repo=self.repo, data_dir=self.data_dir)
                requested = self._download_requested
                self.state.check = check
                # A click may have asked for the download while the check
                # thread was still leaving; keep that request here instead of
                # painting "available" and forgetting it.
                self._download_requested = bool(
                    check.available and (requested or self.mode == "stage")
                )
                self.state.phase = (
                    "downloading"
                    if self._download_requested
                    else ("available" if check.available else "uptodate")
                )
                changed = True
            elif kind == "progress":
                done, total = int(event[1]), int(event[2])
                self.state.progress = (
                    (done / total) if total > 0 else min(0.95, self.state.progress + 0.01)
                )
                changed = True
            elif kind == "ready":
                manifest = event[1]
                self.state.phase = "ready"
                self.state.error = ""
                self.state.progress = 1.0
                self._remember_pending(manifest)
                changed = True
            elif kind == "quiet":
                # The automatic check failed. Keep any check already on the
                # page; otherwise go back to the honest resting state.
                self._download_requested = False
                self.state.error = ""
                if self.state.check is None:
                    self.state.phase = "idle"
                else:
                    self.state.phase = "available" if self.state.check.available else "uptodate"
                changed = True
            elif kind == "error":
                self._download_requested = False
                self.state.phase = "error"
                self.state.error = str(event[2])
                changed = True
        if (
            self._download_requested
            and not self.busy
            and self.state.phase in ("available", "downloading")
        ):
            self._download_requested = False
            if self.start_download():
                changed = True
        return changed

    # ---------- apply ----------
    def _failed(self, message: str):
        from .update_handoff import Handoff

        self.state.phase = "error"
        self.state.error = message
        return Handoff(False, error=message)

    def apply_staged(self, *, relaunch: bool = False, parent_pid: int | None = None):
        """Apply the staged files, with the app itself as the last resort.

        The helper is tried twice. If it cannot start, a frozen app replaces
        its own executable and asks the caller to relaunch; a source checkout
        has no exe to swap, so the helper's reason is the final answer. A
        failed swap never clears the pending folder, so the next start can
        try again.
        """
        from .update_handoff import Handoff, launch_helper_result
        from .updates import launched_by_launcher, mark_pending, pending_update

        if launched_by_launcher():
            # The stable launcher started this window and waits for it. It
            # will apply the files once this process is gone, so there is no
            # reason to try the helper or rename a running exe in place.
            if pending_update(self.data_dir) is None:
                return self._failed("there is no staged update")
            if not mark_pending(approved=True, relaunch=relaunch, data_dir=self.data_dir):
                return self._failed("could not mark the update for the launcher")
            return Handoff(True, helper="launcher", deferred=True)
        helper_error = "the helper did not start"
        for _attempt in range(2):
            result = launch_helper_result(
                parent_pid=parent_pid, relaunch=relaunch, data_dir=self.data_dir
            )
            if result.ok:
                return result
            helper_error = result.error or helper_error
        if not getattr(sys, "frozen", False):
            return self._failed(helper_error)
        payload = pending_update(self.data_dir)
        if payload is None:
            return self._failed(helper_error + "; there is no staged update")
        from .updates import install_root, swap_in_place

        swap = swap_in_place(
            os.path.join(payload["folder"], "payload"),
            payload.get("target") or install_root(),
            data_dir=self.data_dir,
            expected_sha256=str(payload.get("exe_sha256") or ""),
            version=str(payload.get("version") or ""),
        )
        if not swap.ok:
            return self._failed("helper: %s; in-place: %s" % (helper_error, swap.error))
        return Handoff(True, helper="in-place", error=helper_error, in_place=True)
