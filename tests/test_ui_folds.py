"""The fold rule with recorded Segoe UI heights, not a live Tk window.

The four pixel tests in test_ui_app only run on the Windows machine that
recorded them. The rule they guarded is a height comparison, so it lives in
vanta/ui/folds.py and this file drives it with the same numbers below.
"""

import unittest

from vanta.ui import folds

# Heights measured on the reference Windows machine at 100, 125 and 150%.
SEGOE = {
    "100": {"form": 214, "best": 236, "full": 268, "copy": 55,
            "left_all": 528, "shortcuts": 96},
    "125": {"form": 232, "best": 258, "full": 296, "copy": 60,
            "left_all": 610, "shortcuts": 104},
    "150": {"form": 251, "best": 279, "full": 322, "copy": 65,
            "left_all": 674, "shortcuts": 112},
}


def edge(metric, height):
    fixed = metric["form"] + 8 + metric["best"] + 8
    return folds.edge_state(height, fixed, metric["full"], metric["copy"])


class FoldRuleTest(unittest.TestCase):
    def test_the_edge_hides_at_150_percent_before_it_is_cut(self):
        self.assertEqual(edge(SEGOE["150"], 700), "hidden")

    def test_the_edge_keeps_its_numbers_in_a_short_column(self):
        self.assertEqual(edge(SEGOE["100"], 700), "light")

    def test_a_tall_column_shows_the_whole_edge(self):
        self.assertEqual(edge(SEGOE["125"], 860), "full")

    def test_shortcuts_drop_before_their_panel_is_cut(self):
        metric = SEGOE["150"]
        self.assertFalse(folds.shortcuts_fit(
            700, metric["left_all"], metric["shortcuts"]))
        self.assertTrue(folds.shortcuts_fit(
            860, metric["left_all"], metric["shortcuts"]))

    def test_the_shortcut_check_uses_the_full_column(self):
        # A folded column frees room; the shortcuts must not take it.
        self.assertFalse(folds.shortcuts_fit(600, 640, 90))

    def test_a_column_need_counts_one_gap_between_cards(self):
        self.assertEqual(folds.column_need([100, 120, 140], 8), 376)
        self.assertEqual(folds.column_need([100], 8), 100)
        self.assertEqual(folds.column_need([], 8), 0)

    def test_the_column_folds_all_then_compact_then_tight(self):
        needs = {"all": 800, "compact": 620}
        self.assertEqual(folds.left_state(900, needs, False), "all")
        self.assertEqual(folds.left_state(700, needs, False), "compact")
        self.assertEqual(folds.left_state(600, needs, False), "tight")

    def test_a_scaled_window_below_660_is_tight(self):
        needs = {"all": 500, "compact": 420}
        self.assertEqual(folds.left_state(640, needs, True), "tight")
        self.assertEqual(folds.left_state(700, needs, True), "all")

    def test_a_window_with_no_height_is_tight(self):
        self.assertEqual(folds.left_state(1, {"all": 0, "compact": 0}, False),
                         "tight")


if __name__ == "__main__":
    unittest.main()
