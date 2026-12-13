"""A resize burst redraws a chart once, not once per event.

The queue is the only code that decides this. It is loaded from its file so
this test runs on the headless host, which has no tkinter: the real package
initializer would import the window.
"""
from __future__ import annotations

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "vanta", "ui", "ui_redraw.py")
SPEC = importlib.util.spec_from_file_location("vanta_ui_redraw", PATH)
redraw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(redraw)


class FakeWidget:
    def __init__(self):
        self.jobs = {}
        self.next_id = 0

    def after_idle(self, callback):
        self.next_id += 1
        self.jobs[self.next_id] = callback
        return self.next_id

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def run(self):
        jobs = list(self.jobs.values())
        self.jobs.clear()
        for callback in jobs:
            callback()


class RedrawQueueTest(unittest.TestCase):
    def test_a_burst_of_twenty_events_draws_once(self):
        widget = FakeWidget()
        calls = []
        queue = redraw.RedrawQueue(widget, lambda: calls.append(1))
        for _ in range(20):
            queue.request()
        self.assertEqual(len(widget.jobs), 1, "a burst queued more than one draw")
        self.assertEqual(calls, [], "a chart drew before the window settled")
        widget.run()
        self.assertEqual(calls, [1])
        self.assertEqual(queue.requests, 20)
        self.assertEqual(queue.draws, 1)

    def test_a_new_burst_after_the_draw_schedules_again(self):
        widget = FakeWidget()
        calls = []
        queue = redraw.RedrawQueue(widget, lambda: calls.append(1))
        queue.request()
        widget.run()
        queue.request()
        widget.run()
        self.assertEqual(calls, [1, 1])

    def test_cancel_drops_the_queued_draw(self):
        widget = FakeWidget()
        calls = []
        queue = redraw.RedrawQueue(widget, lambda: calls.append(1))
        queue.request()
        queue.cancel()
        widget.run()
        self.assertEqual(calls, [])
        self.assertEqual(queue.draws, 0)


if __name__ == "__main__":
    unittest.main()
