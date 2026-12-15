"""The movement chart starts dark and has one persisted theme toggle."""

import unittest

from vanta.harness import movement_chart  # noqa: E402


class MovementThemeTest(unittest.TestCase):
    rows = [("walk", 10, 2, 1)]

    def setUp(self):
        self.html = movement_chart.render(self.rows)

    def test_the_page_starts_dark(self):
        # No data-theme attribute on the root element: dark is the base palette.
        self.assertNotIn('<html lang="en" data-theme', self.html)
        self.assertIn('content="dark light"', self.html)
        self.assertIn("color-scheme: dark", self.html)
        self.assertIn("--paper: #0c0e11", self.html)

    def test_the_light_palette_only_applies_when_chosen(self):
        self.assertIn(':root[data-theme="light"]', self.html)
        light = self.html.split(':root[data-theme="light"]', 1)[1]
        self.assertIn("--paper: #f2eee4", light[:400])

    def test_the_stored_choice_paints_before_the_stylesheet(self):
        script = self.html.index('localStorage.getItem("pyla-theme")')
        style = self.html.index("<style>")
        self.assertLess(script, style)
        self.assertIn('localStorage.setItem("pyla-theme"', self.html)

    def test_one_toggle_switches_and_reports_its_state(self):
        self.assertEqual(self.html.count('id="theme"'), 1)
        self.assertIn('class="theme-toggle"', self.html)
        self.assertIn('aria-pressed="true"', self.html)
        self.assertIn('button.textContent = light ? "dark theme" : "light theme";',
                      self.html)

    def test_the_labels_are_lowercase(self):
        self.assertNotIn("text-transform: uppercase", self.html)
        self.assertIn("text-transform: lowercase", self.html)
        self.assertIn("pyla / movement report", self.html)

    def test_the_motion_is_cheap_and_respects_reduce_motion(self):
        self.assertIn("transition: opacity 160ms ease, transform 160ms ease;",
                      self.html)
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.html)
        for guard in ("transition: none !important", "animation: none !important"):
            self.assertIn(guard, self.html)

    def test_the_page_stays_flat(self):
        for style in ("linear-gradient", "box-shadow", "border-radius"):
            self.assertNotIn(style, self.html)

if __name__ == "__main__":
    unittest.main(verbosity=2)
