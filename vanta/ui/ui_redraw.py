"""One chart redraw per idle burst, not one per resize event.

Tk sends a ``<Configure>`` for every step of a window resize and for each
pack pass while a page is built. A chart that draws from that event redraws
its whole canvas each time, and the user pays for work that the next event
makes stale. This queue keeps only the last request: the canvas is redrawn
once, when Tk is idle and the size has settled.

The queue owns no colours and no data. The chart passes its own draw method,
so a test can drive the queue with a fake widget and count the draws.
"""
from __future__ import annotations


class RedrawQueue:
    """Coalesce redraw requests into one idle callback.

    ``widget`` needs ``after_idle`` and ``after_cancel``. Those are the two
    Tk calls the queue makes; a fake widget exposes the same pair.
    """

    def __init__(self, widget, draw):
        self.widget = widget
        self.draw = draw
        self._job = None
        self.requests = 0
        self.draws = 0

    def request(self):
        """Ask for a redraw; a burst of calls schedules one callback."""
        self.requests += 1
        if self._job is None:
            self._job = self.widget.after_idle(self._run)

    def cancel(self):
        """Drop a queued redraw, for a chart that is going away."""
        job, self._job = self._job, None
        if job is not None:
            try:
                self.widget.after_cancel(job)
            except Exception:  # noqa: BLE001 - a dead Tk has no job to cancel
                pass

    def _run(self):
        self._job = None
        self.draws += 1
        self.draw()
