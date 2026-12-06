"""One background lane for the slow reads a page does when it opens.

A page used to scan its folder or ask the engine on the Tk thread, and the
click waited for the disk. Its own workers each repeated the same poll,
cancel and destroy rules, which is where a stale answer could land on a page
that had already gone. This lane is the one owner of that pattern: one
result at a time, applied on Tk's thread, cancelled when the page hides or
dies, and a newer request invalidates an older answer.
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk


class PageJobs:
    """Run one slow read at a time for a page, off its paint path."""

    def __init__(self, page, *, every: int = 40):
        self.page = page
        self.every = every
        self._results = queue.Queue()
        self._poll_job = None
        self._apply = None
        self._want = 0
        self._thread = None
        # The work itself can watch this: a scan that would outlive the
        # page stops at its next file instead of burning CPU in every
        # other section of the app.
        self.cancelled = threading.Event()
        page.bind("<Destroy>", self._destroyed, add="+")

    @property
    def busy(self) -> bool:
        """There is a request whose answer has not landed yet."""
        return self._apply is not None

    def submit(self, work, *, apply):
        """Run `work` off the paint path and hand its answer to `apply`.

        A newer submit cancels the older one: leaving History while it
        scans cannot apply the old scan over the page's new state.
        """
        if not self._alive():
            return False
        self.stop()
        self.cancelled = threading.Event()
        self._want += 1
        want = self._want
        self._apply = apply

        def target():
            try:
                outcome = (work(), None)
            except Exception as exc:          # a page read must never raise
                outcome = (None, exc)
            self._results.put((want, outcome))

        self._thread = threading.Thread(target=target, name="vanta-page",
                                        daemon=True)
        self._thread.start()
        self._schedule()
        return True

    def stop(self):
        """Drop the pending answer and cancel the Tk poll."""
        self.cancelled.set()
        self._want += 1
        self._apply = None
        job, self._poll_job = self._poll_job, None
        if job is not None:
            try:
                self.page.after_cancel(job)
            except tk.TclError:
                pass

    def _alive(self) -> bool:
        try:
            return bool(self.page.winfo_exists())
        except tk.TclError:
            return False

    def _schedule(self):
        if self._poll_job is None and self._apply is not None:
            try:
                self._poll_job = self.page.after(self.every, self._poll)
            except tk.TclError:
                self._poll_job = None

    def _poll(self):
        self._poll_job = None
        if not self._alive():
            return
        # Drain every answer queued since the last poll. Two rapid submits
        # leave two stale answers in front of the current one, and scheduling
        # again per stale answer would add their 40 ms waits to the current
        # read.
        while True:
            try:
                want, (value, error) = self._results.get_nowait()
            except queue.Empty:
                self._schedule()
                return
            if want == self._want:
                break
        apply, self._apply = self._apply, None
        if apply is not None:
            apply(value, error)

    def _destroyed(self, event=None):
        if event is not None and event.widget is not self.page:
            return
        self.stop()
