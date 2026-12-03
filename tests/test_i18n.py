import unittest

from vanta import i18n, modes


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
        self.assertEqual(i18n.tr("xx", "nav.home"), "Home")
        self.assertEqual(i18n.tr("en", "not-a-key"), "not-a-key")

    def test_english_is_the_shells_default(self):
        """The app opens in English: the constants and the fallback pin it."""
        from vanta import resources
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(resources.SETTINGS_DEFAULTS["language"], "en")
        self.assertEqual(i18n.tr("fr", "nav.home"), "Home")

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


if __name__ == "__main__":
    unittest.main()
