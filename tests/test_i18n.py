import ast
import pathlib
import string
import unittest

from vanta.core import modes
from vanta.ui import i18n


class TranslationTests(unittest.TestCase):
    def test_every_key_has_every_language(self):
        for key, row in i18n.STRINGS.items():
            for code in i18n.LANGUAGES:
                self.assertTrue(row.get(code), "%s is missing %s" % (key, code))

    def test_every_mode_win_condition_is_a_key_in_three_languages(self):
        """A mode that carries its prose shows English in a Spanish page."""
        for mode in modes.MODES.values():
            self.assertTrue(mode.win.startswith("mode."), mode.id)
            for language in i18n.LANGUAGES:
                text = i18n.tr(language, mode.win)
                self.assertNotEqual(text, mode.win, (mode.id, language))
                self.assertTrue(text.strip())

    def test_unknown_language_uses_the_default_and_keys_survive(self):
        # English is the shell's default: an unknown code falls back to it,
        # not to a hardcoded Spanish word.
        self.assertEqual(i18n.tr("xx", "nav.home"),
                         i18n.tr(i18n.DEFAULT_LANGUAGE, "nav.home"))
        self.assertEqual(i18n.tr("xx", "nav.home"), "home")
        self.assertEqual(i18n.tr("en", "not-a-key"), "not-a-key")

    def test_english_is_the_shells_default(self):
        """The app opens in English: the constants and the fallback pin it."""
        from vanta.core import resources
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(resources.SETTINGS_DEFAULTS["language"], "en")
        self.assertEqual(i18n.tr("fr", "nav.home"), "home")

    def test_the_goal_line_names_its_plural_in_every_language(self):
        for code in i18n.LANGUAGES:
            text = i18n.tr(code, "log.n_goals", count=2, es="es", s="s")
            self.assertNotIn("{", text, code)
            self.assertIn("2", text, code)

    def test_a_missing_plural_suffix_is_filled_from_the_count(self):
        """`tr` names the suffix its string asks for: a call site that
        passes only the count cannot print the template's own braces."""
        self.assertEqual(i18n.tr("en", "log.n_goals", count=2), "2 goals")
        self.assertEqual(i18n.tr("es", "log.n_goals", count=2), "2 goles")
        self.assertEqual(i18n.tr("en", "log.n_goals", count=1), "1 goal")
        self.assertEqual(i18n.tr("es", "log.n_goals", count=1), "1 gol")
        # An explicit suffix still wins: the call site stays in charge.
        self.assertEqual(i18n.tr("en", "log.n_goals", count=2, s=""),
                         "2 goal")

    def test_a_formatted_count_still_names_its_plural(self):
        """`fmt_count` hands `tr` a string: the digits decide the suffix."""
        self.assertEqual(i18n.tr("es", "history.goals", count="1,234"),
                         "1,234 goles")
        self.assertEqual(i18n.tr("en", "history.goals", count="1"),
                         "1 goal")


class CallSitePluralTest(unittest.TestCase):
    """Every call site feeds the plural fields its key asks for.

    The bug this pins: `t("log.n_goals", count=2)` with no suffix printed the
    template's `{count} goal{s}`. `tr` now fills the suffix from the count, so
    a call site has to pass either the suffixes or the count itself.
    """

    def test_every_call_site_feeds_its_plural_fields(self):
        root = pathlib.Path(__file__).resolve().parent.parent / "vanta"
        problems = []
        for path in sorted(root.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not node.args:
                    continue
                func = node.func
                name = getattr(func, "attr", None) or getattr(func, "id", None)
                if name not in ("t", "tr"):
                    continue
                key = (node.args[1] if name == "tr" and len(node.args) > 1
                       else node.args[0])
                if not (isinstance(key, ast.Constant)
                        and isinstance(key.value, str)):
                    continue
                table = i18n.STRINGS.get(key.value)
                if not table:
                    continue
                fields = set()
                for text in table.values():
                    fields.update(f for _, f, _, _
                                  in string.Formatter().parse(text) if f)
                plural = fields & set(i18n.PLURAL_SUFFIX)
                if not plural:
                    continue
                kwargs = {kw.arg for kw in node.keywords if kw.arg}
                if plural <= kwargs or {"count", "n"} & kwargs:
                    continue
                problems.append("%s:%d %r" % (path.name, node.lineno,
                                              key.value))
        self.assertEqual(problems, [], "a call site prints its own braces")

    def test_named_placeholders_are_filled(self):
        text = i18n.tr("es", "brawlers.reco", mode="Solo Showdown",
                       playstyle="universal.pyla")
        self.assertIn("Solo Showdown", text)
        self.assertIn("universal.pyla", text)

    def test_normalise_keeps_known_codes_and_defaults_the_rest(self):
        self.assertEqual(i18n.normalise("EN"), "en")
        self.assertEqual(i18n.normalise("pt"), "pt")
        self.assertEqual(i18n.normalise("fr"), i18n.DEFAULT_LANGUAGE)
        self.assertEqual(i18n.normalise(None), i18n.DEFAULT_LANGUAGE)


class LowercaseChromeTest(unittest.TestCase):
    """A label is lowercase; a sentence, a month and a keycap are not.

    The shell reads as one voice: nav items, page titles, card headings and
    statuses start lowercase in every language.  Greetings, win conditions
    and month names are sentences or names, and a shortcut is a keycap, so
    those keys keep their case.
    """

    SENTENCE_KEYS = ("home.greeting.", "mode.", "month.",
                     "settings.shortcut", "rail.license")

    def test_every_short_label_starts_lowercase(self):
        problems = []
        for key, row in i18n.STRINGS.items():
            if key.startswith(self.SENTENCE_KEYS):
                continue
            for code, text in row.items():
                if not text or not text[:1].isupper():
                    continue
                if len(text.split()) > 3 or text.endswith((".", "!", "?", ":")):
                    continue
                problems.append("%s [%s]: %r" % (key, code, text))
        self.assertEqual(problems, [], "a chrome label starts uppercase")


if __name__ == "__main__":
    unittest.main()
