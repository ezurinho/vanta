"""0.9.2: panic key, session time limit and playstyle import.

* `panic` parses one global chord, registers it on Windows and writes the
  stop file the live engine already watches. The window stops the session
  from its tick, so the callback never touches Tk from the listener thread.
* `limit` stops a sitting after 30, 60, 120 or 240 minutes. The deadline is
  set when the sitting starts and kept across auto-next matches.
* `playstyle_import` checks a `.pyla` file with the engine's parser and
  copies it into the user folder under a free name.
"""
from __future__ import annotations

import gc
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import limit, panic, playstyle_import, resources
from vanta.ui import i18n

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def pyla_text(playstyle_id="imported_demo", name="Imported Demo"):
    header = {
        "schema": "vanta.pyla",
        "schema_version": 1,
        "id": playstyle_id,
        "name": name,
        "description": "A test playstyle.",
        "author": "ezurinho",
        "date": "2026-12-22",
        "pyla": "1.1",
    }
    return json.dumps(header, separators=(",", ":")) + "\n\nmovement = (0.0, 0.0)\n"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def console(app):
    return app.pages["logs"].text.get("1.0", "end-1c")


def _cancel(app, name):
    job = getattr(app, name, None)
    setattr(app, name, None)
    if job is not None:
        try:
            app.after_cancel(job)
        except Exception:
            pass


def tick_once(app):
    app._tick()
    _cancel(app, "_tick_job")


def poll_once(app):
    _cancel(app, "_poll_job")
    app.controller._poll()
    _cancel(app, "_poll_job")


class _FakeBackend:
    def __init__(self, register_ok=True):
        self.register_ok = register_ok
        self.registered = []
        self.unregistered = 0
        self.woken = 0
        self.fired = threading.Event()
        self._release = threading.Event()

    def register(self, mods, vk):
        self.registered.append((mods, vk))
        return self.register_ok

    def loop(self, on_hotkey):
        on_hotkey()
        self.fired.set()
        self._release.wait(1.0)

    def wake(self):
        self.woken += 1
        self._release.set()

    def unregister(self):
        self.unregistered += 1


class PanicParseTest(unittest.TestCase):
    def test_parse_reads_modifiers_and_keys(self):
        self.assertEqual(panic.parse("ctrl+alt+s"),
                         (panic.MOD_CONTROL | panic.MOD_ALT, ord("S")))
        self.assertEqual(panic.parse("F8"), (0, 0x77))
        self.assertEqual(panic.parse("control+shift+1"),
                         (panic.MOD_CONTROL | panic.MOD_SHIFT, ord("1")))
        self.assertEqual(panic.parse("win+space"),
                         (panic.MOD_WIN, 0x20))

    def test_a_bare_letter_or_named_key_is_refused(self):
        for bad in ("s", "5", "space", "ctrl+alt", "", None, 12,
                    "ctrl+alt+nope", "ctrl+alt+s+t", "ctrl++s"):
            with self.subTest(bad=bad):
                self.assertIsNone(panic.parse(bad))
                self.assertEqual(panic.normalise(bad), "")
                self.assertEqual(panic.label(bad), "")

    def test_normalise_and_label_are_canonical(self):
        self.assertEqual(panic.normalise(" Ctrl + Alt + S "), "ctrl+alt+s")
        self.assertEqual(panic.normalise("control+shift+p"), "ctrl+shift+p")
        self.assertEqual(panic.label("ctrl+alt+s"), "Ctrl+Alt+S")
        self.assertEqual(panic.label("f8"), "F8")
        self.assertEqual(panic.normalise(panic.PANIC_KEY), panic.PANIC_KEY)
        self.assertEqual(panic.label(panic.PANIC_KEY), "Ctrl+Alt+S")

    def test_write_stop_file_creates_the_file_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "vanta.stop")
            self.assertTrue(panic.write_stop_file(target))
            self.assertTrue(os.path.isfile(target))
            self.assertTrue(panic.clear_stop_file(target))
            self.assertFalse(os.path.exists(target))
            self.assertFalse(panic.clear_stop_file(target))
            self.assertFalse(panic.write_stop_file(
                os.path.join(folder, "missing", "vanta.stop")))


class RunUiTest(unittest.TestCase):
    def test_run_ui_starts_the_panic_key_for_a_real_launch(self):
        from vanta.ui import app as ui
        calls = []

        class FakeApp:
            def __init__(self, mode_id, hidden=False):
                calls.append(("init", mode_id, hidden))

            def start_panic_key(self):
                calls.append("panic")

            def mainloop(self):
                calls.append("mainloop")

        with mock.patch.object(ui, "App", FakeApp):
            self.assertEqual(ui.run_ui("bounty"), 0)
        self.assertEqual(calls, [("init", "bounty", False), "panic", "mainloop"])


class PanicListenerTest(unittest.TestCase):
    def test_start_registers_the_key_and_fires_the_callback(self):
        backend = _FakeBackend()
        calls = []
        listener = panic.PanicListener("ctrl+alt+s", lambda: calls.append(1),
                                       backend=backend)
        self.assertTrue(listener.start())
        self.assertTrue(backend.fired.wait(1.0))
        self.assertEqual(backend.registered,
                         [(panic.MOD_CONTROL | panic.MOD_ALT, ord("S"))])
        self.assertEqual(calls, [1])
        listener.stop()
        self.assertEqual(backend.unregistered, 1)
        self.assertEqual(backend.woken, 1)
        self.assertFalse(listener.running)

    def test_a_taken_key_reports_false_with_a_reason(self):
        backend = _FakeBackend(register_ok=False)
        listener = panic.PanicListener("ctrl+alt+s", lambda: None,
                                       backend=backend)
        self.assertFalse(listener.start())
        self.assertIn("another app", listener.error)
        self.assertEqual(backend.unregistered, 0)

    def test_no_backend_and_bad_key_never_raise(self):
        listener = panic.PanicListener("ctrl+alt+s", lambda: None,
                                       backend=None)
        self.assertFalse(listener.start())
        self.assertIn("not available", listener.error)
        backend = _FakeBackend()
        listener = panic.PanicListener("s", lambda: None, backend=backend)
        self.assertFalse(listener.start())
        self.assertEqual(backend.registered, [])


class LimitRuleTest(unittest.TestCase):
    def test_normalise_and_cycle(self):
        self.assertEqual(limit.LIMIT_STEPS, (0, 30, 60, 120, 240))
        self.assertEqual(limit.normalise_limit(60), 60)
        self.assertEqual(limit.normalise_limit("30"), 30)
        for bad in (45, -30, None, "many", True, 7):
            self.assertEqual(limit.normalise_limit(bad), 0, bad)
        self.assertEqual(limit.next_limit(0), 30)
        self.assertEqual(limit.next_limit(30), 60)
        self.assertEqual(limit.next_limit(60), 120)
        self.assertEqual(limit.next_limit(120), 240)
        self.assertEqual(limit.next_limit(240), 0)

    def test_state_counts_down_and_never_lies(self):
        off = limit.limit_state(99999, 0)
        self.assertFalse(off["reached"])
        self.assertEqual(off["remaining"], 0.0)
        early = limit.limit_state(1799, 30)
        self.assertFalse(early["reached"])
        self.assertAlmostEqual(early["remaining"], 1.0)
        self.assertAlmostEqual(early["ratio"], 1799 / 1800.0)
        reached = limit.limit_state(1800, 30)
        self.assertTrue(reached["reached"])
        self.assertEqual(reached["remaining"], 0.0)
        self.assertEqual(reached["ratio"], 1.0)
        damaged = limit.limit_state("bad", 60)
        self.assertFalse(damaged["reached"])
        self.assertEqual(damaged["elapsed"], 0.0)
        self.assertFalse(limit.limit_reached(0, 99999))
        self.assertTrue(limit.limit_reached(60, 3600))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_session_limit_defaults_off_and_round_trips(self):
        self.assertEqual(resources.SETTINGS_DEFAULTS["session_limit"], 0)
        self.assertEqual(resources.load_settings()["session_limit"], 0)
        resources.save_settings(dict(resources.SETTINGS_DEFAULTS,
                                     session_limit=120))
        self.assertEqual(resources.load_settings()["session_limit"], 120)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"session_limit": 45}')
        self.assertEqual(resources.load_settings()["session_limit"], 0)
        with open(resources.config_path(), "w", encoding="utf-8") as handle:
            handle.write('{"session_limit": "60"}')
        self.assertEqual(resources.load_settings()["session_limit"], 0)


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = os.path.join(self.tmp.name, "inbox")
        self.user = os.path.join(self.tmp.name, "user")
        os.makedirs(self.source)
        os.makedirs(self.user)

    def test_a_valid_file_is_copied_into_the_user_folder(self):
        path = write(os.path.join(self.source, "demo.pyla"), pyla_text())
        result = playstyle_import.import_playstyle(path, folder=self.user)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["name"], "Imported Demo")
        self.assertEqual(result["id"], "imported_demo")
        self.assertFalse(result["renamed"])
        self.assertEqual(os.path.dirname(result["path"]), self.user)
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertIn("Imported Demo", read(result["path"]))

    def test_a_taken_name_gets_a_number_and_never_overwrites(self):
        first = write(os.path.join(self.source, "demo.pyla"),
                      pyla_text("demo_one", "One"))
        second_dir = os.path.join(self.tmp.name, "inbox2")
        second = write(os.path.join(second_dir, "demo.pyla"),
                       pyla_text("demo_two", "Two"))
        one = playstyle_import.import_playstyle(first, folder=self.user)
        two = playstyle_import.import_playstyle(second, folder=self.user)
        self.assertTrue(one["ok"], one)
        self.assertTrue(two["ok"], two)
        self.assertTrue(two["renamed"])
        self.assertEqual(os.path.basename(two["path"]), "demo-2.pyla")
        self.assertEqual(os.path.basename(one["path"]), "demo.pyla")

    def test_a_bundled_name_never_shadows_the_bundled_file(self):
        path = write(os.path.join(self.source, "universal.pyla"),
                     pyla_text("my_universal", "My Universal"))
        result = playstyle_import.import_playstyle(path, folder=self.user)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["renamed"])
        self.assertEqual(os.path.basename(result["path"]), "universal-2.pyla")

    def test_a_used_id_is_refused_with_the_parser_sentence(self):
        path = write(os.path.join(self.source, "copy.pyla"),
                     pyla_text("universal", "Copy"))
        result = playstyle_import.import_playstyle(path, folder=self.user)
        self.assertFalse(result["ok"])
        self.assertIn("unique playstyle id", result["error"])
        self.assertEqual(os.listdir(self.user), [])

    def test_broken_wrong_and_missing_files_are_refused(self):
        broken = write(os.path.join(self.source, "broken.pyla"),
                       '{"schema": "vanta.pyla", "schema_version": 1}\n\nx = 1\n')
        result = playstyle_import.import_playstyle(broken, folder=self.user)
        self.assertFalse(result["ok"])
        self.assertIn("name", result["error"])
        wrong = write(os.path.join(self.source, "notes.txt"), "hello")
        result = playstyle_import.import_playstyle(wrong, folder=self.user)
        self.assertFalse(result["ok"])
        self.assertIn(".pyla", result["error"])
        result = playstyle_import.import_playstyle(
            os.path.join(self.source, "gone.pyla"), folder=self.user)
        self.assertFalse(result["ok"])
        self.assertIn("no file", result["error"])
        self.assertEqual(os.listdir(self.user), [])

    def test_a_file_already_in_the_user_folder_is_not_copied_again(self):
        path = write(os.path.join(self.user, "mine.pyla"),
                     pyla_text("mine", "Mine"))
        result = playstyle_import.import_playstyle(path, folder=self.user)
        self.assertFalse(result["ok"])
        self.assertIn("already in", result["error"])
        self.assertEqual(os.listdir(self.user), ["mine.pyla"])


class _FakeRunner:
    def __init__(self):
        self.last_progress = time.monotonic()

    def is_alive(self):
        return True


class _FakeListener:
    instances = []

    def __init__(self, key, callback, backend=None):
        self.key = key
        self.callback = callback
        self.error = ""
        self.started = False
        self.stopped = False
        _FakeListener.instances.append(self)

    def start(self):
        self.started = True
        return True

    def stop(self):
        self.stopped = True


class _FailingListener(_FakeListener):
    def start(self):
        self.started = True
        self.error = "key is used by another app"
        return False


class WindowTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        self.addCleanup(gc.collect)
        try:
            probe = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        probe.withdraw()
        probe.destroy()
        del probe
        gc.collect()
        from vanta.ui import app as ui
        self.ui = ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.stop_path = os.path.join(self.tmp.name, "vanta.stop")
        patcher = mock.patch.object(panic, "stop_file",
                                    return_value=self.stop_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        _FakeListener.instances = []

    def _app(self):
        app = self.ui.App("bounty", persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        return app

    def test_home_cycles_the_session_limit_and_shows_the_panic_key(self):
        app = self._app()
        home = app.pages["home"]
        home.jobs.stop()
        goal = home.goal
        self.assertEqual(goal.limit_btn.text, "limit off")
        self.assertEqual(goal.panic_key.text, "Ctrl+Alt+S")
        self.assertEqual(goal.panic_hint.cget("text"), "stop")
        goal.limit_btn.invoke()
        self.assertEqual(app.settings["session_limit"], 30)
        self.assertEqual(goal.limit_btn.text, "limit 30 min")
        for _ in range(4):
            goal.limit_btn.invoke()
        self.assertEqual(app.settings["session_limit"], 0)
        self.assertEqual(goal.limit_btn.text, "limit off")

    def test_the_panic_key_stops_a_running_session_from_the_tick(self):
        app = self._app()
        app.runner = _FakeRunner()
        app._panic_fired()
        self.assertTrue(app._panic_pending)
        self.assertTrue(os.path.isfile(self.stop_path))
        tick_once(app)
        self.assertFalse(app._panic_pending)
        self.assertTrue(app._stop_event.is_set())
        self.assertIn("panic key \u00b7 session stopped", console(app))
        self.assertFalse(os.path.exists(self.stop_path))
        app.runner = None
        app.controller._cancel_stop_poll()

    def test_the_panic_key_with_nothing_running_only_logs(self):
        app = self._app()
        app._panic_fired()
        tick_once(app)
        self.assertFalse(app._panic_pending)
        self.assertIn("panic key \u00b7 nothing running", console(app))

    def test_start_and_stop_panic_key_log_the_state(self):
        app = self._app()
        with mock.patch.object(panic, "PanicListener", _FakeListener):
            self.assertTrue(app.start_panic_key())
            self.assertIn("panic key on \u00b7 Ctrl+Alt+S stops from any window",
                          console(app))
            listener = app.panic_listener
            app.stop_panic_key()
            self.assertTrue(listener.stopped)
            self.assertIsNone(app.panic_listener)
        with mock.patch.object(panic, "PanicListener", _FailingListener):
            self.assertFalse(app.start_panic_key())
            self.assertIn("panic key off \u00b7 Ctrl+Alt+S", console(app))
            self.assertIn("another app", console(app))

    def test_the_limit_stops_the_sitting_and_logs_it(self):
        app = self._app()
        app.settings["session_limit"] = 30
        app.runner = _FakeRunner()
        app.controller._limit_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._limit_at)
        self.assertTrue(app._stop_event.is_set())
        self.assertIn("session limit reached \u00b7 30 min \u00b7 session stopped",
                      console(app))
        app.runner = None
        app.controller._cancel_stop_poll()

    def test_the_limit_cancels_a_waiting_next_match(self):
        app = self._app()
        app.settings["session_limit"] = 60
        app.controller._auto_job = app.after(60000, lambda: None)
        app.controller._limit_at = time.monotonic() - 1.0
        poll_once(app)
        self.assertIsNone(app.controller._auto_job)
        self.assertIsNone(app.controller._limit_at)
        self.assertIn("session limit reached \u00b7 60 min", console(app))

    def test_an_off_limit_never_stops_a_sitting(self):
        app = self._app()
        app.settings["session_limit"] = 0
        app.runner = _FakeRunner()
        app.controller._limit_at = time.monotonic() - 1.0
        self.assertFalse(app.controller._limit_stop())
        self.assertFalse(app._stop_event.is_set())
        self.assertNotIn("session limit", console(app))
        app.runner = None

    def test_a_sitting_sets_the_deadline_and_stop_clears_it(self):
        app = self._app()
        app.set_recording(False)
        app.settings["session_limit"] = 30
        app.start()
        self.assertIsNotNone(app.controller._limit_at)
        self.assertGreater(app.controller._limit_at, time.monotonic())
        app.stop()
        self.assertIsNone(app.controller._limit_at)
        deadline = time.monotonic() + 3.0
        while app.runner is not None and time.monotonic() < deadline:
            app.update()
            time.sleep(0.01)

    def test_import_playstyle_uses_the_dialog_and_logs(self):
        app = self._app()
        source = write(os.path.join(self.tmp.name, "inbox", "demo.pyla"),
                       pyla_text())
        with mock.patch("tkinter.filedialog.askopenfilename",
                        return_value=source):
            result = app.import_playstyle()
        self.assertTrue(result["ok"], result)
        self.assertIn("playstyle imported \u00b7 demo.pyla", console(app))
        self.assertTrue(os.path.isfile(result["path"]))
        with mock.patch("tkinter.filedialog.askopenfilename", return_value=""):
            self.assertIsNone(app.import_playstyle())
        broken = write(os.path.join(self.tmp.name, "inbox", "bad.pyla"),
                       '{"schema": "vanta.pyla", "schema_version": 1}\n\nx = 1\n')
        with mock.patch("tkinter.filedialog.askopenfilename",
                        return_value=broken):
            result = app.import_playstyle()
        self.assertFalse(result["ok"])
        self.assertIn("could not import the playstyle", console(app))

    def test_the_playstyles_page_has_the_import_button(self):
        app = self._app()
        app.show_page("playstyles")
        app.update()
        page = app.pages["playstyles"]
        labels = [child.text for child in page.header.right.winfo_children()
                  if hasattr(child, "text")]
        self.assertIn("import", labels)


class CopyTest(unittest.TestCase):
    def test_the_new_copy_exists_in_three_languages(self):
        keys = (
            "home.limit.off", "home.limit.set", "home.panic.hint",
            "playstyles.import", "playstyles.import.title",
            "playstyles.import.filter", "log.limit_stop", "log.panic_stop",
            "log.panic_idle", "log.panic_on", "log.panic_off",
            "log.playstyle_imported", "log.playstyle_import_failed",
        )
        for key in keys:
            with self.subTest(key=key):
                row = i18n.STRINGS.get(key)
                self.assertIsNotNone(row, key)
                for code in i18n.LANGUAGES:
                    self.assertTrue(str(row.get(code) or "").strip(),
                                    "%s is missing %s" % (key, code))
        self.assertEqual(i18n.tr("en", "home.limit.set", minutes=60),
                         "limit 60 min")
        self.assertIn("60", i18n.tr("en", "log.limit_stop", minutes=60))
        self.assertIn("Ctrl+Alt+S",
                      i18n.tr("en", "log.panic_on", chord="Ctrl+Alt+S"))
        self.assertIn("demo.pyla",
                      i18n.tr("en", "log.playstyle_imported", name="demo.pyla"))
        for code in i18n.LANGUAGES:
            text = i18n.tr(code, "log.limit_stop", minutes=30)
            self.assertIn("30", text)
            self.assertNotIn("{", text)


if __name__ == "__main__":
    unittest.main()
