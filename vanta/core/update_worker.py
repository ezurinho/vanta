"""The update state shared by the page and the header notice.

This module keeps the network and disk work off the Tk thread. It owns a
small state machine and a queue; the app polls it from its normal tick and
paints the result. Nothing here calls a widget, so a test can drive it with
fakes without creating a window.
"""
from __future__ import annotations

import os
import queue
import threading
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
    stage_update,
)

MODES = ("notify", "stage")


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

    def __init__(self, *, current: str, repo: str, mode: str = "notify",
                 data_dir: str | None = None, target: str | None = None,
                 opener=None):
        self.current = current
        try:
            from .updates import normalise_repo
            self.repo = normalise_repo(os.environ.get("VANTA_UPDATE_REPO")
                                       or repo or DEFAULT_REPO)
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
        self._thread = threading.Thread(target=work, daemon=True,
                                        name="vanta-updates")
        self._thread.start()
        return True

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            return
        self.mode = mode
        if mode == "stage" and self.state.phase == "available":
            self._download_requested = True
        if (mode == "stage" and self.state.phase == "available"
                and not self.busy):
            self.start_download()

    # ---------- check ----------
    def start_check(self) -> bool:
        if self.busy:
            return False
        self.state.phase = "checking"
        self.state.error = ""
        self.state.progress = 0.0
        self._download_requested = False

        def work():
            try:
                result = check_for_update(self.current, repo=self.repo,
                                          opener=self.opener)
            except UpdateNetworkError as exc:
                self._queue.put(("error", "network", str(exc)))
            except ReleaseError as exc:
                self._queue.put(("error", "release", str(exc)))
            except UpdateError as exc:
                self._queue.put(("error", "release", str(exc)))
            except Exception as exc:  # a worker must not kill the app
                self._queue.put(("error", "unexpected", str(exc)))
            else:
                self._queue.put(("check", result))

        return self._start(work)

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
                downloaded = download_update(
                    check, opener=self.opener, progress=progress)
                manifest = stage_update(downloaded, data_dir=self.data_dir,
                                        target=self.target)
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
                requested = self._download_requested
                self.state.check = check
                # A click may have asked for the download while the check
                # thread was still leaving; keep that request here instead of
                # painting "available" and forgetting it.
                self._download_requested = bool(
                    check.available and (requested or self.mode == "stage"))
                self.state.phase = ("downloading" if self._download_requested
                                    else ("available" if check.available
                                          else "uptodate"))
                changed = True
            elif kind == "progress":
                done, total = int(event[1]), int(event[2])
                self.state.progress = ((done / total) if total > 0
                                       else min(0.95, self.state.progress + 0.01))
                changed = True
            elif kind == "ready":
                manifest = event[1]
                self.state.phase = "ready"
                self.state.error = ""
                self.state.progress = 1.0
                self._remember_pending(manifest)
                changed = True
            elif kind == "error":
                self._download_requested = False
                self.state.phase = "error"
                self.state.error = str(event[2])
                changed = True
        if (self._download_requested and not self.busy
                and self.state.phase in ("available", "downloading")):
            self._download_requested = False
            if self.start_download():
                changed = True
        return changed

    # ---------- apply ----------
    def apply_staged(self, *, relaunch: bool = False,
                     parent_pid: int | None = None):
        """Ask the helper to apply the staged files; the caller then closes.

        Returns the handoff result. A failure is also kept in `state.error`
        so the page can show the reason instead of a button that does nothing.
        """
        from .update_handoff import launch_helper_result
        result = launch_helper_result(parent_pid=parent_pid, relaunch=relaunch,
                                      data_dir=self.data_dir)
        if not result.ok:
            self.state.phase = "error"
            self.state.error = result.error
        return result
