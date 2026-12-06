"""The Home hero's words: the part of the day, the account and the greeting.

These tests are headless: they call the pure helpers with a stand-in for the
app, so the greeting can fail without a display and without a saved profile.
"""
from __future__ import annotations

import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui.ui_tokens import display_name, greet, greeting_key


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


class DisplayNameTest(unittest.TestCase):
    def test_a_person_is_kept_as_written(self):
        self.assertEqual(display_name("ezur"), "ezur")
        self.assertEqual(display_name("  ezur  "), "ezur")
        self.assertEqual(display_name("ezur_yt"), "ezur yt")
        self.assertEqual(display_name("DESKTOP-KAGKOOO\\ezur"), "ezur")
        self.assertEqual(display_name("ezur@example.com"), "ezur")

    def test_a_long_account_is_cut_at_a_word(self):
        # The greeting is bounded: a three-line account would push the
        # state pill out of the hero's fixed height.
        self.assertEqual(display_name("equipo-de-soporte-tecnico-de-la-empresa"),
                         "equipo de soporte\u2026")
        self.assertEqual(display_name("x" * 40), "x" * 23 + "\u2026")
        self.assertEqual(display_name("a" * 24), "a" * 24, "a name at the cap")

    def test_a_system_account_is_no_name(self):
        for account in ("Administrator", "administrador", "SYSTEM", "Default",
                        "admin", "root", "guest", "Utilizador", ""):
            self.assertEqual(display_name(account), "", account)

    def test_a_missing_account_is_no_name(self):
        self.assertEqual(display_name(None), "")
        self.assertEqual(display_name("   "), "")


class _App:
    """The two words of the shell the greeting needs, and nothing else."""

    WORDS = {
        "home.greeting.morning": "Buenos días",
        "home.greeting.afternoon": "Buenas tardes",
        "home.greeting.evening": "Buenas noches",
        "home.greeting.night": "Buenas noches",
        "home.greeting.named": "{greeting}, {name}",
    }

    def t(self, key, **fmt):
        return self.WORDS.get(key, key).format(**fmt) if fmt else self.WORDS.get(key, key)


class GreetTest(unittest.TestCase):
    def test_the_greeting_names_the_part_of_the_day(self):
        app = _App()
        self.assertEqual(greet(app, 9, ""), "Buenos días")
        self.assertEqual(greet(app, 14, "Administrator"), "Buenas tardes")
        self.assertEqual(greet(app, 21, ""), "Buenas noches")

    def test_the_greeting_names_the_account_when_there_is_one(self):
        app = _App()
        self.assertEqual(greet(app, 21, "ezur"), "Buenas noches, ezur")
        self.assertEqual(greet(app, 9, "ezur"), "Buenos días, ezur")


if __name__ == "__main__":
    unittest.main()
