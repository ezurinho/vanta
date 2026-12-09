"""The recorded Segoe UI widths, not the Linux fallback, decide fit."""

import unittest

from vanta.ui import font_metrics, theme


class RecordedWidthTest(unittest.TestCase):
    def setUp(self):
        if not font_metrics.TABLE.exists():
            self.fail("metrics_windows.json is missing; run the Windows measurement job")
        self.metrics = font_metrics.load()
        font_metrics.install(self.metrics)

    def tearDown(self):
        font_metrics.clear()

    def test_the_table_holds_real_segoe_widths(self):
        self.assertFalse(self.metrics.needs_windows)
        self.assertIn("Segoe UI on Windows", self.metrics.data["measured_with"])

    def test_the_four_shortcut_rows_fit_at_1440_and_1280(self):
        self.assertEqual(len(self.metrics.shortcut_rows()), 4)
        for window in (1440, 1280):
            for action, used, column in self.metrics.row_fits(window):
                self.assertLessEqual(
                    used, column,
                    "%s needs %d px of %d at %d" % (action, used, column, window))

    def test_the_fold_rows_fit_at_1440_and_1280(self):
        self.assertEqual(len(self.metrics.fold_rows()), 5)
        for window in (1440, 1280):
            column = self.metrics.column(window)
            for row in self.metrics.fold_rows():
                self.assertLessEqual(row["px"], column, row["label"])

    def test_injection_feeds_theme_measure(self):
        ctrl = self.metrics.width("Ctrl K", 8)
        esc = self.metrics.width("Esc", 8)
        self.assertIsNotNone(ctrl)
        self.assertIsNotNone(esc)
        self.assertEqual(theme.measure("Ctrl K", 8), ctrl)
        self.assertEqual(theme.measure("Esc", 8), esc)
        self.assertIsNone(self.metrics.width("not in the table", 8))


if __name__ == "__main__":
    unittest.main()
