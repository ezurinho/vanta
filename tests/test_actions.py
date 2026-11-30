import unittest

from brawl_wraith.actions import ActionQueue


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class QueueTest(unittest.TestCase):
    def test_one_attack_per_window(self):
        clock = Clock()
        q = ActionQueue(clock=clock)
        for _ in range(10):
            q.request("attack")
        self.assertEqual(len(q.flush()), 1)
        self.assertEqual(len(q.flush()), 0, "nothing left after a flush")

        clock.t = 0.2
        q.request("attack")
        self.assertEqual(len(q.flush()), 0, "0.5 s has not passed")

        clock.t = 0.51
        q.request("attack")
        self.assertEqual(len(q.flush()), 1)

    def test_abilities_have_their_own_cooldown(self):
        clock = Clock()
        q = ActionQueue(clock=clock)
        q.request("attack")
        q.request("super")
        self.assertEqual(len(q.flush()), 2)
        clock.t = 0.6
        q.request("attack")
        q.request("super")
        out = q.flush()
        self.assertEqual([a.kind for a in out], ["attack"], "super needs 1.2 s")

    def test_only_one_action_per_kind_per_flush(self):
        clock = Clock()
        q = ActionQueue(clock=clock)
        q.request("attack")
        q.request("attack")
        q.request("attack")
        self.assertEqual(len(q.flush()), 1)

    def test_payload_survives(self):
        q = ActionQueue(clock=Clock())
        q.request("super", x=12.0, y=-3.0)
        out = q.flush()
        self.assertEqual(out[0].payload, {"x": 12.0, "y": -3.0})

    def test_reset_clears_everything(self):
        clock = Clock()
        q = ActionQueue(clock=clock)
        q.request("attack")
        q.flush()
        q.reset()
        clock.t = 0.01
        q.request("attack")
        self.assertEqual(len(q.flush()), 1)


if __name__ == "__main__":
    unittest.main()
