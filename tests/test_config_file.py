"""The settings file: the default path and the VANTA_CONFIG override.

A file-based config lets a bench, a test or a second profile run on its own
settings. Unset, the app keeps reading `settings.json` in the app folder, so
the default path and the default behaviour do not change.
"""
import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import resources


class ConfigPathTest(unittest.TestCase):
    def test_without_the_variable_the_default_path_is_used(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VANTA_CONFIG", None)
            self.assertEqual(resources.config_path(), resources.settings_path())

    def test_the_variable_points_at_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                self.assertEqual(resources.config_path(), os.path.abspath(target))

    def test_an_empty_variable_is_the_default(self):
        with mock.patch.dict(os.environ, {"VANTA_CONFIG": "   "}):
            self.assertEqual(resources.config_path(), resources.settings_path())


class LoadConfigTest(unittest.TestCase):
    def test_a_file_sets_the_same_keys_as_settings_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with open(target, "w", encoding="utf-8") as fh:
                json.dump({"mode": "heist", "theme": "light", "match_goal": 20,
                           "playstyle": "ball_hawk.pyla"}, fh)
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                data = resources.load_settings()
        self.assertEqual(data["mode"], "heist")
        self.assertEqual(data["theme"], "light")
        self.assertEqual(data["match_goal"], 20)
        self.assertEqual(data["playstyle"], "ball_hawk.pyla")

    def test_a_missing_file_returns_the_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": os.path.join(tmp, "nope.json")}):
                data = resources.load_settings()
        self.assertEqual(data, resources.SETTINGS_DEFAULTS)

    def test_a_bad_value_falls_back_to_the_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with open(target, "w", encoding="utf-8") as fh:
                json.dump({"mode": 7, "device": "gpu", "match_goal": 3}, fh)
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                data = resources.load_settings()
        self.assertEqual(data["mode"], resources.SETTINGS_DEFAULTS["mode"])
        self.assertEqual(data["device"], resources.SETTINGS_DEFAULTS["device"])
        self.assertEqual(data["match_goal"], resources.SETTINGS_DEFAULTS["match_goal"])

    def test_a_broken_file_is_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                data = resources.load_settings()
        self.assertEqual(data, resources.SETTINGS_DEFAULTS)


class SaveConfigTest(unittest.TestCase):
    def test_save_writes_the_chosen_file_and_not_settings_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            user = os.path.join(tmp, "settings.json")
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}), \
                    mock.patch.object(resources, "settings_path", return_value=user):
                self.assertTrue(resources.save_settings({"mode": "gem_grab"}))
            with open(target, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["mode"], "gem_grab")
            self.assertFalse(os.path.exists(user))

    def test_save_keeps_every_default_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "bench.json")
            with mock.patch.dict(os.environ, {"VANTA_CONFIG": target}):
                resources.save_settings({"mode": "heist"})
            with open(target, encoding="utf-8") as fh:
                saved = json.load(fh)
        self.assertEqual(sorted(saved), sorted(resources.SETTINGS_DEFAULTS))


if __name__ == "__main__":
    unittest.main()
