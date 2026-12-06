"""Tests for the session supervisor: death detection, relaunch and evidence."""
import json
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import supervisor as sup


class FakeSystem:
    """The machine, scripted. No emulator, no ADB, no waiting."""

    def __init__(self):
        self.emulator = True
        self.android = True
        self.device = "device"
        self.game = 1234
        self.clock = 1000.0
        self.calls = []
        self.connect_results = []
        self.dumps = []
        self.dump_delay = 0
        self.adb_error = False
        self.launch_ok = True
        self.start_works = True
        self.driver_calls = 0
        self.adb = "adb"
        self.serial = "127.0.0.1:16384"

    def now(self):
        return self.clock

    def sleep(self, seconds):
        self.clock += max(0.0, seconds)

    def emulator_pids(self):
        return [42] if self.emulator else []

    def mumu_state(self):
        return {"is_process_started": self.emulator,
                "is_android_started": self.android}

    def mumu_info(self):
        return '{"is_process_started": true, "android_version": "15.0"}'

    def device_state(self):
        if self.adb_error:
            return "error"
        return self.device if self.emulator else "absent"

    def restart_adb(self):
        self.calls.append("restart-adb")
        self.adb_error = False
        self.device = "device"

    def connect(self):
        self.calls.append("connect")
        if self.connect_results:
            ok = self.connect_results.pop(0)
        else:
            ok = False
        if ok:
            self.device = "device"
        return ok

    def game_pid(self):
        return self.game if self.device == "device" else None

    def start_game(self):
        self.calls.append("start-game")
        if self.start_works:
            self.game = 1234
        return True

    def launch_emulator(self):
        self.calls.append("launch")
        if not self.launch_ok:
            return False
        self.emulator = True
        self.android = True
        self.device = "device"
        self.game = None
        return True

    def shutdown_emulator(self):
        self.calls.append("shutdown")
        self.emulator = False
        self.android = False
        self.device = "absent"
        self.game = None
        return True

    def driver(self):
        self.driver_calls += 1
        return "621.40 (NVIDIA GeForce RTX 4060 Ti)"

    def mumu_version(self):
        return "6.8.15.0"

    def adb_state(self):
        return "device" if self.device == "device" else "unknown"

    def wer_events(self, minutes=30):
        return [{"id": 1000, "source": "Application Error",
                 "text": "Faulting module: nvoglv64.dll"}]

    def dump_files(self, since, mumu_only=False):
        if self.dump_delay:
            self.dump_delay -= 1
            return []
        return list(self.dumps)


class SupervisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.system = FakeSystem()
        self.supervisor = sup.Supervisor(system=self.system,
                                         crashes_dir=self.tmp.name, interval=1)

    def bundles(self):
        if not os.path.isdir(self.tmp.name):
            return []
        return [name for name in os.listdir(self.tmp.name)
                if os.path.isdir(os.path.join(self.tmp.name, name))]

    def test_healthy_session_does_nothing(self):
        self.supervisor.step()
        self.assertEqual(self.system.calls, [])
        self.assertEqual(self.bundles(), [])

    def test_status_does_not_shell_out_for_the_driver(self):
        self.supervisor.status()
        self.assertEqual(self.system.driver_calls, 0)

    def test_emulator_death_is_evidence_then_relaunch(self):
        self.supervisor.step()                     # _last is now healthy
        self.system.emulator = False
        self.system.android = False
        self.system.device = "absent"
        self.system.game = None
        actions = self.supervisor.step()
        self.assertIn("launch-emulator", actions)
        self.assertIn("launch", self.system.calls)
        self.assertTrue(self.system.emulator)
        bundles = self.bundles()
        self.assertEqual(len(bundles), 1)
        self.assertIn("emulator-exit", bundles[0])
        with open(os.path.join(self.tmp.name, bundles[0], "crash.json"),
                  encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["reason"], "emulator-exit")
        self.assertIn("621.40", data["driver"])
        self.assertIn("android_version", data["mumu"])
        self.assertEqual(data["wer"][0]["source"], "Application Error")

    def test_one_pass_launches_and_starts_the_game(self):
        self.system.emulator = False
        self.system.android = False
        self.system.device = "absent"
        self.system.game = None
        actions = self.supervisor.step()
        self.assertEqual(actions, ["launch-emulator", "start-game"])
        self.assertIsNotNone(self.system.game)
        self.assertIn("start-game", self.system.calls)

    def test_a_supervisor_started_after_the_crash_still_records_it(self):
        self.supervisor.step()                     # healthy, state persisted
        after = FakeSystem()
        after.emulator = False
        after.android = False
        after.device = "absent"
        after.game = None
        second = sup.Supervisor(system=after, crashes_dir=self.tmp.name)
        actions = second.step()
        self.assertIn("launch-emulator", actions)
        self.assertTrue(any("emulator-exit" in name for name in self.bundles()))
        with open(os.path.join(self.tmp.name, "state.json"), encoding="utf-8") as handle:
            self.assertTrue(json.load(handle)["emulator"])

    def test_stale_state_is_not_a_crash(self):
        path = os.path.join(self.tmp.name, "state.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"emulator": True, "android": True, "device": "device",
                       "game": 1, "at": 0.0}, handle)
        self.system.emulator = False
        self.system.android = False
        self.system.game = None
        actions = self.supervisor.step()
        self.assertIn("launch-emulator", actions)
        self.assertEqual([name for name in self.bundles() if "emulator-exit" in name],
                         [])

    def test_dump_on_disk_is_copied_into_the_bundle(self):
        dump = os.path.join(self.tmp.name, "MuMuNxDevice.1234.dmp")
        with open(dump, "wb") as handle:
            handle.write(b"MDMP" + b"\x00" * 32)
        self.system.dumps = [dump]
        path = self.supervisor.bundle("emulator-exit")
        self.assertIsNotNone(path)
        self.assertTrue(os.path.exists(os.path.join(path, "MuMuNxDevice.1234.dmp")))
        with open(os.path.join(path, "crash.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertTrue(data["dumps"][0]["copied"])

    def test_bundle_waits_for_a_dump_that_arrives_late(self):
        dump = os.path.join(self.tmp.name, "MuMuNxDevice.late.dmp")
        with open(dump, "wb") as handle:
            handle.write(b"MDMP" + b"\x00" * 16)
        self.supervisor.step()
        self.system.emulator = False
        self.system.android = False
        self.system.device = "absent"
        self.system.game = None
        self.system.dumps = [dump]
        self.system.dump_delay = 3          # Windows writes it after the exit
        self.supervisor.step()
        bundle = [name for name in self.bundles() if "emulator-exit" in name][0]
        self.assertTrue(os.path.exists(
            os.path.join(self.tmp.name, bundle, "MuMuNxDevice.late.dmp")))

    def test_dead_game_starts_the_game_only(self):
        self.supervisor.step()
        self.system.game = None
        actions = self.supervisor.step()
        self.assertEqual(actions, ["start-game"])
        self.assertNotIn("launch", self.system.calls)
        self.assertEqual(self.bundles(), [])       # a dead app is not a crash

    def test_game_that_never_starts_has_its_own_budget(self):
        self.supervisor.game_limit = 1
        self.supervisor.step()
        self.system.game = None
        self.supervisor.step()                     # one start, allowed
        self.system.game = None
        actions = self.supervisor.step()           # second: budget spent
        self.assertEqual(actions, [])
        self.assertEqual(self.supervisor._fatal, "game")
        self.assertTrue(any("game-unstartable" in name for name in self.bundles()))

    def test_offline_device_reconnects_before_restarting(self):
        self.supervisor.step()
        self.system.device = "offline"
        self.system.game = None
        self.system.connect_results = [False, True]
        actions = self.supervisor.step()
        self.assertIn("repair-adb", actions)
        self.assertNotIn("launch", self.system.calls)
        self.assertEqual(self.bundles(), [])

    def test_broken_adb_restarts_the_server_not_the_emulator(self):
        self.supervisor.step()
        self.system.adb_error = True
        self.system.device = "absent"
        self.system.game = None
        actions = self.supervisor.step()
        self.assertEqual(actions, ["repair-adb", "start-game"])
        self.assertIn("restart-adb", self.system.calls)
        self.assertNotIn("shutdown", self.system.calls)

    def test_unreachable_device_keeps_a_live_emulator(self):
        self.supervisor.step()
        self.system.device = "offline"
        self.system.game = None
        self.system.connect_results = [False, False, False]
        actions = self.supervisor.step()
        self.assertIn("adb-unreachable", actions)
        self.assertNotIn("launch", self.system.calls)
        self.assertNotIn("shutdown", self.system.calls)
        self.assertTrue(self.system.emulator)       # MuMu is still up
        self.assertNotIn("start-game", actions)      # no second match
        self.assertTrue(any("adb-unreachable" in name for name in self.bundles()))

    def test_an_adb_outage_is_one_bundle_until_it_recovers(self):
        self.supervisor.step()
        self.system.device = "offline"
        self.system.game = None
        self.system.connect_results = [False] * 16
        self.supervisor.step()
        self.supervisor.step()          # the clock moved, adb still down
        bundles = [name for name in self.bundles() if "adb-unreachable" in name]
        self.assertEqual(len(bundles), 1)
        self.system.connect_results = [True]
        self.supervisor.step()          # adb is back: the failure is over
        self.system.device = "offline"
        self.system.game = None
        self.system.connect_results = [False] * 16
        self.supervisor.step()          # a new outage is a new bundle
        bundles = [name for name in self.bundles() if "adb-unreachable" in name]
        self.assertEqual(len(bundles), 2)

    def test_restart_budget_stops_a_loop(self):
        self.supervisor.limit = 1
        self.supervisor.step()
        self.system.emulator = False
        self.system.android = False
        self.system.game = None
        self.supervisor.step()                     # first relaunch, allowed
        self.system.emulator = False
        self.system.android = False
        self.system.game = None
        actions = self.supervisor.step()           # second death: budget spent
        self.assertNotIn("launch-emulator", actions)
        self.assertEqual(self.supervisor._fatal, "emulator")
        self.assertTrue(any("budget-exhausted" in name for name in self.bundles()))

    def test_dry_run_never_launches_and_writes_nothing(self):
        self.supervisor.dry_run = True
        self.supervisor.step()
        self.system.emulator = False
        self.system.android = False
        self.system.game = None
        self.supervisor.step()
        self.assertNotIn("launch", self.system.calls)
        self.assertNotIn("shutdown", self.system.calls)
        self.assertEqual(self.bundles(), [])

    def test_status_reports_game_only_through_an_online_device(self):
        status = self.supervisor.status()
        self.assertTrue(status.emulator)
        self.assertEqual(status.game, 1234)
        self.system.device = "offline"
        self.assertIsNone(self.supervisor.status().game)

    def test_dumps_from_other_apps_are_never_evidence(self):
        self.assertFalse(sup.is_mumu_dump("Discord.exe.14408.dmp"))
        self.assertTrue(sup.is_mumu_dump("MuMuNxDevice.exe.16884.dmp"))

    def test_crashpad_uuid_dumps_are_accepted_by_their_folder(self):
        crashpad = os.path.join(self.tmp.name, "crashpad")
        os.makedirs(crashpad)
        dump = os.path.join(crashpad, "89dcc946-ee98-40d3-b795-9e38622cde49.dmp")
        with open(dump, "wb") as handle:
            handle.write(b"MDMP" + b"\x00" * 16)
        system = sup.System(dump_dirs=[crashpad])
        found = system.dump_files(0, mumu_only=True)
        self.assertIn(dump, found)
        self.assertFalse(any("Discord" in path for path in found))

    def test_bundles_are_pruned_to_the_newest(self):
        for index in range(22):
            path = os.path.join(self.tmp.name, "crash-%02d" % index)
            os.makedirs(path)
            os.utime(path, (1000 + index, 1000 + index))
        self.supervisor._prune_bundles(keep=20)
        left = sorted(name for name in os.listdir(self.tmp.name)
                      if name.startswith("crash-"))
        self.assertEqual(len(left), 20)
        self.assertIn("crash-21", left)
        self.assertNotIn("crash-00", left)

    def test_missing_instance_is_an_answer_not_a_fallback(self):
        replies = [(4294967096, '{"errcode": -200, "errmsg": "player index not found"}')]
        with mock.patch.object(sup, "_run", side_effect=replies):
            self.assertEqual(sup.System(index=1).mumu_state(), {})
        with mock.patch.object(sup, "_run", side_effect=[(0, "player index not found")]):
            self.assertEqual(sup.System(index=1).mumu_state(), {})

    def test_device_state_comes_from_the_manager(self):
        with mock.patch.object(sup, "_run", return_value=(0, "warning\ndevice\n")):
            self.assertEqual(sup.System().device_state(), "device")
        with mock.patch.object(sup, "_run", return_value=(0, "")):
            self.assertEqual(sup.System().device_state(), "absent")

    def test_serial_must_match_exactly(self):
        system = sup.System(serial="127.0.0.1:1")
        with mock.patch.object(sup, "_run",
                               return_value=(0, "127.0.0.1:16384\tdevice\n")):
            self.assertEqual(system.device_state(), "absent")

    def test_start_game_fails_when_no_process_appears(self):
        self.system.game = None
        self.system.start_works = False
        self.assertFalse(self.supervisor._start_game())

    def test_mumu_version_comes_from_the_manager(self):
        with mock.patch.object(sup, "_run",
                               return_value=(0, '{"version": "6.8.15.0"}')):
            self.assertEqual(sup.System().mumu_version(), "6.8.15.0")

    def test_instance_index_reaches_the_manager(self):
        with mock.patch.object(sup, "_run", return_value=(0, "")) as run:
            sup.System(index=2).launch_emulator()
        self.assertIn("2", run.call_args[0][0])

    def test_once_exit_code_reports_a_failed_repair(self):
        self.system.emulator = False
        self.system.android = False
        self.system.game = None
        self.system.launch_ok = False
        code = sup.main(["--once", "--crashes", self.tmp.name], system=self.system)
        self.assertEqual(code, 1)

    def test_once_exit_code_is_zero_on_a_healthy_session(self):
        code = sup.main(["--once", "--crashes", self.tmp.name], system=self.system)
        self.assertEqual(code, 0)

    def test_game_pid_falls_back_to_ps_when_pidof_is_restricted(self):
        system = sup.System()
        replies = [(1, ""), (0, "u0_a123 4321 501 1234 com.supercell.brawlstars")]
        with mock.patch.object(sup, "_run", side_effect=replies):
            self.assertEqual(system.game_pid(), 4321)

    def test_dump_policy_names_installed_executables_only(self):
        root = os.path.join(self.tmp.name, "MuMuPlayer")
        os.makedirs(os.path.join(root, "nx_main"))
        os.makedirs(os.path.join(root, "nx_device", "15.0", "shell"))
        for path in (os.path.join(root, "nx_main", "MuMuNxMain.exe"),
                     os.path.join(root, "nx_device", "15.0", "shell",
                                  "MuMuNxDevice.exe"),
                     os.path.join(root, "nx_main", "adb.exe")):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("")
        self.assertEqual(sup.dump_targets(root),
                         ["MuMuNxDevice.exe", "MuMuNxMain.exe"])

    def test_status_is_json_ready(self):
        # --check must be machine-readable.
        self.assertIn("emulator", sup.Status(True, True, "device", 1).as_dict())


if __name__ == "__main__":
    unittest.main()
