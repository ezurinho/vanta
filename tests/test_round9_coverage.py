"""Cover the error and edge paths the Windows gate must count."""

import json
import os
import tempfile
import unittest
from unittest import mock

import numpy as np

from vanta.core import purchaseguard, recorder, updates
from vanta.core import pyla as playstyle


def frame(bgr):
    return np.full((40, 60, 3), bgr, dtype=np.uint8)


class PurchaseGuardTest(unittest.TestCase):
    def test_small_and_flat_digests(self):
        self.assertEqual(purchaseguard._digest(None), "small")
        self.assertEqual(purchaseguard._digest(np.zeros((4, 4, 3), np.uint8)), "small")
        first = purchaseguard._digest(frame((10, 20, 30)))
        second = purchaseguard._digest(frame((10, 20, 30)))
        self.assertEqual(first, second)

    def test_shares_keep_a_green_control(self):
        normal = purchaseguard._shares(frame((40, 40, 40)))
        self.assertFalse(normal["green"])
        green = np.zeros((200, 320, 3), dtype=np.uint8)
        green[150:190, 100:220] = (40, 200, 60)
        shares = purchaseguard._shares(green)
        self.assertTrue(shares["green"])

    def test_a_price_blocks_and_is_cached(self):
        guard = purchaseguard.PurchaseGuard(reader=lambda _frame: "US $ 4.99")
        blocked, reason = guard.inspect(frame((0, 0, 0)))
        self.assertTrue(blocked)
        self.assertIn("price", reason)
        self.assertTrue(guard.blocked)
        self.assertEqual(guard.reason, reason)
        self.assertEqual(guard.inspect(frame((0, 0, 0))), (True, reason))
        self.assertFalse(guard.inspect(None)[0])

    def test_a_brawl_pass_without_text_blocks(self):
        guard = purchaseguard.PurchaseGuard(reader=lambda _frame: "")
        bright = np.full((200, 320, 3), 80, dtype=np.uint8)
        bright[:30, 260:] = 255
        blocked, reason = guard.inspect(bright)
        self.assertTrue(blocked)
        self.assertIn("unreadable", reason)

    def test_a_reader_error_still_blocks_a_dark_sheet(self):
        def broken(_frame):
            raise RuntimeError("no ocr")
        guard = purchaseguard.PurchaseGuard(reader=broken)
        blocked, reason = guard.inspect(frame((0, 0, 0)))
        self.assertTrue(blocked)
        self.assertIn("dark", reason)

    def test_a_dark_sheet_blocks(self):
        guard = purchaseguard.PurchaseGuard(reader=lambda _frame: "")
        blocked, reason = guard.inspect(frame((0, 0, 0)))
        self.assertTrue(blocked)
        self.assertIn("dark", reason)

    def test_the_tap_guard_fresh_frame_paths(self):
        class Clean:
            def inspect(self, _frame, screen=None):
                return False, ""

        guard = purchaseguard.TapGuard(detector=Clean(),
            fresh_frame=lambda: frame((10, 10, 10)))
        guard.see(frame((10, 10, 10)))
        self.assertTrue(guard.allow("tap"))

    def test_the_tap_guard_stale_and_failed_captures(self):
        class Clean:
            def inspect(self, _frame, screen=None):
                return False, ""

        stale = purchaseguard.TapGuard(detector=Clean(),
            fresh_frame=lambda: frame((200, 200, 200)))
        stale.see(frame((10, 10, 10)))
        self.assertFalse(stale.allow("menu"))
        failed = purchaseguard.TapGuard(detector=Clean(),
            fresh_frame=lambda: (_ for _ in ()).throw(OSError("gone")))
        failed.see(frame((10, 10, 10)))
        self.assertFalse(failed.allow("menu"))

    def test_a_blocked_reason_calls_the_stop_hook_once(self):
        calls = []
        guard = purchaseguard.TapGuard(on_block=calls.append, emit=lambda *a, **k: None)
        guard._blocked = True
        guard._reason = "price symbol on a pay-like frame"
        self.assertFalse(guard.allow("tap"))
        self.assertFalse(guard.allow("tap"))
        self.assertEqual(calls, ["price symbol on a pay-like frame"])
        self.assertEqual(guard.cancelled, 2)


class RecorderTest(unittest.TestCase):
    def test_parse_region_accepts_four_ints(self):
        self.assertEqual(recorder.parse_region("1,2,3,4"),
                         {"left": 1, "top": 2, "width": 3, "height": 4})
        with self.assertRaises(SystemExit):
            recorder.parse_region("1,2,3")

    def test_rows_accept_arrays_buffers_and_lists(self):
        rows, width, height = recorder._rows(frame((1, 2, 3)))
        self.assertEqual((width, height), (60, 40))
        self.assertEqual(rows[0][:3], bytes((3, 2, 1)))
        flat, width, height = recorder._rows(b"\x01\x02\x03" * 8, width=4, height=2)
        self.assertEqual((width, height), (4, 2))
        with self.assertRaises(ValueError):
            recorder._rows(b"\x00", width=None, height=None)
        listed = [[(1, 2, 3), (4, 5, 6)]]
        rows, width, height = recorder._rows(listed)
        self.assertEqual((width, height), (2, 1))
        self.assertEqual(rows[0], bytes((3, 2, 1, 6, 5, 4)))
        with self.assertRaises(ValueError):
            recorder._rows(np.zeros((3, 3), np.uint8))

    def test_thumbnail_and_difference(self):
        rows = [bytes([i] * 6) for i in range(4)]
        thumb = recorder._thumbnail(rows, 2, 4, cols=2, lines=2)
        self.assertEqual(len(thumb), 4)
        self.assertEqual(recorder._difference(bytes([1, 2]), bytes([1, 2])), 0.0)
        self.assertEqual(recorder._difference(bytes([1, 2]), bytes([20, 2])), 0.5)

    def test_capture_writes_frames_and_skips_a_duplicate(self):
        class Source:
            def __init__(self):
                self.frames = iter([frame((1, 2, 3)), frame((1, 2, 3)), None])

            def grab(self):
                return next(self.frames, None)

        with tempfile.TemporaryDirectory() as folder:
            with recorder.Recorder(folder, fps=60) as rec:
                first = rec.capture(frame((1, 2, 3)), t=1.0)
                self.assertTrue(first.endswith(".png"))
                self.assertIsNone(rec.capture(frame((1, 2, 3)), t=1.1))
                self.assertEqual(rec.run(Source(), max_frames=2), 1)
            manifest = open(os.path.join(folder, "manifest.jsonl"), encoding="utf-8").read()
            self.assertIn("frames/000001.png", manifest)
            self.assertTrue(os.path.exists(os.path.join(folder, "session.json")))

    def test_the_second_recorder_refuses_the_same_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            first = recorder.Recorder(folder)
            first.capture(frame((1, 2, 3)))
            first.close()
            with self.assertRaises(SystemExit):
                recorder.Recorder(folder)


class UpdatesEdgeTest(unittest.TestCase):
    def test_prerelease_orders_and_bad_values(self):
        self.assertEqual(updates._compare_prerelease(("rc", "1"), ("rc", "1")), 0)
        self.assertEqual(updates._compare_prerelease(("alpha",), ("beta",)), -1)
        self.assertEqual(updates._compare_prerelease(("beta", "2"), ("beta", "1")), 1)
        self.assertEqual(updates._compare_prerelease(("beta",), ("beta", "1")), -1)
        self.assertEqual(updates._compare_prerelease(("2",), ("10",)), -1)

    def test_repository_normalisation(self):
        self.assertEqual(updates.normalise_repo(" owner/repo "), "owner/repo")
        self.assertEqual(updates.normalise_repo("https://github.com/owner/repo/"),
                         "owner/repo")
        with self.assertRaises(updates.UpdateError):
            updates.normalise_repo("only-one")
        with self.assertRaises(updates.UpdateError):
            updates.normalise_repo(None)

    def test_checksums_and_assets(self):
        digest = "a" * 64
        text = digest + "  VANTA.zip\n"
        self.assertEqual(updates._checksum_from_text(text, "VANTA.zip"), digest)
        self.assertEqual(updates._checksum_from_text("nothing", "VANTA.zip"), "")
        self.assertIsNone(updates._asset({"name": "VANTA.zip"}))
        self.assertIsNone(updates._asset({"name": "notes.txt", "browser_download_url": "x"}))
        self.assertEqual(updates._sha("A" * 64), "a" * 64)
        self.assertEqual(updates._sha("short"), "")

    def test_release_errors_are_clean(self):
        with self.assertRaises(updates.ReleaseError):
            updates.parse_release({}, "1.0.0")
        with self.assertRaises(updates.ReleaseError):
            updates.parse_release({"tag_name": "bad", "assets": []}, "1.0.0")


class PlaystyleValidationTest(unittest.TestCase):
    def test_number_and_string_edges(self):
        with self.assertRaises(playstyle.PylaError):
            playstyle._number(True, "file.pyla", "level")
        with self.assertRaises(playstyle.PylaError):
            playstyle._number("3", "file.pyla", "level")
        with self.assertRaises(playstyle.PylaError):
            playstyle._number(2, "file.pyla", "level", low=3)
        with self.assertRaises(playstyle.PylaError):
            playstyle._string(3, "file.pyla", "name")
        with self.assertRaises(playstyle.PylaError):
            playstyle._string(" ", "file.pyla", "name", nonempty=True)
        with self.assertRaises(playstyle.PylaError):
            playstyle._string_list("x", "file.pyla", "brawlers")
        with self.assertRaises(playstyle.PylaError):
            playstyle._slug("Not A Slug!", "file.pyla", "id")

    def test_missing_and_invalid_files_are_pyla_errors(self):
        with self.assertRaises(playstyle.PylaError):
            playstyle.parse_file("/tmp/absent-vanta-playstyle.pyla")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "one.pyla")
            open(path, "w", encoding="utf-8").write("not a playstyle")
            with self.assertRaises(playstyle.PylaError):
                playstyle.parse_file(path)


class MainCoverageTest(unittest.TestCase):
    def test_selftest_runs_the_bundled_engine(self):
        from vanta import __main__ as cli
        self.assertEqual(cli.selftest(cli.DEFAULT_PLAYSTYLE, 3), 0)
        self.assertEqual(cli.main(["--selftest", "--frames", "2"]), 0)

    def test_input_bench_measures_the_stand_in(self):
        from vanta import __main__ as cli
        self.assertEqual(cli.input_bench(2, 1), 0)

    def test_update_check_maps_errors_and_results(self):
        from vanta import __main__ as cli
        with mock.patch("vanta.core.updates.check_for_update",
                        side_effect=updates.UpdateNetworkError("offline")):
            self.assertEqual(cli.update_check("o/r"), updates.EXIT_NETWORK)
        with mock.patch("vanta.core.updates.check_for_update",
                        side_effect=updates.ReleaseError("bad release")):
            self.assertEqual(cli.update_check("o/r"), updates.EXIT_RELEASE)
        result = updates.UpdateCheck(current="1.0.0", version="1.1.0", available=True,
                                     published="", changelog="", release_url="")
        with mock.patch("vanta.core.updates.check_for_update", return_value=result), \
                mock.patch("vanta.core.updates.format_check", return_value="new"):
            self.assertEqual(cli.update_check("o/r"), updates.EXIT_UPDATE)

    def test_playstyle_path_resolution_and_usage(self):
        from vanta import __main__ as cli
        self.assertTrue(os.path.isfile(cli._playstyle_path(None, cli.DEFAULT_PLAYSTYLE)))
        self.assertEqual(cli.main(["--update"]), 2)
        self.assertEqual(cli.main([]), 0)


if __name__ == "__main__":
    unittest.main()
