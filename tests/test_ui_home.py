"""The Home hero's words: the part of the day and a neutral greeting.

These tests are headless: they call the pure helpers with a stand-in for the
app, so the greeting can fail without a display and without a saved profile.
"""
from __future__ import annotations

import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui.i18n import STRINGS
from vanta.ui.ui_tokens import greet, greeting_key

OWNER_NAMES = ("ezur", "ezur746", "ezurinho")


class GreetingKeyTest(unittest.TestCase):
    def test_the_day_has_four_named_parts(self):
        self.assertEqual(greeting_key(0), "night")
        self.assertEqual(greeting_key(4), "night")
        self.assertEqual(greeting_key(5), "morning")
        self.assertEqual(greeting_key(11), "morning")
        self.assertEqual(greeting_key(12), "afternoon")
        self.assertEqual(greeting_key(17), "afternoon")
        self.assertEqual(greeting_key(18), "evening")
        self.assertEqual(greeting_key(21), "evening")
        self.assertEqual(greeting_key(22), "night")
        self.assertEqual(greeting_key(23), "night")

    def test_an_hour_wraps_and_a_bad_one_is_evening(self):
        self.assertEqual(greeting_key(25), "night")
        self.assertEqual(greeting_key(-1), "night")
        self.assertEqual(greeting_key("9"), "morning")
        self.assertEqual(greeting_key(None), "evening")
        self.assertEqual(greeting_key("nine"), "evening")


class _App:
    """The two words of the shell the greeting needs, and nothing else."""

    WORDS = {
        "home.greeting.morning": "Buenos días",
        "home.greeting.afternoon": "Buenas tardes",
        "home.greeting.evening": "Buenas noches",
        "home.greeting.night": "Buenas noches",
    }

    def t(self, key, **fmt):
        return self.WORDS.get(key, key).format(**fmt) if fmt else self.WORDS.get(key, key)


class GreetTest(unittest.TestCase):
    def test_the_greeting_names_the_part_of_the_day(self):
        app = _App()
        self.assertEqual(greet(app, 9), "Buenos días")
        self.assertEqual(greet(app, 14), "Buenas tardes")
        self.assertEqual(greet(app, 21), "Buenas noches")

    def test_every_hour_greets_without_a_person_name(self):
        app = _App()
        for hour in range(24):
            text = greet(app, hour)
            for name in OWNER_NAMES:
                self.assertNotIn(name, text.casefold(), "hour %d" % hour)


class NoOwnerNameTest(unittest.TestCase):
    def test_no_visible_word_carries_the_owner_name(self):
        # The scan walks the words the UI can show, not the source file: a
        # repository URL in a constant is a link, not a label.
        for key, langs in STRINGS.items():
            for lang, text in langs.items():
                folded = str(text).casefold()
                for name in OWNER_NAMES:
                    self.assertNotIn(name, folded, "%s/%s" % (key, lang))


if __name__ == "__main__":
    unittest.main()
