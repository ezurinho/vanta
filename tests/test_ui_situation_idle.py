"""The situation card goes back to waiting when the session stops.

Its readings come from the last frame the child sent. Stop used to leave
that frame on screen: a health bar and a stage chip from a match that had
already ended, while the rest of the dashboard said idle.
"""
from __future__ import annotations

import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the card needs a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui.i18n import STRINGS
from vanta.ui.ui_live_cards import SituationCard


class _App:
    """The words the card asks the shell for while it is built."""

    def t(self, key, **fmt):
        text = STRINGS.get(key, {}).get("en", key)
        return text.format(**fmt) if fmt else text


class SituationIdleTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:  # no display: the suite runs headless
            raise unittest.SkipTest("Tk has no display") from exc
        self.root.withdraw()
        self.root.attributes("-alpha", 0.0)
        self.root.geometry("+-16000+-16000")

    def tearDown(self):
        self.root.destroy()

    def test_a_stopped_session_clears_the_last_readings(self):
        card = SituationCard(self.root, _App())
        card.update_from({"stage": "match", "urgency": 0.62, "hp": 0.71,
                          "ammo": 2, "threat": 0.3})
        self.assertEqual(card.big.cget("text"), "62%")
        self.assertEqual(card.meters["health"].val.cget("text"), "71%")
        self.assertEqual(card.badge.winfo_manager(), "pack")

        card.set_live(False)

        self.assertEqual(card.big.cget("text"), "\u2014",
                         "the last frame stayed as the current objective")
        self.assertEqual(card.meters["health"].val.cget("text"), "\u2014",
                         "the last frame stayed as the current health")
        self.assertEqual(card.badge.winfo_manager(), "",
                         "the stage chip stayed after the session ended")


if __name__ == "__main__":
    unittest.main()
