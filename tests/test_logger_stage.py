import os
import shutil
import tempfile
import unittest

from vanta.core.geometry import Rect
from vanta.core.logger import MatchLogger, read
from vanta.core.stage import Stage, StageManager
from vanta.core.world import World


class LoggerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_writes_and_reads_frames(self):
        w = World(width=1280, height=720)
        w.player = Rect(600, 600, 680, 680)
        w.ball = (900.0, 400.0)
        w.player_hp = 0.8
        path = None
        with MatchLogger(self.dir, "gem_grab", prefix="m") as log:
            for _ in range(3):
                log.frame(w, (12.5, -3.0), "gem_grab")
            path = log.path
        self.assertTrue(os.path.exists(path))
        frames = list(read(path))
        self.assertEqual(len(frames), 3)
        self.assertEqual(frames[0]["mode"], "gem_grab")
        self.assertEqual(frames[0]["ball"], [900.0, 400.0])
        self.assertEqual(frames[0]["move"], [12.5, -3.0])
        self.assertEqual(frames[0]["hp"], 0.8)

    def test_the_result_is_the_last_line_of_the_record(self):
        w = World(width=1280, height=720)
        with MatchLogger(self.dir, "gem_grab", prefix="m") as log:
            log.frame(w, (0.0, 0.0), "gem_grab")
            log.close({"mode": "gem_grab", "brawler": "darryl",
                       "result": "win", "goals": 2, "kills": 3,
                       "deaths": 1, "frames": 10, "failed": False,
                       "damage": 1200.0})
        records = list(read(log.path))
        self.assertTrue(records[-1].get("end"))
        self.assertEqual(records[-1]["result"], "win")
        self.assertEqual(records[-1]["brawler"], "darryl")
        self.assertEqual(records[-1]["kills"], 3)
        self.assertEqual(records[-1]["damage"], 1200.0)

    def test_torn_line_is_skipped(self):
        path = os.path.join(self.dir, "x.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('{"a": 1}\n')
            fh.write('{"a": 2\n')
            fh.write('{"a": 3}\n')
        self.assertEqual([f["a"] for f in read(path)], [1, 3])


class StageTest(unittest.TestCase):
    def test_match_when_the_player_is_visible(self):
        sm = StageManager()
        self.assertEqual(sm.observe(True), Stage.MATCH)
        self.assertIsNone(sm.command())

    def test_result_then_play_again(self):
        sm = StageManager()
        sm.observe(True)
        self.assertEqual(sm.observe(False, result_seen=True), Stage.RESULT)
        self.assertEqual(sm.command(), "play_again")

    def test_back_to_lobby_after_a_while(self):
        sm = StageManager(lobby_after=3, leave_after=3)
        sm.observe(True)
        for _ in range(3):
            stage = sm.observe(False)
        self.assertEqual(stage, Stage.LOBBY)
        self.assertEqual(sm.command(), "queue")

    def test_a_death_does_not_end_the_match(self):
        # 2.5 s at 60 fps with no player on screen: a respawn, not a lobby.
        sm = StageManager(lobby_after=30)
        sm.observe(True)
        for _ in range(150):
            stage = sm.observe(False)
        self.assertEqual(stage, Stage.MATCH)
        self.assertEqual(sm.observe(True), Stage.MATCH)
        self.assertIsNone(sm.command())

    def test_a_long_absence_still_returns_to_the_lobby(self):
        sm = StageManager(lobby_after=30)
        sm.observe(True)
        for _ in range(sm.leave_after - 1):
            self.assertEqual(sm.observe(False), Stage.MATCH)
        self.assertEqual(sm.observe(False), Stage.LOBBY)

    def test_single_missing_frame_is_not_a_lobby(self):
        sm = StageManager(lobby_after=10)
        sm.observe(True)
        self.assertEqual(sm.observe(False), Stage.MATCH)
        self.assertEqual(sm.observe(True), Stage.MATCH)

    def test_a_seen_lobby_wins_over_the_frame_counter(self):
        # At 1.4 fps the old leave_after was 3.5 minutes, so a lobby that was
        # on screen stayed "in a match".  The screen evidence must win.
        sm = StageManager(lobby_after=30, leave_after=300)
        sm.observe(True)
        for _ in range(5):
            self.assertEqual(sm.observe(False), Stage.MATCH)
        self.assertEqual(sm.observe(False, lobby_seen=True), Stage.LOBBY)
        self.assertEqual(sm.command(), "queue")

    def test_a_lobby_signal_does_not_beat_a_player_bar(self):
        sm = StageManager()
        self.assertEqual(sm.observe(True, lobby_seen=True), Stage.MATCH)

    def test_reset(self):
        sm = StageManager()
        sm.observe(True)
        sm.reset()
        self.assertEqual(sm.stage, Stage.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
