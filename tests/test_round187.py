"""Real MuMu detection, guide in app, and the full-auto chore plan (0.5.87)."""
import os
import tempfile
import unittest
from unittest import mock

from vanta.core import fullauto_plan as fp
from vanta.core import live, resources, setup


class AdbChoiceTest(unittest.TestCase):
    def _specs(self, root):
        mumu = os.path.join(root, "mumu", "adb.exe")
        ld = os.path.join(root, "ld", "adb.exe")
        for path in (mumu, ld):
            os.makedirs(os.path.dirname(path))
            open(path, "wb").close()
        return [setup.Emulator("mumu", "MuMu Player", (mumu,),
                               processes=("MuMuNxMain.exe",)),
                setup.Emulator("ldplayer", "LDPlayer", (ld,),
                               processes=("dnplayer.exe",))]

    def test_running_emulator_adb_beats_a_system_adb(self):
        with tempfile.TemporaryDirectory() as root:
            specs = self._specs(root)
            chosen, key = setup.choose_adb(
                env={}, exists=os.path.isfile, which=lambda name: "C:/scrcpy/adb.exe",
                specs=specs, running={"mumunxmain.exe"})
        self.assertEqual(chosen, specs[0].adb_paths[0])
        self.assertEqual(key, "mumu")

    def test_system_adb_is_used_when_no_emulator_runs(self):
        with tempfile.TemporaryDirectory() as root:
            specs = self._specs(root)
            chosen, key = setup.choose_adb(
                env={}, exists=os.path.isfile, which=lambda name: "C:/scrcpy/adb.exe",
                specs=specs, running=set())
        self.assertEqual(chosen, "C:/scrcpy/adb.exe")
        self.assertEqual(key, "path")

    def test_running_emulator_label(self):
        specs = [setup.Emulator("mumu", "MuMu Player", ("x",),
                                processes=("MuMuNxMain.exe",))]
        self.assertEqual(setup.running_emulator(specs=specs,
                                                running={"MuMuNxMain.exe"}),
                         "MuMu Player")
        self.assertIsNone(setup.running_emulator(specs=specs, running=set()))


class ProbeTest(unittest.TestCase):
    def setUp(self):
        live.reset_device_status()

    def tearDown(self):
        live.reset_device_status()

    def test_mumu_running_without_a_device_says_waiting_not_missing(self):
        tools = mock.Mock(adb="C:/MuMu/adb.exe", serial=None)
        with mock.patch("vanta.core.live.find_tools", return_value=tools), \
                mock.patch("vanta.core.setup.discover", return_value=[]), \
                mock.patch("vanta.core.setup.running_emulator",
                           return_value="MuMu Player"):
            live._probe_device()
        value = live._DEVICE_STATUS["value"]
        self.assertEqual(value, (False, "device.waiting", ("MuMu Player",)))

    def test_no_emulator_and_no_device_is_none(self):
        tools = mock.Mock(adb="C:/MuMu/adb.exe", serial=None)
        with mock.patch("vanta.core.live.find_tools", return_value=tools), \
                mock.patch("vanta.core.setup.discover", return_value=[]), \
                mock.patch("vanta.core.setup.running_emulator",
                           return_value=None):
            live._probe_device()
        self.assertEqual(live._DEVICE_STATUS["value"],
                         (False, "device.none", ()))

    def test_discovery_picks_the_real_serial_and_size(self):
        info = setup.DeviceInfo(serial="127.0.0.1:16384", state="device",
                                source="mumu", adb="C:/MuMu/adb.exe",
                                width=1920, height=1080, dpi=240)
        tools = mock.Mock(adb="C:/MuMu/adb.exe", serial=None)
        with mock.patch("vanta.core.live.find_tools", return_value=tools), \
                mock.patch("vanta.core.setup.discover", return_value=[info]), \
                mock.patch("vanta.core.live._adb_game_pid", return_value=False):
            live._probe_device()
        self.assertEqual(live._DEVICE_STATUS["value"],
                         (True, "device.closed", ("127.0.0.1:16384",)))
        self.assertEqual(live.device_size(), (1920, 1080))

    def test_stale_serial_with_the_emulator_up_is_waiting(self):
        adb = mock.Mock()
        adb.state.return_value = "error"
        adb.connect.return_value = False
        tools = mock.Mock(adb="C:/MuMu/adb.exe", serial="127.0.0.1:16384")
        with mock.patch("vanta.core.live.find_tools", return_value=tools), \
                mock.patch("vanta.core.live.Adb", return_value=adb), \
                mock.patch("vanta.core.setup.running_emulator",
                           return_value="MuMu Player 12"):
            live._probe_device()
        self.assertEqual(live._DEVICE_STATUS["value"],
                         (False, "device.waiting", ("MuMu Player 12",)))

    def test_engine_status_carries_the_resolution_row(self):
        with mock.patch("vanta.core.live.device_status",
                        return_value=(True, "device.closed",
                                      ("127.0.0.1:16384",))), \
                mock.patch("vanta.core.live.find_tools",
                           return_value=mock.Mock(adb="adb.exe")), \
                mock.patch("vanta.core.live.device_size",
                           return_value=(1280, 720)):
            status = resources.engine_status()
        self.assertEqual(status["resolution"], (True, "resolution.read",
                                                (1280, 720, "guide")))


class FullAutoPlanTest(unittest.TestCase):
    def test_rewards_boxes_quests_then_play_and_repeat(self):
        plan = fp.FullAutoPlan(brawler="shelly", mode="gem_grab")
        actions = []
        for screen in ("rewards", "rewards", "boxes", "boxes", "quests",
                       "quests", "lobby", "match", "result", "lobby"):
            step = plan.observe(screen)
            actions.append(step.action)
        self.assertEqual(actions, ["claim", "claim", "open_box", "open_box",
                                   "quest_claim", "quest_claim",
                                   "play", "play", "play_again", "play"])
        self.assertEqual(plan.matches, 1)
        self.assertFalse(plan.done)

    def test_bounded_chores_and_unknown_screen_stops(self):
        plan = fp.FullAutoPlan()
        plan.observe("rewards")
        plan.observe("rewards")
        self.assertEqual(plan.observe("rewards").action, "back")
        self.assertEqual(plan.observe("weird").action, "back")
        self.assertEqual(plan.observe("weird").action, "back")
        last = plan.observe("weird")
        self.assertEqual(last.action, "done")
        self.assertTrue(plan.done)
        self.assertEqual(plan.observe("lobby").action, "done")

    def test_match_limit_end(self):
        plan = fp.FullAutoPlan(max_matches=1)
        plan.observe("match")
        self.assertEqual(plan.observe("result").action, "done")
        self.assertIn("limit", plan.reason)

    def test_pick_brawler_taps_the_tile(self):
        plan = fp.FullAutoPlan(brawler="shelly")
        step = plan.observe("brawler_select")
        self.assertEqual(step.action, "brawler")
        self.assertEqual(step.point, fp.POINTS["brawler"])


if __name__ == "__main__":
    unittest.main()
