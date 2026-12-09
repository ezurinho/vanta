"""A pay frame cancels every touch before the device sees it."""
import unittest

import numpy as np

from vanta.core.purchaseguard import PurchaseGuard, TapGuard


def safe_frame():
    return np.full((360, 640, 3), 40, dtype=np.uint8)


def pay_frame():
    frame = np.full((360, 640, 3), 40, dtype=np.uint8)
    frame[0:50, 520:640] = (255, 255, 255)
    frame[270:320, 40:280] = (40, 210, 70)
    return frame


class PurchaseGuardTest(unittest.TestCase):
    def test_a_plain_frame_is_not_sent_to_ocr(self):
        def reader(_frame):
            raise AssertionError("safe frames must not pay for OCR")
        guard = PurchaseGuard(reader=reader)
        blocked, reason = guard.inspect(safe_frame())
        self.assertFalse(blocked, reason)

    def test_a_price_on_a_pass_sheet_blocks(self):
        guard = PurchaseGuard(reader=lambda _frame: "BRAWL PASS PLUS  $8.99")
        blocked, reason = guard.inspect(pay_frame())
        self.assertTrue(blocked)
        self.assertIn("price", reason)

    def test_a_green_pay_control_under_a_dark_modal_blocks(self):
        frame = np.full((360, 640, 3), 40, dtype=np.uint8)
        frame[60:300, 40:600] = 10
        frame[300:345, 40:280] = (40, 210, 70)
        guard = PurchaseGuard(reader=lambda _frame: "")
        blocked, reason = guard.inspect(frame)
        self.assertTrue(blocked)
        self.assertIn("green", reason)


class TapGuardTest(unittest.TestCase):
    def test_blocked_frame_calls_the_kill_once_and_logs_each_cancel(self):
        events = []
        kills = []
        guard = TapGuard(detector=PurchaseGuard(
            reader=lambda _frame: "US$ 4.99"),
            on_block=kills.append, emit=lambda name, **fields:
            events.append((name, fields)))
        guard.see(pay_frame())
        self.assertFalse(guard.allow("menu"))
        self.assertFalse(guard.allow("combat"))
        self.assertEqual(len(kills), 1)
        self.assertEqual(guard.cancelled, 2)
        self.assertEqual([name for name, _ in events], ["tap_guard", "tap_guard"])
        self.assertTrue(events[0][1]["reason"])

    def test_a_result_panel_allows_proceed_even_with_a_price_behind_it(self):
        guard = TapGuard(detector=PurchaseGuard(
            reader=lambda _frame: "US$ 4.99"),
            on_block=lambda _reason: self.fail("killed"))
        guard.see(pay_frame(), screen="result")
        self.assertTrue(guard.allow("menu"))

    def test_a_safe_frame_allows_the_touch(self):
        guard = TapGuard(detector=PurchaseGuard(reader=lambda _frame: ""),
                         on_block=lambda _reason: self.fail("killed"))
        guard.see(safe_frame())
        self.assertTrue(guard.allow("menu"))

    def test_a_stale_source_frame_never_authorizes_a_pay_screen(self):
        kills = []
        guard = TapGuard(
            detector=PurchaseGuard(reader=lambda _frame: "$8.99"),
            on_block=kills.append, fresh_frame=lambda: pay_frame())
        guard.see(safe_frame())
        self.assertFalse(guard.allow("menu"))
        self.assertEqual(kills, [guard._reason])
        self.assertIn("price", guard._reason)


if __name__ == "__main__":
    unittest.main()
