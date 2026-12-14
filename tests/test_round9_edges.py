"""Supervisor, update helper and gas-map paths that the gate missed."""

import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import api, supervisor, update_handoff
from vanta.core.geometry import Rect
from vanta.core.world import World


class SupervisorTest(unittest.TestCase):
    def test_manager_answers_are_cached_and_parsed(self):
        system = supervisor.System(manager="mumu", index=0)
        answers = [(0, json.dumps({"is_process_started": True, "adb_port": 7555})),
                   (0, json.dumps({"version": "6.8.15.0"}))]
        with mock.patch.object(supervisor, "_run", side_effect=answers) as run:
            self.assertTrue(system.mumu_state()["is_process_started"])
            self.assertEqual(system.mumu_info(), json.dumps(
                {"is_process_started": True, "adb_port": 7555}))
            self.assertEqual(system.mumu_version(), "6.8.15.0")
            self.assertEqual(system.mumu_version(), "6.8.15.0")
            self.assertEqual(system.mumu_state()["adb_port"], 7555)
        self.assertEqual(run.call_count, 2)

    def test_manager_answers_for_a_missing_or_bad_instance(self):
        system = supervisor.System()
        with mock.patch.object(supervisor, "_run", return_value=(1, "player index not found")):
            self.assertEqual(system.mumu_state(), {})
        system._state_cache = (0.0, None)
        with mock.patch.object(supervisor, "_run", return_value=(0, "not json")):
            self.assertIsNone(system.mumu_state())
        system._state_cache = (0.0, None)
        with mock.patch.object(supervisor, "_run", return_value=(1, "-200")):
            self.assertIsNone(system.mumu_state())
        system._version_cache = (0.0, None)
        with mock.patch.object(supervisor, "_run", return_value=(1, "")):
            self.assertIsNone(system.mumu_version())

    def test_device_state_and_connect(self):
        system = supervisor.System(serial="127.0.0.1:7555")
        with mock.patch.object(system, "_adb", return_value=(0, "device\n")):
            self.assertEqual(system.device_state(), "device")
        with mock.patch.object(system, "_adb", return_value=(1, "no device")):
            self.assertEqual(system.device_state(), "error")
        with mock.patch.object(system, "_adb", return_value=(0, "weird")):
            self.assertEqual(system.device_state(), "absent")
        with mock.patch.object(system, "device_state", return_value="device"):
            self.assertTrue(system.connect())
        with mock.patch.object(system, "device_state", side_effect=["offline", "device"]), \
                mock.patch.object(supervisor, "_run") as run:
            self.assertTrue(system.connect())
            run.assert_called_once()

    def test_game_start_and_emulator_control(self):
        system = supervisor.System()
        with mock.patch.object(system, "_adb", return_value=(0, "123")):
            self.assertEqual(system.game_pid(), 123)
        with mock.patch.object(system, "_adb", side_effect=[(0, ""), (0, "x 456 " + supervisor.PACKAGE)]):
            self.assertEqual(system.game_pid(), 456)
        with mock.patch.object(system, "_adb", side_effect=[(0, ""), (0, "")]):
            self.assertIsNone(system.game_pid())
        with mock.patch.object(system, "_adb", return_value=(0, "")):
            self.assertTrue(system.start_game())
        with mock.patch.object(supervisor, "_run", return_value=(0, "")):
            self.assertTrue(system.launch_emulator())
            self.assertTrue(system.shutdown_emulator())
        with mock.patch.object(supervisor, "_run", return_value=(0, "555.1, RTX")):
            self.assertEqual(system.driver(), "555.1, RTX")

    def test_wer_events_and_crashpad(self):
        system = supervisor.System()
        with mock.patch.object(supervisor, "_run", return_value=(0, json.dumps([{"id": 1000}]))):
            self.assertEqual(system.wer_events(5), [{"id": 1000}])
        with mock.patch.object(supervisor, "_run", return_value=(0, json.dumps({"id": 1}))):
            self.assertEqual(system.wer_events(), [{"id": 1}])
        with mock.patch.object(supervisor, "_run", return_value=(1, "bad")):
            self.assertEqual(system.wer_events(), [])
        with mock.patch.object(supervisor, "_run", return_value=(0, "{")):
            self.assertEqual(system.wer_events(), [])
        system._dump_dirs = ["one", "two"]
        self.assertEqual(system.crashpad_dirs(), ["one", "two"])
        system._dump_dirs = None
        # This host has real MuMu Sentry folders.  The test is about the
        # parser and the override, not about what is installed here.
        with mock.patch.object(supervisor.glob, "glob", return_value=[]):
            self.assertEqual(system.crashpad_dirs(), [])

    def test_dump_files_filter_and_targets(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("MuMuNxDevice.1.dmp", "other.2.dmp", "readme.txt"):
                open(os.path.join(folder, name), "w").close()
            open(os.path.join(folder, "MuMuNxDevice.exe"), "w").close()
            system = supervisor.System(dump_dirs=[folder])
            with tempfile.TemporaryDirectory() as empty:
                with mock.patch.dict(os.environ, {"LOCALAPPDATA": empty,
                                                  "TEMP": empty}):
                    with mock.patch.object(supervisor, "localdump_folder",
                                           return_value=empty):
                        found = system.dump_files(0.0, mumu_only=True)
                        self.assertEqual(len(found), 2)
                        self.assertTrue(found[0].endswith("MuMuNxDevice.1.dmp"))
                        self.assertEqual(len(system.dump_files(0.0)), 2)
            self.assertTrue(supervisor.is_mumu_dump("MuMuPlayer.1.dmp"))
            self.assertFalse(supervisor.is_mumu_dump("other.1.dmp"))
            self.assertEqual(len(supervisor.dump_targets(folder)), 1)
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(supervisor.dump_targets(folder),
                             ["MuMuNxDevice.exe", "MuMuNxMain.exe"])


class UpdateHandoffTest(unittest.TestCase):
    def test_parent_wait_and_log(self):
        self.assertTrue(update_handoff._parent_alive(os.getpid()))
        self.assertFalse(update_handoff._parent_alive(999999999))
        self.assertTrue(update_handoff.wait_for_parent(0))
        self.assertFalse(update_handoff.wait_for_parent(os.getpid(), timeout=0.05))
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(update_handoff, "update_dir", return_value=folder):
            update_handoff._log("one line")
            with open(os.path.join(folder, "apply.log"),
                      encoding="utf-8") as handle:
                self.assertIn("one line", handle.read())

    def test_launch_helper_without_and_with_a_staged_update(self):
        # A temp data folder keeps the refusal out of the user's apply.log.
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update",
                                  return_value=None):
            self.assertFalse(update_handoff.launch_helper(data_dir=data))
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update", return_value={"x": 1}), \
                mock.patch.object(update_handoff.subprocess, "Popen") as popen:
            self.assertTrue(update_handoff.launch_helper(relaunch=True,
                                                         data_dir=data))
            self.assertTrue(popen.call_args[0][0][-1] == "--relaunch")
        with tempfile.TemporaryDirectory() as data, \
                mock.patch.object(update_handoff, "pending_update", return_value={"x": 1}), \
                mock.patch.object(update_handoff.subprocess, "Popen", side_effect=OSError("no")):
            self.assertFalse(update_handoff.launch_helper(data_dir=data))

    def test_apply_after_parent_paths(self):
        with mock.patch.object(update_handoff, "wait_for_parent", return_value=False), \
                mock.patch.object(update_handoff, "_log") as write:
            self.assertEqual(update_handoff.apply_after_parent(1), 4)
            write.assert_called_once()
        with mock.patch.object(update_handoff, "wait_for_parent", return_value=True), \
                mock.patch("vanta.core.session_lock.active_session", return_value=object()), \
                mock.patch.object(update_handoff, "_log"):
            self.assertEqual(update_handoff.apply_after_parent(0), 4)
        with mock.patch.object(update_handoff, "wait_for_parent", return_value=True), \
                mock.patch("vanta.core.session_lock.active_session", return_value=None), \
                mock.patch.object(update_handoff, "apply_pending_update",
                                  side_effect=update_handoff.UpdateError("bad")), \
                mock.patch.object(update_handoff, "_log"):
            self.assertEqual(update_handoff.apply_after_parent(0), 4)
        with mock.patch.object(update_handoff, "wait_for_parent", return_value=True), \
                mock.patch("vanta.core.session_lock.active_session", return_value=None), \
                mock.patch.object(update_handoff, "apply_pending_update", return_value=None), \
                mock.patch.object(update_handoff, "_log"):
            self.assertEqual(update_handoff.apply_after_parent(0), 0)
        result = mock.Mock(version="9.9.9", target="/tmp/absent-vanta-target")
        with mock.patch.object(update_handoff, "wait_for_parent", return_value=True), \
                mock.patch("vanta.core.session_lock.active_session", return_value=None), \
                mock.patch.object(update_handoff, "apply_pending_update", return_value=result), \
                mock.patch.object(update_handoff, "_log"):
            self.assertEqual(update_handoff.apply_after_parent(0, relaunch=True), 4)


class ApiGeometryTest(unittest.TestCase):
    def info(self):
        return {"bull": {"safe_range": 210, "attack_range": 341, "super_range": 704}}

    def setup(self):
        world = World(width=1000, height=1000)
        world.player = Rect(400, 400, 600, 600)
        world.ball = (800.0, 800.0)
        actions = {"brawler": "bull"}
        return api.PlaystyleAPI(world, self.info(), actions), world

    def test_entity_positions_and_intercept(self):
        self.assertEqual(api.entity_pos(Rect(0, 0, 10, 10)), (5, 5))
        self.assertEqual(api.entity_pos((0, 0, 10, 10)), (5, 5))
        self.assertEqual(api._intercept((0, 0), (1, 1), (0, 0), 0), (1, 1))
        self.assertEqual(api._intercept((0, 0), (10, 0), (0, 0), 10), (10, 0))
        self.assertEqual(api._intercept((0, 0), (1, 0), (0, 0), 10, max_t=0.001), (1, 0))

    def test_ranges_and_map_points(self):
        play, world = self.setup()
        self.assertEqual([round(v, 3) for v in play._range("bull")], [3.5, 5.683, 11.733])
        play.pyla_version = "1.0"
        self.assertEqual(play._range("bull"), [210.0, 341.0, 704.0])
        self.assertEqual(play._range("eve"), [210.0, 341.0, 704.0])
        self.assertEqual(play._map_center(), (500.0, 500.0))
        world.field = type("Field", (), {"center": (10, 20)})()
        self.assertEqual(play._map_center(), (10.0, 20.0))
        world.field = type("Field", (), {"center": (10, 20),
            "open_point": staticmethod(lambda point: (1.0, 2.0))})()
        self.assertEqual(play._map_center(), (1.0, 2.0))

    def test_gas_info_and_escape(self):
        play, world = self.setup()
        self.assertEqual(play._gas_info(None)["in_gas"], False)
        world.gas = [Rect(0, 0, 200, 200), Rect(800, 800, 1000, 1000),
                     Rect(0, 800, 200, 1000), Rect(800, 0, 1000, 200)]
        info = play._gas_info((100, 100))
        self.assertTrue(info["in_gas"])
        self.assertIsNone(play._escape_gas())
        world.player = None
        self.assertIsNone(play._escape_gas())
        world.player = Rect(150, 150, 250, 250)
        step = play._escape_gas()
        self.assertGreater(step[0], 0.0, "the body leaves the corner towards the centre")
        self.assertGreater(step[1], 0.0)
        world.player = Rect(400, 400, 600, 600)
        self.assertEqual(play._escape_gas(), None)
        self.assertEqual(play._safe_cubes(), [])
        world.power_cubes = [Rect(10, 10, 20, 20)]
        self.assertEqual(play._safe_cubes(), [(15, 15)])

    def test_escape_uses_the_open_side(self):
        play, world = self.setup()
        world.gas = [Rect(450, 0, 550, 300)]
        world.player = Rect(480, 330, 520, 370)
        step = play._escape_gas()
        self.assertEqual(step[1], 75.0, "gas above: the step goes down")
        world.gas = [Rect(0, 0, 200, 1000), Rect(550, 0, 750, 1000),
                     Rect(0, 300, 1000, 400), Rect(0, 600, 1000, 700)]
        world.player = Rect(400, 480, 600, 520)
        step = play._escape_gas()
        self.assertEqual(step[0], -75.0)


if __name__ == "__main__":
    unittest.main()
