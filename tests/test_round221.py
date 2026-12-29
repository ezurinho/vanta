"""0.9.20: safe data files, HUD validation and playstyle tuning.

* `vanta.core.safefile` writes JSON atomically, keeps a last-good `.bak`
  copy and recovers a damaged file without throwing away the broken bytes.
* Settings, learning and playstyle options report the repair to the Settings
  page instead of silently loading defaults.
* `HudLayout` validates calibration files, fixes the square super radius on
  16:9 frames, and `live`/`doctor` check the HUD file before a run.
* `pyla.resolve` finds playstyles in the user folder without letting one
  broken file hide the bundled ones; `compare` and `bench` print JSON.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from vanta import __main__ as cli
from vanta.core import (
    bench,
    calibrate,
    compare,
    doctor,
    live,
    playstyle_options,
    resources,
    safefile,
)
from vanta.core.bench import HEIST_SAFE_HP, MatchResult
from vanta.core.hud import DEFAULT_LAYOUT, HudLayout, Zone
from vanta.core.learning import Learning
from vanta.core.live import Check, Layout, Tools
from vanta.core.pyla import PylaError, resolve
from vanta.core.sandbox import PlaystyleError
from vanta.ui import i18n
from vanta.ui import theme as T
from vanta.ui.pages import errors as error_page
from vanta.ui.pages import settings as settings_page

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUD_CONFIG = os.path.join(ROOT, "config", "hud-720.json")
UNIVERSAL = os.path.join(ROOT, "playstyles", "universal.pyla")


def _write(path, text):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    mode = "wb" if isinstance(text, bytes) else "w"
    kwargs = {} if isinstance(text, bytes) else {"encoding": "utf-8"}
    with open(path, mode, **kwargs) as handle:
        handle.write(text)


def _pyla_text(playstyle_id):
    header = {
        "schema": "vanta.pyla",
        "schema_version": 1,
        "id": playstyle_id,
        "name": playstyle_id.title(),
        "description": "A test playstyle.",
        "author": "ezurinho",
        "date": "2026-12-29",
        "brawlers": ["all"],
        "gamemodes": ["all"],
        "parameters": {"aggression": 1.25},
    }
    return json.dumps(header) + "\n\nmovement = (1.0, 0.0)\n"


class SafeFileTest(unittest.TestCase):
    def test_write_and_read_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            safefile.write_json(path, {"a": 1})
            self.assertEqual(safefile.read_json(path), ({"a": 1}, "ok"))
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_second_write_keeps_the_previous_good_file_as_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            safefile.write_json(path, {"a": 1})
            safefile.write_json(path, {"a": 2})
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"a": 2})
            with open(safefile.backup_path(path), encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"a": 1})
            self.assertEqual(safefile.corrupt_path(path), path + ".corrupt")

    def test_missing_file_is_reported_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "missing.json")
            self.assertEqual(safefile.read_json(path), (None, "missing"))
            self.assertFalse(os.path.exists(path + ".corrupt"))

    def test_damaged_file_is_restored_from_the_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            safefile.write_json(path, {"a": 1})
            safefile.write_json(path, {"a": 2})
            _write(path, b"{broken")
            data, status = safefile.read_json(path)
            self.assertEqual((data, status), ({"a": 1}, "recovered"))
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"a": 1})
            with open(path + ".corrupt", "rb") as handle:
                self.assertEqual(handle.read(), b"{broken")

    def test_damaged_file_without_a_backup_is_reported_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            _write(path, b"not json")
            self.assertEqual(safefile.read_json(path), (None, "corrupt"))
            with open(path + ".corrupt", "rb") as handle:
                self.assertEqual(handle.read(), b"not json")

    def test_a_wrong_json_type_counts_as_damaged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            safefile.write_json(path, {"a": 1})
            safefile.write_json(path, [1, 2])
            self.assertEqual(safefile.read_json(path, expect=dict),
                             ({"a": 1}, "recovered"))
            safefile.write_json(path, [3, 4])
            safefile.write_json(path, {"a": 5})
            self.assertEqual(safefile.read_json(path, expect=dict),
                             ({"a": 5}, "ok"))

    def test_a_damaged_file_does_not_replace_the_last_good_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "data.json")
            safefile.write_json(path, {"a": 1})
            safefile.write_json(path, {"a": 2})
            _write(path, b"{broken")
            safefile.write_json(path, {"a": 3})
            with open(safefile.backup_path(path), encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"a": 1})
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"a": 3})

    def test_a_failed_replace_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "dir.json")
            os.makedirs(path)
            with self.assertRaises(OSError):
                safefile.write_json(path, {"a": 1})
            self.assertFalse(os.path.exists(path + ".tmp"))


class SettingsRecoveryTest(unittest.TestCase):
    def test_settings_save_keeps_a_backup_and_reports_no_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            with mock.patch.object(resources, "config_path", return_value=path):
                self.assertTrue(resources.save_settings({"mode": "gem_grab"}))
                self.assertIsNone(resources.LAST_SAVE_ERROR)
                self.assertTrue(resources.save_settings({"mode": "heist"}))
                loaded = resources.load_settings()
            with open(safefile.backup_path(path), encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["mode"], "gem_grab")
            self.assertEqual(loaded["mode"], "heist")
            self.assertIsNone(resources.LAST_LOAD_STATUS)
            self.assertIsNone(resources.LAST_LOAD_NOTICE)

    def test_settings_recover_a_damaged_file_and_report_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            with mock.patch.object(resources, "config_path", return_value=path):
                resources.save_settings({"mode": "heist"})
                resources.save_settings({"mode": "brawl_ball"})
                _write(path, b"{broken")
                loaded = resources.load_settings()
            self.assertEqual(loaded["mode"], "heist")
            self.assertEqual(resources.LAST_LOAD_STATUS, "recovered")
            self.assertIn("settings file was damaged", resources.LAST_LOAD_NOTICE)
            self.assertTrue(os.path.exists(path + ".corrupt"))

    def test_settings_with_no_backup_use_defaults_and_report_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            _write(path, b"{broken")
            with mock.patch.object(resources, "config_path", return_value=path):
                loaded = resources.load_settings()
            self.assertEqual(loaded["mode"], resources.SETTINGS_DEFAULTS["mode"])
            self.assertEqual(resources.LAST_LOAD_STATUS, "corrupt")
            self.assertIn("defaults loaded", resources.LAST_LOAD_NOTICE)

    def test_settings_failed_save_records_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "settings.json")
            with mock.patch.object(resources, "LAST_SAVE_ERROR", None), \
                    mock.patch.object(resources, "config_path", return_value=path), \
                    mock.patch("vanta.core.resources.write_json",
                               side_effect=OSError("disk full")):
                self.assertFalse(resources.save_settings({"mode": "heist"}))
                self.assertEqual(resources.LAST_SAVE_ERROR, "settings: disk full")


class LearningRecoveryTest(unittest.TestCase):
    def test_learning_recovers_a_damaged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "learning.json")
            learning = Learning(path)
            learning.record("gem_grab", "bull", 10, 30.0, finished=True, won=True)
            learning.record("gem_grab", "bull", 8, 30.0, finished=True, won=True)
            _write(path, b"{broken")
            loaded = Learning(path)
            self.assertEqual(loaded.last_load_status, "recovered")
            self.assertIn("learning file was damaged", loaded.last_load_notice)
            self.assertTrue(loaded._modes)
            self.assertTrue(os.path.exists(path + ".corrupt"))

    def test_learning_without_a_backup_skips_and_reports_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "learning.json")
            _write(path, b"[]")
            loaded = Learning(path)
            self.assertEqual(loaded.last_load_status, "corrupt")
            self.assertIn("skipped", loaded.last_load_notice)
            self.assertEqual(loaded._modes, {})

    def test_learning_failed_save_records_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "learning.json")
            learning = Learning(path)
            with mock.patch("vanta.core.learning.write_json",
                            side_effect=OSError("disk full")):
                self.assertTrue(learning.record("gem_grab", "bull", 10, 30.0))
            self.assertEqual(learning.last_save_error, "learning: disk full")


class OptionsRecoveryTest(unittest.TestCase):
    def test_options_keep_a_backup_and_recover_a_damaged_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "playstyle-options.json")
            self.assertTrue(playstyle_options.save_store({"mine": {"x": 1}}, path))
            self.assertTrue(playstyle_options.save_store({"mine": {"x": 2}}, path))
            with open(safefile.backup_path(path), encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"mine": {"x": 1}})
            _write(path, b"{broken")
            self.assertEqual(playstyle_options.load_store(path), {"mine": {"x": 1}})
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle), {"mine": {"x": 1}})

    def test_options_damaged_store_without_backup_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "playstyle-options.json")
            _write(path, b"{broken")
            self.assertEqual(playstyle_options.load_store(path), {})
            self.assertTrue(os.path.exists(path + ".corrupt"))

    def test_options_failed_save_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "playstyle-options.json")
            with mock.patch("vanta.core.playstyle_options.write_json",
                            side_effect=OSError("disk full")):
                self.assertFalse(playstyle_options.save_store({"mine": {"x": 1}}, path))


class NoticeTest(unittest.TestCase):
    def test_save_error_text_combines_settings_and_learning(self):
        learning = SimpleNamespace(last_save_error="learning: nope")
        app = SimpleNamespace(learning=learning)
        with mock.patch.object(resources, "LAST_SAVE_ERROR", "settings: disk full"):
            self.assertEqual(error_page.save_error_text(app),
                             "settings: disk full | learning: nope")
        with mock.patch.object(resources, "LAST_SAVE_ERROR", None):
            self.assertEqual(error_page.save_error_text(app), "learning: nope")
        learning.last_save_error = None
        with mock.patch.object(resources, "LAST_SAVE_ERROR", None):
            self.assertEqual(error_page.save_error_text(app), "")

    def test_load_notice_combines_settings_and_learning(self):
        learning = SimpleNamespace(last_load_status=None, last_load_notice=None)
        app = SimpleNamespace(learning=learning)
        with mock.patch.object(resources, "LAST_LOAD_STATUS", "recovered"), \
                mock.patch.object(resources, "LAST_LOAD_NOTICE", "settings fixed"):
            self.assertEqual(error_page.load_notice(app), ("recovered", "settings fixed"))
        learning.last_load_status = "corrupt"
        learning.last_load_notice = "learning skipped"
        with mock.patch.object(resources, "LAST_LOAD_STATUS", "recovered"), \
                mock.patch.object(resources, "LAST_LOAD_NOTICE", "settings fixed"):
            self.assertEqual(error_page.load_notice(app),
                             ("corrupt", "settings fixed | learning skipped"))
        learning.last_load_status = None
        learning.last_load_notice = None
        with mock.patch.object(resources, "LAST_LOAD_STATUS", None), \
                mock.patch.object(resources, "LAST_LOAD_NOTICE", None):
            self.assertEqual(error_page.load_notice(app), ("", ""))

    def test_settings_page_shows_a_repair_before_saved(self):
        class Label:
            def __init__(self):
                self.kwargs = {}

            def configure(self, **kwargs):
                self.kwargs.update(kwargs)

        class App:
            def __init__(self, learning=None):
                self.learning = learning

            def t(self, key):
                return {
                    "settings.saved": "saved",
                    "settings.not_saved": "not saved: %s",
                    "settings.load_recovered": "recovered: %s",
                    "settings.load_problem": "load warning: %s",
                }[key]

        page = SimpleNamespace(app=App(), persistence=Label())
        with mock.patch.object(resources, "LAST_SAVE_ERROR", None), \
                mock.patch.object(resources, "LAST_LOAD_STATUS", None), \
                mock.patch.object(resources, "LAST_LOAD_NOTICE", None):
            settings_page.SettingsPage.refresh_persistence(page)
            self.assertEqual(page.persistence.kwargs, {"text": "saved", "fg": T.DIM})
            resources.LAST_LOAD_STATUS = "recovered"
            resources.LAST_LOAD_NOTICE = "settings fixed"
            settings_page.SettingsPage.refresh_persistence(page)
            self.assertEqual(page.persistence.kwargs,
                             {"text": "recovered: settings fixed", "fg": T.ACCENT})
            resources.LAST_LOAD_STATUS = "corrupt"
            resources.LAST_LOAD_NOTICE = "settings skipped"
            settings_page.SettingsPage.refresh_persistence(page)
            self.assertEqual(page.persistence.kwargs,
                             {"text": "load warning: settings skipped", "fg": T.BAD})
            resources.LAST_SAVE_ERROR = "settings: disk full"
            settings_page.SettingsPage.refresh_persistence(page)
            self.assertEqual(page.persistence.kwargs,
                             {"text": "not saved: settings: disk full", "fg": T.BAD})


class I18nTest(unittest.TestCase):
    def test_the_load_notice_keys_exist_in_every_language(self):
        self.assertEqual(i18n.tr("en", "settings.load_recovered"), "recovered: %s")
        self.assertEqual(i18n.tr("es", "settings.load_recovered"), "recuperado: %s")
        self.assertEqual(i18n.tr("pt", "settings.load_recovered"), "recuperado: %s")
        self.assertEqual(i18n.tr("en", "settings.load_problem"), "load warning: %s")
        self.assertEqual(i18n.tr("es", "settings.load_problem"), "aviso al cargar: %s")
        self.assertEqual(i18n.tr("pt", "settings.load_problem"), "aviso ao carregar: %s")


class HudLayoutTest(unittest.TestCase):
    def test_bundled_config_loads_with_three_ammo_super_and_clock(self):
        layout = HudLayout.load(HUD_CONFIG)
        self.assertEqual(len(layout.ammo), 3)
        self.assertIsInstance(layout.super, Zone)
        self.assertIsInstance(layout.clock, Zone)
        self.assertEqual(layout.summary(), "3 ammo boxes \u00b7 super \u00b7 clock")

    def test_super_point_radius_uses_square_pixels_on_a_wide_frame(self):
        layout = HudLayout.from_dict({
            "frame": [1280, 720],
            "hud": {"super": {"point": [0.5, 0.5], "radius": 0.06}},
        })
        zone = layout.super
        self.assertAlmostEqual(zone.w, 0.12, places=4)
        self.assertAlmostEqual(zone.h, 0.213333, places=4)
        self.assertAlmostEqual(zone.x, 0.44, places=4)
        self.assertAlmostEqual(zone.y, 0.393333, places=4)

    def test_super_point_is_clamped_to_the_frame(self):
        layout = HudLayout.from_dict({
            "frame": [1280, 720],
            "hud": {"super": {"point": [0.0, 0.0], "radius": 0.06}},
        })
        zone = layout.super
        self.assertEqual((zone.x, zone.y), (0.0, 0.0))
        self.assertAlmostEqual(zone.w, 0.06, places=4)
        self.assertAlmostEqual(zone.h, 0.106667, places=4)
        self.assertLessEqual(zone.x + zone.w, 1.0)
        self.assertLessEqual(zone.y + zone.h, 1.0)

    def test_super_box_and_clock_box_are_still_accepted(self):
        layout = HudLayout.from_dict({
            "hud": {
                "super": {"x": 0.1, "y": 0.2, "w": 0.05, "h": 0.06},
                "clock": {"x": 0.4, "y": 0.01, "w": 0.08, "h": 0.04},
            },
        })
        self.assertEqual(layout.super, Zone(0.1, 0.2, 0.05, 0.06))
        self.assertEqual(layout.clock, Zone(0.4, 0.01, 0.08, 0.04))
        self.assertEqual(layout.summary(), "super \u00b7 clock")

    def test_missing_sections_are_empty(self):
        for data in ({}, {"hud": {"ammo": [], "super": {}}}):
            with self.subTest(data=data):
                layout = HudLayout.from_dict(data)
                self.assertEqual(layout, HudLayout())
                self.assertEqual(layout.summary(), "empty")

    def test_bad_layouts_raise_clear_errors(self):
        box = {"x": 0.0, "y": 0.0, "w": 0.1, "h": 0.1}
        cases = [
            ("bad", "JSON object"),
            ({"hud": []}, "hud must be"),
            ({"frame": [1280]}, "frame must be"),
            ({"frame": [0, 720]}, "frame must be positive"),
            ({"hud": {"ammo": {"x": 1}}}, "ammo must be a list"),
            ({"hud": {"ammo": [box]}}, "three boxes"),
            ({"hud": {"ammo": [{"x": 0, "y": 0, "w": 0.1}] * 3}}, "missing h"),
            ({"hud": {"ammo": [{"x": 0, "y": 0, "w": 0, "h": 0.1}] * 3}},
             "positive width"),
            ({"hud": {"ammo": [{"x": 0.95, "y": 0, "w": 0.1, "h": 0.1}] * 3}},
             "outside the frame"),
            ({"hud": {"ammo": [{"x": True, "y": 0, "w": 0.1, "h": 0.1}] * 3}},
             "must be a number"),
            ({"hud": {"super": "x"}}, "box or a point"),
            ({"hud": {"super": {"radius": 0.06}}}, "needs a point"),
            ({"hud": {"super": {"point": [0.5], "radius": 0.06}}},
             "point must be"),
            ({"hud": {"super": {"point": [1.2, 0.5], "radius": 0.06}}},
             "outside the frame"),
            ({"hud": {"super": {"point": [0.5, 0.5], "radius": 0}}},
             "radius must be positive"),
            ({"hud": {"clock": [1, 2]}}, "hud.clock must be an object"),
        ]
        for data, fragment in cases:
            with self.subTest(fragment=fragment, data=data):
                with self.assertRaises(ValueError) as caught:
                    HudLayout.from_dict(data)
                self.assertIn(fragment, str(caught.exception))

    def test_hud_layout_load_wraps_errors_with_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = os.path.join(tmp, "bad.json")
            _write(bad_json, "{not json")
            with self.assertRaises(ValueError) as caught:
                HudLayout.load(bad_json)
            self.assertIn(bad_json, str(caught.exception))
            self.assertIn("not readable JSON", str(caught.exception))
            bad_box = os.path.join(tmp, "box.json")
            _write(bad_box, json.dumps({
                "hud": {"clock": {"x": 0.95, "y": 0, "w": 0.2, "h": 0.1}},
            }))
            with self.assertRaises(ValueError) as caught:
                HudLayout.load(bad_box)
            self.assertIn(bad_box, str(caught.exception))
            self.assertIn("outside the frame", str(caught.exception))
        self.assertIs(HudLayout.load(None), DEFAULT_LAYOUT)

    def test_calibrate_hud_layout_returns_the_validated_layout(self):
        with open(HUD_CONFIG, encoding="utf-8") as handle:
            data = json.load(handle)
        layout = calibrate.hud_layout(data)
        self.assertEqual(layout.summary(), "3 ammo boxes \u00b7 super \u00b7 clock")
        with self.assertRaises(ValueError):
            calibrate.hud_layout({"hud": {"clock": {"x": 2, "y": 0, "w": 1, "h": 1}}})


class LiveChecksTest(unittest.TestCase):
    def test_hud_layout_path_prefers_the_environment_and_falls_back_to_bundled(self):
        with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": "C:/x.json"}):
            self.assertEqual(live.hud_layout_path(), "C:/x.json")
        with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": ""}):
            self.assertEqual(live.hud_layout_path(), HUD_CONFIG)

    def test_hud_layout_check_accepts_the_bundled_file(self):
        with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": ""}):
            check = live.hud_layout_check()
        self.assertEqual(check.state, "ok")
        self.assertIn("hud-720.json", check.detail)
        self.assertIn("3 ammo boxes", check.detail)
        self.assertEqual(check.hint, "")
        self.assertTrue(check.detail_es)

    def test_hud_layout_check_names_a_bad_file_and_the_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "hud.json")
            _write(path, json.dumps({
                "hud": {"super": {"point": [0.5, 0.5], "radius": -1}},
            }))
            check = live.hud_layout_check(path)
        self.assertEqual(check.state, "fail")
        self.assertIn("radius must be positive", check.detail)
        self.assertIn("calibrate", check.hint)
        self.assertTrue(check.hint_es)
        self.assertIn("no v\u00e1lido", check.detail_es)

    def test_hud_layout_check_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            check = live.hud_layout_check(os.path.join(tmp, "missing.json"))
        self.assertEqual(check.state, "fail")
        self.assertIn("fix or replace", check.hint)

    def test_hud_layout_check_without_a_file_is_ok(self):
        with mock.patch("vanta.core.live.hud_layout_path", return_value=None):
            check = live.hud_layout_check()
        self.assertEqual(check.state, "ok")
        self.assertEqual(check.detail, "built-in HUD layout")

    def test_environment_checks_includes_the_hud_layout(self):
        fake = Check("fake", "ok", "ok", "")
        with mock.patch("vanta.core.live.scrcpy_check", return_value=fake), \
                mock.patch("vanta.core.live.runtime_check", return_value=fake), \
                mock.patch("vanta.core.live.model_check", return_value=fake), \
                mock.patch("vanta.core.live.profile_check", return_value=fake), \
                mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": ""}):
            checks = live.environment_checks(Tools())
        self.assertEqual([check.name for check in checks],
                         ["fake", "fake", "fake", "fake", "hud_layout"])
        self.assertEqual(checks[-1].state, "ok")

    def test_live_main_refuses_a_bad_hud_layout_before_a_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "hud.json")
            _write(bad, "{not json")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {
                    "VANTA_HUD_LAYOUT": "",
                    "VANTA_CONFIG": os.path.join(tmp, "settings.json"),
            }), mock.patch("vanta.core.live.load_settings",
                           return_value={"device": "auto"}), \
                    contextlib.redirect_stdout(out):
                code = live.main(["--check", "--hud-layout", bad])
        self.assertEqual(code, 9)
        self.assertIn("hud layout:", out.getvalue())
        self.assertIn("not readable JSON", out.getvalue())

    def test_doctor_inspect_appends_the_hud_layout_check(self):
        tools = Tools(adb=None, serial=None, how="missing", scrcpy=None)
        with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": ""}):
            report = doctor.inspect(tools=tools)
        checks = {check.name: check for check in report.checks}
        self.assertIn("hud_layout", checks)
        self.assertEqual(checks["hud_layout"].state, "ok")
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "hud.json")
            _write(bad, "{not json")
            with mock.patch.dict(os.environ, {"VANTA_HUD_LAYOUT": bad}):
                report = doctor.inspect(tools=tools)
        checks = {check.name: check for check in report.checks}
        self.assertEqual(checks["hud_layout"].state, "fail")
        self.assertIn("hud_layout", report.missing)


class LayoutTest(unittest.TestCase):
    def test_layout_load_none_is_default(self):
        self.assertEqual(Layout.load(None), Layout())

    def test_layout_load_valid_file_with_gadget_and_hypercharge(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "layout.json")
            _write(path, json.dumps({
                "joystick": [0.1, 0.2],
                "attack": [0.3, 0.4],
                "super": [0.5, 0.6],
                "gadget": [0.7, 0.8],
                "hypercharge": [0.9, 0.1],
            }))
            layout = Layout.load(path)
        self.assertEqual(layout.joystick, (0.1, 0.2))
        self.assertEqual(layout.attack, (0.3, 0.4))
        self.assertEqual(layout.super_, (0.5, 0.6))
        self.assertEqual(layout.gadget, (0.7, 0.8))
        self.assertEqual(layout.hypercharge, (0.9, 0.1))

    def test_layout_load_rejects_bad_json_and_shape(self):
        cases = [
            ("{not json", "not readable JSON"),
            ("[]", "layout must be a JSON object"),
            (json.dumps({"joystick": [0.1]}), "joystick must be [x, y]"),
            (json.dumps({"attack": ["x", 0.2]}), "attack must be two numbers"),
            (json.dumps({"super": [float("nan"), 0.2]}),
             "super must be finite numbers"),
            (json.dumps({"gadget": [1.2, 0.2]}), "gadget is outside the frame"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for index, (source, fragment) in enumerate(cases):
                path = os.path.join(tmp, "layout%d.json" % index)
                _write(path, source)
                with self.subTest(fragment=fragment):
                    with self.assertRaises(ValueError) as caught:
                        Layout.load(path)
                    self.assertIn(path, str(caught.exception))
                    self.assertIn(fragment, str(caught.exception))


class PylaResolveTest(unittest.TestCase):
    def test_resolve_finds_a_user_playstyle_and_ignores_a_broken_neighbour(self):
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = os.path.join(tmp, "Vanta", "playstyles")
            os.makedirs(user_dir)
            _write(os.path.join(user_dir, "custom.pyla"), _pyla_text("custom"))
            _write(os.path.join(user_dir, "oops.pyla"), "{broken")
            with mock.patch.dict(os.environ, {
                    "LOCALAPPDATA": tmp,
                    "VANTA_PLAYSTYLE_DIR": "",
            }):
                self.assertEqual(resolve("custom").id, "custom")
                self.assertEqual(resolve("ball_hawk").id, "ball_hawk")
                with self.assertRaises(PylaError) as caught:
                    resolve("nothing_here")
            self.assertIn("known ids:", str(caught.exception))
            self.assertIn("ball_hawk", str(caught.exception))

    def test_resolve_explicit_folder_still_restricts_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write(os.path.join(tmp, "mine.pyla"), _pyla_text("mine"))
            _write(os.path.join(tmp, "broken.pyla"), "{broken")
            with mock.patch.dict(os.environ, {"VANTA_PLAYSTYLE_DIR": tmp}):
                self.assertEqual(resolve("mine").id, "mine")
                with self.assertRaises(PylaError):
                    resolve("broken")
                with self.assertRaises(PylaError) as caught:
                    resolve("ball_hawk")
            self.assertIn("known ids: mine", str(caught.exception))

    def test_resolve_missing_explicit_folder_is_a_folder_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope")
            with mock.patch.dict(os.environ, {"VANTA_PLAYSTYLE_DIR": missing}):
                with self.assertRaises(PylaError) as caught:
                    resolve("mine")
            self.assertIn("readable directory", str(caught.exception))


def _fake_match(mode_id, playstyle_path, seed=0, lead=True, ally=True,
                brawler="bull"):
    won = mode_id in ("gem_grab", "brawl_ball") and seed == 1
    safe_hp = HEIST_SAFE_HP * 0.5 if mode_id == "heist" else None
    return MatchResult(
        mode_id, seed, won, 10.0 if won else 30.0,
        2 if won else 1, 10 if won else 3, safe_hp, 0.5,
        2, 1, 100.0, shots=10, hits=5, dealt=250.0,
    )


class CompareJsonTest(unittest.TestCase):
    def test_summarize_adds_one_row_per_mode(self):
        path = compare.resolve_path("ball_hawk")
        with mock.patch("vanta.core.compare.run_match", side_effect=_fake_match):
            row = compare.summarize(path, ("gem_grab", "heist"), 2, 1)
        self.assertEqual([item["mode"] for item in row["modes"]],
                         ["gem_grab", "heist"])
        self.assertEqual(row["runs"], 4)
        self.assertEqual(row["done"], 1)
        self.assertEqual(row["modes"][0]["done"], 1)
        self.assertEqual(row["modes"][1]["done"], 0)
        self.assertEqual(row["modes"][1]["obj_pct"], 50.0)

    def test_run_compare_json_is_one_object(self):
        out = io.StringIO()
        with mock.patch("vanta.core.compare.run_match", side_effect=_fake_match), \
                contextlib.redirect_stdout(out):
            code = compare.run_compare(
                ["ball_hawk", "universal"], ("gem_grab", "heist"), 2, 1,
                json_output=True)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["modes"], ["gem_grab", "heist"])
        self.assertEqual(payload["matches"], 2)
        self.assertEqual(payload["seed"], 1)
        self.assertEqual(payload["brawler"], "bull")
        self.assertTrue(payload["lead"])
        self.assertTrue(payload["ally"])
        self.assertEqual(len(payload["playstyles"]), 2)
        row = payload["playstyles"][0]
        self.assertEqual(row["name"], "BALL HAWK v2.33")
        self.assertEqual(row["runs"], 4)
        self.assertEqual(row["done"], 1)
        self.assertEqual(row["done_pct"], 25.0)
        self.assertEqual(row["hit_pct"], 50.0)
        self.assertAlmostEqual(row["obj_pct"], 57.5)
        self.assertEqual(len(row["modes"]), 2)
        self.assertEqual(payload["best"]["name"], "BALL HAWK v2.33")
        self.assertEqual(payload["best"]["done_pct"], 25.0)

    def test_compare_cli_json_flag_prints_the_object(self):
        out = io.StringIO()
        with mock.patch("vanta.core.compare.run_match", side_effect=_fake_match), \
                contextlib.redirect_stdout(out):
            code = compare.main(
                ["ball_hawk", "--modes", "gem_grab", "--matches", "1", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["modes"], ["gem_grab"])
        self.assertEqual(payload["matches"], 1)
        self.assertEqual(payload["playstyles"][0]["name"], "BALL HAWK v2.33")
        self.assertEqual(payload["best"]["name"], "BALL HAWK v2.33")

    def test_compare_resolve_path_reports_a_missing_name(self):
        with self.assertRaises(PlaystyleError) as caught:
            compare.resolve_path("definitely_missing_style")
        self.assertIn("known ids:", str(caught.exception))


class BenchJsonTest(unittest.TestCase):
    def test_run_bench_json_is_one_object_with_mode_rows(self):
        out = io.StringIO()
        with mock.patch("vanta.core.bench.run_match", side_effect=_fake_match), \
                contextlib.redirect_stdout(out):
            code = bench.run_bench(
                UNIVERSAL, modes=("brawl_ball",), matches=2, seed=1,
                json_output=True)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["playstyle"], "VANTA UNIVERSAL v1.9")
        self.assertEqual(payload["brawler"], "bull")
        self.assertEqual(payload["seed"], 1)
        self.assertEqual(payload["matches"], 2)
        self.assertTrue(payload["lead"])
        self.assertTrue(payload["ally"])
        self.assertEqual(len(payload["modes"]), 1)
        row = payload["modes"][0]
        self.assertEqual(set(row), {
            "mode", "runs", "done", "done_pct", "min_s", "median_s", "max_s",
            "deaths", "dealt", "taken", "kills", "hit_pct", "obj_pct",
        })
        self.assertEqual(row["mode"], "brawl_ball")
        self.assertEqual(row["runs"], 2)
        self.assertEqual(row["done"], 1)
        self.assertEqual(row["done_pct"], 50.0)
        self.assertEqual(row["min_s"], 10.0)
        self.assertEqual(row["median_s"], 10.0)
        self.assertEqual(row["max_s"], 10.0)
        self.assertEqual(row["deaths"], 1.0)
        self.assertEqual(row["dealt"], 250.0)
        self.assertEqual(row["taken"], 100.0)
        self.assertEqual(row["kills"], 2.0)
        self.assertEqual(row["hit_pct"], 50.0)
        self.assertEqual(row["obj_pct"], 75.0)

    def test_run_bench_json_with_no_wins_has_null_times(self):
        def loser(mode_id, playstyle_path, seed=0, lead=True, ally=True,
                  brawler="bull"):
            return MatchResult(mode_id, seed, False, 30.0, 0, 0, None, 0.0,
                               0, 2, 20.0, shots=0, hits=0, dealt=0.0)

        out = io.StringIO()
        with mock.patch("vanta.core.bench.run_match", side_effect=loser), \
                contextlib.redirect_stdout(out):
            code = bench.run_bench(
                UNIVERSAL, modes=("brawl_ball",), matches=1, seed=1,
                json_output=True)
        self.assertEqual(code, 0)
        row = json.loads(out.getvalue())["modes"][0]
        self.assertEqual(row["done"], 0)
        self.assertIsNone(row["min_s"])
        self.assertIsNone(row["median_s"])
        self.assertIsNone(row["max_s"])
        self.assertEqual(row["hit_pct"], 0.0)

    def test_the_main_cli_passes_json_to_the_bench(self):
        out = io.StringIO()
        with mock.patch("vanta.core.bench.run_match", side_effect=_fake_match), \
                contextlib.redirect_stdout(out):
            code = cli.main(["--bench", "--mode", "brawl_ball",
                             "--matches", "1", "--seed", "1", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["modes"][0]["mode"], "brawl_ball")
        self.assertEqual(payload["modes"][0]["done"], 1)


if __name__ == "__main__":
    unittest.main()
