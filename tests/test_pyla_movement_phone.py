"""The movement bars fit 360 px: they use shares, not fixed pixels."""

import unittest

from vanta.harness import movement_chart  # noqa: E402


class MovementPhoneTest(unittest.TestCase):
    rows = [("walk", 10, 2, 1)]

    def test_the_segments_are_percentages(self):
        html = movement_chart.render(self.rows)
        self.assertIn('class="seg moved" style="width:80%"', html)
        self.assertIn('class="seg allowed" style="width:10%"', html)
        self.assertIn('class="seg refused" style="width:10%"', html)
        self.assertNotIn('style="width:480px"', html)

    def test_the_phone_layout_stacks_the_count(self):
        html = movement_chart.render(self.rows)
        self.assertIn(".row { grid-template-columns: 1fr; }", html)
        self.assertIn("white-space: normal;", html)

    def test_the_geometry_still_sums_to_the_track(self):
        bar = movement_chart.geometry(10, 2, 1)
        self.assertEqual(bar["moved"] + bar["allowed"] + bar["refused"],
                         movement_chart.TRACK_PX)

if __name__ == "__main__":
    unittest.main()
