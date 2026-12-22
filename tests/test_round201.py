"""0.9.0: playstyle options and per-brawler playstyles.

* `playstyle_options` saves the values of the controls a `.pyla` header
  declares, cleans them against the header and applies them at runtime.
* `brawler_styles` maps one brawler to one playstyle file; the Brawlers page
  cycles the choice and full auto switches the brain with the picked brawler.
* The Playstyles page draws one row per declared option and saves each change.
"""
from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import (
    brawler_styles,
    live,
    resources,
    session,
)
from vanta.core import (
    playstyle_options as po,
)
from vanta.core import runner as worker
from vanta.core.pyla import apply_playstyle_options, parse_text
from vanta.core.sim import SimDetector
from vanta.ui import i18n

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def option_header(**extra):
    base = {
        "schema": "vanta.pyla",
        "schema_version": 1,
        "id": "demo",
        "name": "Demo",
        "description": "A test playstyle.",
        "author": "ezurinho",
        "date": "2026-12-22",
        "options": [
            {"key": "aimbot", "type": "toggle", "default": True,
             "label": "Aim bot"},
            {"key": "reach", "type": "number", "default": 3, "min": 1,
             "max": 8, "step": 1, "label": "Reach", "unit": "tiles"},
            {"key": "mode", "type": "select", "default": "fast",
             "choices": ["fast", "slow"], "label": "Mode"},
            {"key": "note", "type": "text", "default": "hi", "label": "Note"},
        ],
    }
    base.update(extra)
    return base


def pyla_text(header=None, body="movement = (0.0, 0.0)\n"):
    return json.dumps(header or option_header(), separators=(",", ":")) + "\n\n" + body


def speed_text(playstyle_id="spd", default=2.0, extra=None):
    header = {
        "schema": "vanta.pyla",
        "schema_version": 1,
        "id": playstyle_id,
        "name": "Speed",
        "description": "Moves by the speed option.",
        "author": "ezurinho",
        "date": "2026-12-22",
        "options": [
            {"key": "speed", "type": "number", "default": default,
             "min": 0.0, "max": 10.0, "step": 0.5},
        ],
    }
    if extra:
        header.update(extra)
    body = "movement = (float(options.get('speed', 0.0)), 0.0)\n"
    return json.dumps(header, separators=(",", ":")) + "\n\n" + body


class OptionsCoreTest(unittest.TestCase):
    def test_declared_and_defaults_read_the_header(self):
        document = parse_text(pyla_text())
        self.assertEqual([item["key"] for item in po.declared(document)],
                         ["aimbot", "reach", "mode", "note"])
        self.assertEqual(po.defaults(document),
                         {"aimbot": True, "reach": 3, "mode": "fast",
                          "note": "hi"})
        self.assertEqual(po.document_id(document), "demo")
        plain = parse_text("movement = (0.0, 0.0)\n")
        self.assertEqual(po.declared(plain), [])
        self.assertEqual(po.defaults(plain), {})

    def test_clean_value_fits_each_control(self):
        document = parse_text(pyla_text())
        toggle, number, select, text = po.declared(document)
        self.assertIs(po.clean_value(toggle, False), False)
        self.assertIs(po.clean_value(toggle, "yes"), True)
        self.assertEqual(po.clean_value(number, 99), 8)
        self.assertEqual(po.clean_value(number, 0), 1)
        self.assertEqual(po.clean_value(number, 2.5), 2.5)
        self.assertEqual(po.clean_value(number, "x"), 3)
        self.assertEqual(po.clean_value(number, True), 3)
        self.assertEqual(po.clean_value(number, float("nan")), 3)
        self.assertEqual(po.clean_value(select, "slow"), "slow")
        self.assertEqual(po.clean_value(select, "nope"), "fast")
        self.assertEqual(po.clean_value(text, "bye"), "bye")
        self.assertEqual(po.clean_value(text, 5), "hi")

    def test_clean_values_returns_every_declared_key(self):
        document = parse_text(pyla_text())
        values = po.clean_values(document, {"aimbot": False, "reach": 99,
                                            "mode": "nope", "extra": 1})
        self.assertEqual(values, {"aimbot": False, "reach": 8,
                                  "mode": "fast", "note": "hi"})
        self.assertEqual(po.clean_values(document, None),
                         po.defaults(document))

    def test_stored_values_keeps_only_changes(self):
        document = parse_text(pyla_text())
        stored = po.stored_values(document, {"aimbot": True, "reach": 5,
                                             "mode": "fast", "note": "hi",
                                             "unknown": 1})
        self.assertEqual(stored, {"reach": 5})

    def test_update_value_round_trip_and_default_removal(self):
        document = parse_text(pyla_text())
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "options.json")
            cleaned, ok = po.update_value(document, "aimbot", False, path=path)
            self.assertEqual((cleaned, ok), (False, True))
            self.assertEqual(po.load_store(path), {"demo": {"aimbot": False}})
            self.assertEqual(po.saved_for(document, path=path),
                             {"aimbot": False})
            self.assertEqual(po.values_for(document, path=path)["aimbot"],
                             False)
            self.assertTrue(po.has_saved(document, path=path))
            # Setting the default back removes the stored entry.
            cleaned, ok = po.update_value(document, "aimbot", True, path=path)
            self.assertEqual((cleaned, ok), (True, True))
            self.assertEqual(po.load_store(path), {})
            self.assertFalse(po.has_saved(document, path=path))
            # An unknown key changes nothing.
            self.assertEqual(po.update_value(document, "nope", 1, path=path),
                             (None, False))
            # Reset removes only this playstyle.
            po.update_value(document, "reach", 6, path=path)
            po.save_store({"other": {"x": 1}, "demo": {"reach": 6}}, path)
            self.assertTrue(po.reset_values(document, path=path))
            self.assertEqual(po.load_store(path), {"other": {"x": 1}})

    def test_a_broken_store_is_empty_and_a_failed_save_is_false(self):
        document = parse_text(pyla_text())
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "options.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            self.assertEqual(po.load_store(path), {})
            with mock.patch("vanta.core.playstyle_options.os.replace",
                            side_effect=OSError("disk full")):
                self.assertFalse(po.save_store({"demo": {"reach": 4}}, path))
                cleaned, ok = po.update_value(document, "reach", 4, path=path)
            self.assertEqual((cleaned, ok), (4, False))
            self.assertFalse(os.path.exists(path + ".tmp"))

    def test_saved_values_are_cleaned_against_the_current_header(self):
        document = parse_text(pyla_text())
        store = {"demo": {"reach": 99, "aimbot": "yes", "gone": 1,
                          "mode": "slow"}}
        self.assertEqual(po.saved_for(document, store=store),
                         {"reach": 8, "mode": "slow"})
        self.assertEqual(po.values_for(document, store=store),
                         {"aimbot": True, "reach": 8, "mode": "slow",
                          "note": "hi"})

    def test_format_number_and_value(self):
        self.assertEqual(po.format_number(3.0), "3")
        self.assertEqual(po.format_number(3), "3")
        self.assertEqual(po.format_number(4.5), "4.5")
        self.assertEqual(po.format_number(0.35), "0.35")
        self.assertEqual(po.format_number(-0.0), "0")
        document = parse_text(pyla_text())
        toggle, number, select, text = po.declared(document)
        self.assertEqual(po.format_value(toggle, False), "off")
        self.assertEqual(po.format_value(toggle, True), "on")
        self.assertEqual(po.format_value(number, 3), "3 tiles")
        self.assertEqual(po.format_value(select, "slow"), "slow")
        self.assertEqual(po.format_value(text, "hi"), "hi")

    def test_apply_playstyle_options_order(self):
        header = option_header(parameters={"aggression": 1.25})
        header["options"] = [
            {"key": "aggression", "type": "number", "default": 1.0,
             "min": 0.5, "max": 2.0, "step": 0.1},
            {"key": "aimbot", "type": "toggle", "default": True},
        ]
        document = parse_text(pyla_text(header))
        # Declared defaults are present; the header parameter wins over the
        # option default of the same name.
        self.assertEqual(apply_playstyle_options(document),
                         {"aggression": 1.25, "aimbot": True})
        # A saved value equal to the default never overrides a parameter.
        self.assertEqual(
            apply_playstyle_options(document, saved={"aggression": 1.0}),
            {"aggression": 1.25, "aimbot": True})
        # A real saved change wins over the parameter; explicit options win
        # over everything; an unknown saved key is ignored.
        self.assertEqual(
            apply_playstyle_options(document,
                                    saved={"aggression": 1.5, "bogus": 9}),
            {"aggression": 1.5, "aimbot": True})
        self.assertEqual(
            apply_playstyle_options(document, {"aggression": 0.9},
                                    saved={"aggression": 1.5}),
            {"aggression": 0.9, "aimbot": True})

    def test_a_playstyle_body_reads_the_saved_value(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "spd.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(speed_text())
            document = parse_text(speed_text())
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                po.update_value(document, "speed", 6.0)
                song, _detector, bot = session.build("gem_grab", path,
                                                     use_saved=True)
                self.assertEqual(bot.options["speed"], 6.0)
                self.assertEqual(song.run(bot.api.globals()), (6.0, 0.0))
                # A bench or a plain build stays on the declared default.
                song2, _detector2, bot2 = session.build("gem_grab", path)
                self.assertEqual(bot2.options["speed"], 2.0)
                self.assertEqual(song2.run(bot2.api.globals()), (2.0, 0.0))


class RuntimeTest(unittest.TestCase):
    def test_build_bot_applies_declared_defaults_and_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "spd.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(speed_text())
            song = live.load(path)
            detector = SimDetector("gem_grab")
            bot = live.build_bot(song, detector, detector, live.Layout(),
                                 1280, 720)
            self.assertEqual(bot.options["speed"], 2.0)
            bot2 = live.build_bot(song, detector, detector, live.Layout(),
                                  1280, 720, saved={"speed": 7.0})
            self.assertEqual(bot2.options["speed"], 7.0)

    def test_build_session_reads_saved_only_when_asked(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("numpy is not installed")

        class Source:
            def grab(self):
                return np.zeros((360, 640, 3), dtype=np.uint8)

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "spd.pyla")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(speed_text())
            document = parse_text(speed_text())
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                po.update_value(document, "speed", 7.0)
                _song, _det, bot, _dev, size = live.build_session(
                    Source(), live.Layout(), path, shadow=True,
                    use_saved=True)
                self.assertEqual(size, (640, 360))
                self.assertEqual(bot.options["speed"], 7.0)
                _song2, _det2, bot2, _dev2, _size2 = live.build_session(
                    Source(), live.Layout(), path, shadow=True)
                self.assertEqual(bot2.options["speed"], 2.0)

    def test_use_playstyle_swaps_brain_options_and_dodge(self):
        with tempfile.TemporaryDirectory() as folder:
            first = os.path.join(folder, "first.pyla")
            second = os.path.join(folder, "second.pyla")
            with open(first, "w", encoding="utf-8") as handle:
                handle.write(speed_text("first", default=1.0))
            header = {
                "schema": "vanta.pyla",
                "schema_version": 1,
                "id": "second",
                "name": "Second",
                "description": "Second brain.",
                "author": "ezurinho",
                "date": "2026-12-22",
                "options": [
                    {"key": "speed", "type": "number", "default": 2.0,
                     "min": 0.0, "max": 10.0, "step": 0.5},
                ],
                "parameters": {"dodge": {"threat_priority": "closest"}},
            }
            with open(second, "w", encoding="utf-8") as handle:
                handle.write(speed_text("second", default=2.0,
                                        extra={"parameters": header["parameters"]}))
            song, _detector, bot = session.build("gem_grab", first)
            self.assertEqual(bot.playstyle.path, first)
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                po.update_value(parse_text(speed_text("second", default=2.0)),
                                "speed", 5.0)
                swapped = live.apply_brawler_style(bot, second)
            self.assertEqual(swapped.path, second)
            self.assertIs(bot.playstyle, swapped)
            self.assertEqual(bot.playstyle_file, second)
            self.assertEqual(bot.options["speed"], 5.0)
            self.assertIs(bot.api.options, bot.options)
            self.assertEqual(bot.api.pyla_version, "1.1")
            self.assertIs(bot.actions["projectile_config"],
                          bot.api.projectile_config)
            self.assertEqual(bot.dodge_report.config.threat_priority,
                             "closest")
            self.assertIs(bot.actions["dodge_reporter"], bot.dodge_report)
            self.assertEqual(bot.playstyle.run(bot.api.globals()), (5.0, 0.0))

    def test_apply_brawler_style_refuses_a_missing_file(self):
        song, _detector, bot = session.build(
            "gem_grab", resources.playstyle_path("universal.pyla"))
        before = bot.playstyle
        with self.assertRaises(ValueError):
            live.apply_brawler_style(bot, os.path.join(ROOT, "nope.pyla"))
        self.assertIs(bot.playstyle, before)

    def test_runner_asks_for_saved_options(self):
        seen = {}

        def fake_build(*args, **kwargs):
            seen.update(kwargs)
            raise RuntimeError("stop here")

        out = queue.Queue()
        runner = worker.Runner("bounty", "universal.pyla", out,
                               threading.Event(), record=False)
        with mock.patch.object(worker, "build", side_effect=fake_build):
            runner.run()
        self.assertIs(seen.get("use_saved"), True)

    def test_live_full_auto_switches_the_style_with_the_brawler(self):
        with open(os.path.join(ROOT, "vanta", "core", "live.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("brawler_styles.effective_playstyle", source)
        self.assertIn("apply_brawler_style(bot, wanted)", source)
        self.assertIn("bot.use_playstyle", source)

    def test_ui_session_uses_the_effective_style(self):
        with open(os.path.join(ROOT, "vanta", "ui", "ui_session.py"),
                  encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("brawler_styles.effective_playstyle", source)
        self.assertIn("self._run_style", source)


class BrawlerStylesTest(unittest.TestCase):
    def test_normalise_keeps_known_ids_and_plain_files(self):
        clean = brawler_styles.normalise({
            "Bull": "bush_camper.pyla",
            "piper": "../evil.pyla",
            "shelly": "sub/file.pyla",
            "nobody": "ball_hawk.pyla",
            "colt": "not-a-playstyle.txt",
            "brock": 7,
            "8bit": " universal.pyla ",
        })
        self.assertEqual(clean, {"bull": "bush_camper.pyla",
                                 "8bit": "universal.pyla"})
        self.assertEqual(brawler_styles.normalise(None), {})
        self.assertEqual(brawler_styles.normalise(["bull"]), {})

    def test_cycle_order_and_next_style(self):
        names = ["b.pyla", "a.pyla", "a.pyla", "x.txt"]
        self.assertEqual(brawler_styles.choices(names), ["", "a.pyla", "b.pyla"])
        self.assertEqual(brawler_styles.next_style({}, "bull", names), "a.pyla")
        self.assertEqual(
            brawler_styles.next_style({"bull": "a.pyla"}, "bull", names),
            "b.pyla")
        self.assertEqual(
            brawler_styles.next_style({"bull": "b.pyla"}, "bull", names), "")
        self.assertEqual(
            brawler_styles.next_style({"bull": "gone.pyla"}, "bull", names),
            "a.pyla")
        self.assertEqual(brawler_styles.next_style({}, "bull", []), "")
        self.assertEqual(brawler_styles.style_for({"bull": "a.pyla"}, "BULL"),
                         "a.pyla")
        self.assertEqual(brawler_styles.style_for(None, "bull"), "")

    def test_resolve_and_effective_playstyle(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("global.pyla", "own.pyla"):
                with open(os.path.join(folder, name), "w",
                          encoding="utf-8") as handle:
                    handle.write("movement = (0.0, 0.0)\n")
            dirs = [folder]
            self.assertEqual(
                brawler_styles.available_names(dirs),
                ["global.pyla", "own.pyla"])
            self.assertEqual(
                brawler_styles.resolve_style("own.pyla", dirs),
                os.path.join(folder, "own.pyla"))
            self.assertEqual(brawler_styles.resolve_style("gone.pyla", dirs), "")
            self.assertEqual(brawler_styles.resolve_style("../own.pyla", dirs),
                             "")
            global_path = os.path.join(folder, "global.pyla")
            self.assertEqual(
                brawler_styles.effective_playstyle(
                    {"bull": "own.pyla"}, "bull", global_path, dirs),
                os.path.join(folder, "own.pyla"))
            self.assertEqual(
                brawler_styles.effective_playstyle(
                    {"bull": "gone.pyla"}, "bull", global_path, dirs),
                global_path)
            self.assertEqual(
                brawler_styles.effective_playstyle(
                    {}, "bull", global_path, dirs), global_path)

    def test_settings_round_trip_and_cleaning(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                self.assertEqual(resources.SETTINGS_DEFAULTS["brawler_playstyles"],
                                 {})
                loaded = resources.load_settings()
                self.assertEqual(loaded["brawler_playstyles"], {})
                # The loaded default is a copy, not the shared constant.
                loaded["brawler_playstyles"]["bull"] = "x.pyla"
                self.assertEqual(
                    resources.SETTINGS_DEFAULTS["brawler_playstyles"], {})
                self.assertTrue(resources.save_settings(dict(
                    resources.SETTINGS_DEFAULTS,
                    brawler_playstyles={"bull": "bush_camper.pyla",
                                        "piper": "../evil.pyla",
                                        "nobody": "x.pyla"})))
                loaded = resources.load_settings()
                self.assertEqual(loaded["brawler_playstyles"],
                                 {"bull": "bush_camper.pyla"})
                with open(resources.config_path(), "w",
                          encoding="utf-8") as handle:
                    handle.write('{"brawler_playstyles": "bull"}')
                self.assertEqual(resources.load_settings()["brawler_playstyles"],
                                 {})


class _PageApp:
    def __init__(self, path):
        self.playstyle_file = path
        self.mode_id = "bounty"
        self.learning = None
        self.logs = []

    def t(self, key, **fmt):
        return i18n.tr("en", key, **fmt)

    def open_playstyles(self):
        pass

    def reload_playstyles(self):
        pass

    def import_playstyle(self):
        return None

    def set_playstyle(self, path):
        self.playstyle_file = path

    def _log(self, text, level="txt"):
        self.logs.append((text, level))


class OptionsPanelTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        self.root.withdraw()
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.env = mock.patch.dict(os.environ,
                                   {"LOCALAPPDATA": self.folder.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.path = os.path.join(self.folder.name, "demo.pyla")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(pyla_text())

    def tearDown(self):
        self.root.destroy()

    def _page(self, path=None):
        from vanta.ui.pages.playstyles import PlaystylesPage

        app = _PageApp(path or self.path)
        page = PlaystylesPage(self.root, app)
        page._show([{"path": path or self.path, "bundled": False,
                     "name": "Demo", "description": "d", "author": "e",
                     "date": "", "size": 10}])
        return page, app

    def test_options_panel_builds_rows_and_saves_each_kind(self):
        page, app = self._page()
        panel = page.options_panel
        self.assertTrue(panel.visible)
        self.assertEqual(panel.winfo_manager(), "grid")
        self.assertEqual(panel.file.cget("text"), "demo.pyla")
        self.assertEqual(list(panel.controls),
                         ["aimbot", "reach", "mode", "note"])
        self.assertFalse(panel.reset_btn._enabled)

        panel.controls["aimbot"]["control"]._click()
        self.assertEqual(po.load_store(), {"demo": {"aimbot": False}})
        self.assertTrue(panel.reset_btn._enabled)
        self.assertIn("option aimbot = off", app.logs[-1][0])

        panel.controls["reach"]["plus"].invoke()
        self.assertEqual(po.load_store()["demo"]["reach"], 4)
        self.assertEqual(panel.controls["reach"]["value"].cget("text"),
                         "4 tiles")
        for _ in range(8):
            panel.controls["reach"]["plus"].invoke()
        self.assertEqual(po.load_store()["demo"]["reach"], 8)
        panel.controls["reach"]["minus"].invoke()
        self.assertEqual(po.load_store()["demo"]["reach"], 7)

        panel.controls["mode"]["control"].invoke()
        self.assertEqual(po.load_store()["demo"]["mode"], "slow")
        self.assertEqual(panel.controls["mode"]["control"].text, "slow")

        panel._set("note", "bye")
        self.assertEqual(po.load_store()["demo"]["note"], "bye")
        self.assertEqual(panel.controls["note"]["control"].get(), "bye")

        panel.reset_btn.invoke()
        self.assertEqual(po.load_store(), {})
        self.assertIs(panel.controls["aimbot"]["control"].value, True)
        self.assertEqual(panel.controls["reach"]["value"].cget("text"),
                         "3 tiles")
        self.assertFalse(panel.reset_btn._enabled)
        self.assertIn("options reset", app.logs[-1][0])

    def test_options_panel_hides_without_options_or_file(self):
        plain = os.path.join(self.folder.name, "plain.pyla")
        with open(plain, "w", encoding="utf-8") as handle:
            handle.write("movement = (0.0, 0.0)\n")
        page, _app = self._page(plain)
        self.assertFalse(page.options_panel.visible)
        self.assertEqual(page.options_panel.winfo_manager(), "")

        missing = os.path.join(self.folder.name, "gone.pyla")
        page, _app = self._page(missing)
        self.assertFalse(page.options_panel.visible)
        self.assertEqual(page.options_panel.winfo_manager(), "")

    def test_a_failed_option_save_is_logged(self):
        page, app = self._page()
        panel = page.options_panel
        with mock.patch("vanta.core.playstyle_options.os.replace",
                        side_effect=OSError("disk full")):
            panel.controls["aimbot"]["control"]._click()
        self.assertEqual(app.logs[-1][1], "err")
        self.assertIn("could not save the option aimbot", app.logs[-1][0])


class BrawlerStyleUiTest(unittest.TestCase):
    def test_brawlers_page_cycles_the_brawler_style(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        try:
            tk.Tk().destroy()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        from vanta.ui import app as ui

        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": folder}):
                app = ui.App("bounty", persist=False, hidden=True,
                             language="en")
                try:
                    app.show_page("brawlers")
                    app.update()
                    page = app.pages["brawlers"]
                    pick = app.pick.id
                    self.assertEqual(page.style_btn.text,
                                     "playstyle: use global")
                    names = brawler_styles.available_names()
                    self.assertTrue(names)
                    chosen = app.cycle_brawler_style()
                    self.assertEqual(chosen, names[0])
                    self.assertEqual(
                        app.settings["brawler_playstyles"][pick], names[0])
                    self.assertEqual(page.style_btn.text,
                                     "playstyle: " + names[0])
                    self.assertEqual(app.session_card.playstyle.cget("text"),
                                     names[0])
                    self.assertEqual(
                        os.path.basename(app._effective_playstyle()), names[0])
                    for _ in range(len(names)):
                        app.cycle_brawler_style()
                    self.assertNotIn(pick, app.settings["brawler_playstyles"])
                    self.assertEqual(page.style_btn.text,
                                     "playstyle: use global")
                    self.assertTrue(app.set_brawler_style(
                        "bull", "bush_camper.pyla"))
                    self.assertEqual(
                        os.path.basename(app._effective_playstyle("bull")),
                        "bush_camper.pyla")
                    self.assertFalse(app.set_brawler_style(
                        "nobody", "bush_camper.pyla"))
                    self.assertTrue(app.set_brawler_style(
                        "bull", "../evil.pyla"))
                    self.assertNotIn("bull",
                                     app.settings["brawler_playstyles"])
                finally:
                    app.destroy()

    def test_the_new_copy_exists_in_three_languages(self):
        keys = (
            "playstyles.options.title", "playstyles.options.reset",
            "log.option_set", "log.option_reset", "log.option_failed",
            "log.brawler_style", "log.brawler_style_global",
            "log.style_override", "brawlers.style_global",
            "brawlers.style_set",
        )
        for key in keys:
            with self.subTest(key=key):
                row = i18n.STRINGS.get(key)
                self.assertIsNotNone(row, key)
                for code in i18n.LANGUAGES:
                    self.assertTrue(str(row.get(code) or "").strip(),
                                    "%s is missing %s" % (key, code))
        for code in i18n.LANGUAGES:
            text = i18n.tr(code, "log.option_set", name="reach", value="4")
            self.assertIn("reach", text)
            self.assertIn("4", text)
            self.assertNotIn("{", text)


if __name__ == "__main__":
    unittest.main()
