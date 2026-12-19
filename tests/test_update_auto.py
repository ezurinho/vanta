"""Automatic update checks: ten-minute timer, focus return, launch dedupe.

The check used to happen only at launch (six-hour cache) or on a click, so a
release published while the window stayed open was never announced. These
tests pin the timer rules without touching the network or a real window.
"""
from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from vanta.core.update_worker import (
    AUTO_CHECK_INTERVAL,
    AUTO_FOCUS_GAP,
    UpdateController,
)
from vanta.ui.ui_app_updates import UpdateFlowMixin


class AutoCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _controller(self):
        controller = UpdateController(
            current="0.5.83",
            repo="ezurinho/vanta",
            mode="notify",
            data_dir=self.tmp.name,
        )
        self.calls = []

        def fake_start_check(*, force=False, background=False):
            self.calls.append((force, background))
            return True

        controller.start_check = fake_start_check
        return controller

    def test_first_auto_check_asks_without_the_cache(self):
        controller = self._controller()
        self.assertTrue(controller.auto_check(now=1000.0))
        self.assertEqual(self.calls, [(True, True)])

    def test_interval_is_ten_minutes(self):
        controller = self._controller()
        self.assertEqual(AUTO_CHECK_INTERVAL, 600.0)
        self.assertTrue(controller.auto_check(now=1000.0))
        self.assertFalse(controller.auto_check(now=1000.0 + 599.0))
        self.assertFalse(controller.auto_check(now=1000.0 + 599.9))
        self.assertTrue(controller.auto_check(now=1000.0 + 600.0))
        self.assertEqual(len(self.calls), 2)

    def test_focus_asks_again_after_one_minute(self):
        controller = self._controller()
        self.assertEqual(AUTO_FOCUS_GAP, 60.0)
        self.assertTrue(controller.auto_check(now=1000.0))
        self.assertFalse(controller.auto_check(now=1030.0, focus=True))
        self.assertTrue(controller.auto_check(now=1060.0, focus=True))
        self.assertEqual(len(self.calls), 2)

    def test_focus_does_not_shorten_the_next_regular_ask(self):
        controller = self._controller()
        self.assertTrue(controller.auto_check(now=1000.0))
        self.assertTrue(controller.auto_check(now=1100.0, focus=True))
        self.assertFalse(controller.auto_check(now=1600.0))
        self.assertTrue(controller.auto_check(now=1700.0))

    def test_busy_staged_and_disabled_skip_without_marking_the_clock(self):
        controller = self._controller()
        controller.state.phase = "ready"
        self.assertFalse(controller.auto_check(now=1000.0))
        controller.state.phase = "downloading"
        self.assertFalse(controller.auto_check(now=1000.0))
        controller.state.phase = "idle"
        self.assertFalse(controller.auto_check(now=1000.0, enabled=False))
        self.assertEqual(self.calls, [])
        self.assertIsNone(controller._last_auto)
        self.assertTrue(controller.auto_check(now=1000.0))

    def test_busy_worker_is_not_interrupted(self):
        controller = self._controller()

        class Alive:
            def is_alive(self):
                return True

        controller._thread = Alive()
        self.assertFalse(controller.auto_check(now=1000.0))
        self.assertEqual(self.calls, [])

    def test_failed_start_does_not_mark_the_clock(self):
        controller = self._controller()
        controller.start_check = lambda **_: False
        self.assertFalse(controller.auto_check(now=1000.0))
        self.assertIsNone(controller._last_auto)

    def test_background_launch_check_counts_as_auto(self):
        controller = UpdateController(
            current="0.5.83",
            repo="ezurinho/vanta",
            mode="notify",
            data_dir=self.tmp.name,
        )
        with mock.patch("vanta.core.update_worker.check_for_update") as fetch:
            self.assertTrue(controller.start_check(background=True))
            self.assertIsNotNone(controller._last_auto)
            if controller._thread is not None:
                controller._thread.join(timeout=5)
            self.assertTrue(fetch.called)


class FakeFlow(UpdateFlowMixin):
    def __init__(self, auto, started):
        self._auto_update = auto
        self.painted = 0

        class Updates:
            phase = "idle"

            def auto_check(self, *, focus=False, enabled=True):
                return started

        self.updates = Updates()

    def _paint_update_state(self):
        self.painted += 1


class FlowTest(unittest.TestCase):
    def test_tick_asks_and_repaints_when_a_check_starts(self):
        flow = FakeFlow(auto=True, started=True)
        self.assertTrue(flow.auto_update_tick())
        self.assertEqual(flow.painted, 1)

    def test_tick_stays_quiet_without_auto_update(self):
        flow = FakeFlow(auto=False, started=True)
        self.assertFalse(flow.auto_update_tick())
        self.assertEqual(flow.painted, 0)

    def test_focus_asks_and_repaints_when_a_check_starts(self):
        flow = FakeFlow(auto=True, started=True)
        flow._on_update_focus(None)
        self.assertEqual(flow.painted, 1)
        flow = FakeFlow(auto=True, started=False)
        flow._on_update_focus(None)
        self.assertEqual(flow.painted, 0)


if __name__ == "__main__":
    unittest.main()
