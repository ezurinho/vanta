"""Full-auto chores wired into the live farm cycle (0.5.88)."""
import os
import tempfile
import unittest

from vanta.core import fullauto_plan as fp
from vanta.core.farm import FarmCycle
from vanta.core.fullauto import MenuActions, MenuLayout, Screen, ScreenObservation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeVision:
    def read(self, frame, bars=None):
        return ScreenObservation(Screen.UNKNOWN)


class FakeActions:
    def __init__(self):
        self.calls = []

    def _call(self, name, ok=True):
        self.calls.append(name)
        return ok

    def play(self):
        return self._call("play")

    def tap_at(self, point):
        return self._call("tap_at:%.2f,%.2f" % (point[0], point[1]))

    def back_to_lobby(self):
        return self._call("back_to_lobby")

    def back_hard(self):
        return self._call("back_hard")

    def nudge(self, in_match=False):
        return self._call("nudge")

    def __getattr__(self, name):
        def missing(*args, **kwargs):
            return self._call(name)
        return missing


class FakeOCR:
    last_reason = None
    last_error = None

    def read_lobby(self, frame):
        return None

    def read_result_delta(self, frame):
        return None


def offer(signals=None):
    return ScreenObservation(Screen.OFFER, 1.0, False, dict(signals or {}))


class PlanOfferTest(unittest.TestCase):
    def test_offer_claims_once_then_leaves(self):
        plan = fp.FullAutoPlan(max_chores=1)
        first = plan.observe_live("offer")
        self.assertEqual(first.action, "claim")
        self.assertEqual(first.point, fp.POINTS["claim"])
        self.assertIn(fp.OFFER, plan.history)
        second = plan.observe_live("offer")
        self.assertEqual(second.action, "back")

    def test_live_screen_mapping(self):
        self.assertEqual(fp.live_screen("offer"), fp.OFFER)
        self.assertEqual(fp.live_screen(Screen.LOBBY), fp.LOBBY)
        self.assertEqual(fp.live_screen(Screen.RESULT), fp.RESULT)
        for quiet in ("loading", "matchmaking", "countdown", "disconnect",
                      "exit_dialog", "event_select", "unknown"):
            self.assertIsNone(fp.live_screen(quiet))
            self.assertIsNone(fp.live_screen(Screen(quiet)))

    def test_quiet_screens_never_touch(self):
        plan = fp.FullAutoPlan()
        for quiet in ("loading", "matchmaking", "countdown", "disconnect"):
            self.assertIsNone(plan.observe_live(quiet))
        self.assertEqual(plan.unknown, 0)
        self.assertEqual(plan.history, [])

    def test_lobby_match_result_walk_counts_a_match(self):
        plan = fp.FullAutoPlan(brawler="shelly")
        self.assertEqual(plan.observe_live("lobby").action, "play")
        self.assertEqual(plan.observe_live("match").action, "play")
        self.assertEqual(plan.observe_live("result").action, "play_again")
        self.assertEqual(plan.matches, 1)
        self.assertIn("1 match(es)", plan.summary())


class CycleChoresTest(unittest.TestCase):
    def make(self, chores):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        actions = FakeActions()
        auto = FarmCycle(actions, brawlers=("shank",), vision=FakeVision(),
                         root=self.tmp.name, clock=lambda: 0.0,
                         mode="auto", chores=chores)
        auto.ocr = FakeOCR()
        return auto, actions

    def test_offer_taps_claim_when_chores_is_on(self):
        auto, actions = self.make(True)
        auto.observe(None, now=0.0, observation=offer())
        self.assertIn("tap_at:0.82,0.90", actions.calls)
        self.assertNotIn("back_to_lobby", actions.calls)
        self.assertEqual(auto.last_action, "chores_claim")
        events = [row for row in auto.events if row.get("event") == "chores"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["action"], "claim")

    def test_offer_leaves_after_the_one_claim(self):
        auto, actions = self.make(True)
        auto.observe(None, now=0.0, observation=offer())
        auto.observe(None, now=1.0, observation=ScreenObservation(Screen.LOBBY))
        auto.observe(None, now=2.0, observation=offer())
        self.assertIn("back_to_lobby", actions.calls)

    def test_offer_keeps_the_old_back_when_chores_is_off(self):
        auto, actions = self.make(False)
        auto.observe(None, now=0.0, observation=offer())
        self.assertNotIn("tap_at:0.82,0.90", actions.calls)
        self.assertIn("back_to_lobby", actions.calls)

    def test_claim_tap_follows_the_tap_guard_and_can_fail_soft(self):
        auto, actions = self.make(True)
        actions.tap_at = lambda point: False
        auto.observe(None, now=0.0, observation=offer())
        self.assertEqual(auto.last_action, "chores_claim")
        self.assertFalse(auto._last_action_ok)
        self.assertIsNone(auto._awaiting)
        self.assertFalse(auto.done)

    def test_live_route_builds_the_cycle_with_chores(self):
        text = open(os.path.join(ROOT, "vanta", "core", "live.py"),
                    encoding="utf-8").read()
        self.assertIn("chores=True)", text)
        text = open(os.path.join(ROOT, "vanta", "core", "farm.py"),
                    encoding="utf-8").read()
        self.assertIn("def _chore_offer", text)
        self.assertIn("def _note_chores", text)


class ListenPortsTest(unittest.TestCase):
    class Conn:
        def __init__(self, port, status="LISTEN"):
            self.laddr = type("A", (), {"port": port})()
            self.status = status

    class Proc:
        def __init__(self, name, ports):
            self.info = {"name": name}
            self._ports = ports

        def net_connections(self, kind="tcp"):
            return [ListenPortsTest.Conn(p) for p in self._ports]

    def test_only_the_emulator_process_ports(self):
        from vanta.core import setup
        procs = [self.Proc("MuMuPlayer.exe", [16384, 16416]),
                 self.Proc("chrome.exe", [9222]),
                 self.Proc("MuMuNxDevice.exe", [16384, 17000])]
        self.assertEqual(setup.listen_ports_of(("MuMuPlayer.exe", "MuMuNxDevice.exe"),
                                              processes=procs),
                         [16384, 16416, 17000])

    def test_empty_names_is_empty(self):
        from vanta.core import setup
        self.assertEqual(setup.listen_ports_of((), processes=[]), [])

    def test_no_psutil_is_not_an_error(self):
        from vanta.core import setup
        self.assertEqual(setup.listen_ports_of(("MuMuPlayer.exe",), processes=[]), [])


class TapAtTest(unittest.TestCase):
    class Device:
        def __init__(self):
            self.taps = []

        def tap_normalized(self, x, y):
            self.taps.append((x, y))

    def test_tap_at_clamps_to_the_safe_interior(self):
        device = self.Device()
        actions = MenuActions(device, MenuLayout(), 1280, 720)
        self.assertTrue(actions.tap_at((0.82, 0.90)))
        self.assertTrue(actions.tap_at((-3, 99)))
        self.assertTrue(actions.tap_at((0.5, 0.5)))
        self.assertEqual(device.taps, [(0.82, 0.90), (0.04, 0.94),
                                       (0.5, 0.5)])

    def test_tap_at_refuses_a_bad_point(self):
        actions = MenuActions(self.Device(), MenuLayout(), 1280, 720)
        self.assertFalse(actions.tap_at(("x", "y")))
        self.assertIn("bad point", actions.last_error)


if __name__ == "__main__":
    unittest.main()
