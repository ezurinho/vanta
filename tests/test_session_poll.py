"""The session lane wakes often while a runner is alive and rarely when idle."""

import queue
import unittest

from vanta.core.polling import POLL_ACTIVE_MS, POLL_IDLE_MS, poll_delay
from vanta.ui.ui_session import SessionController


class SessionPollTest(unittest.TestCase):
    def test_idle_and_active_delays(self):
        self.assertEqual(POLL_IDLE_MS, 200)
        self.assertEqual(POLL_ACTIVE_MS, 50)
        self.assertEqual(poll_delay(None), 200)
        self.assertEqual(poll_delay(object()), 50)

    def test_poll_uses_the_idle_lane(self):
        delays = []

        class App:
            events = queue.Queue()
            runner = None

            def after(self, delay, callback):
                delays.append(delay)
                return 1

        SessionController(App())._poll()
        self.assertEqual(delays, [200])

    def test_poll_uses_the_active_lane(self):
        delays = []

        class App:
            events = queue.Queue()
            runner = object()

            def after(self, delay, callback):
                delays.append(delay)
                return 1

        SessionController(App())._poll()
        self.assertEqual(delays, [50])


if __name__ == "__main__":
    unittest.main()
