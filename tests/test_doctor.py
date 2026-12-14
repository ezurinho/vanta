from __future__ import annotations

import types
import unittest
from unittest import mock

from vanta.core.doctor import doctor_headline, doctor_rows, doctor_text, rows_for_app


class DoctorTest(unittest.TestCase):
    def test_every_line_is_present_with_saved_values(self):
        rows = doctor_rows(
            installed="0.5.39", latest="0.5.40",
            engine={"capture": (True, "engine.window", ()),
                    "device": (True, "device.ok", ())},
            last_error="capture timeout",
        )
        labels = [row["label"] for row in rows]
        self.assertEqual(labels, [
            "Installed version", "New release", "Account and browser",
            "Missing data", "Last error",
        ])
        self.assertEqual(rows[0]["value"], "0.5.39")
        self.assertIn("0.5.40", rows[1]["value"])
        self.assertIn("connected", rows[2]["value"])
        self.assertEqual(rows[4]["value"], "capture timeout")
        self.assertIn("Last error: capture timeout", doctor_text(rows))

    def test_missing_device_and_capture_say_what_to_do(self):
        rows = doctor_rows(installed="1", latest="1", engine={})
        self.assertFalse(rows[2]["ok"])
        self.assertIn("Start the emulator", rows[3]["value"])
        self.assertIn("Connect ADB", rows[3]["value"])
        self.assertTrue(rows[4]["ok"])  # no error is not a failure

    def test_update_error_is_the_last_error_and_missing_data(self):
        rows = doctor_rows(installed="1", latest="", update_error="network down",
                           engine={"capture": (True, "x", ()),
                                   "device": (True, "y", ())})
        self.assertIn("Could not check", rows[1]["value"])
        self.assertIn("network down", rows[3]["value"])
        self.assertIn("network down", rows[4]["value"])

    def test_a_complete_setup_has_no_missing_data(self):
        rows = doctor_rows(installed="1", latest="1",
                           engine={"capture": (True, "x", ()),
                                   "device": (True, "y", ())})
        self.assertTrue(rows[2]["ok"])
        self.assertEqual(rows[3]["value"], "Nothing. The app has the frame it needs.")
        self.assertEqual(rows[4]["value"], "None.")
        self.assertEqual(doctor_headline(rows),
                         "Setup ready. The five checks have what they need.")

    def test_the_headline_counts_blocked_checks_and_ignores_a_new_release(self):
        rows = doctor_rows(installed="1", latest="2", engine={})
        self.assertEqual(doctor_headline(rows),
                         "Action needed: 2 checks. Read the red lines below.")
        rows[4] = {"label": "Last error", "value": "capture timeout", "ok": False}
        self.assertEqual(doctor_headline(rows),
                         "Action needed: 3 checks. Read the red lines below.")
        rows[2] = {"label": "Account and browser", "value": "ok", "ok": True}
        rows[3] = {"label": "Missing data", "value": "ok", "ok": True}
        self.assertEqual(doctor_headline(rows),
                         "Action needed: 1 check. Read the red line below.")


class GoalRowTest(unittest.TestCase):
    def _app(self, snapshot):
        home = types.SimpleNamespace(
            goal=types.SimpleNamespace(snapshot=lambda: snapshot))
        return types.SimpleNamespace(updates=None, version="0.5.50",
                                     pages={"home": home})

    def test_the_setup_screen_names_the_goal_streak(self):
        with mock.patch("vanta.core.resources.engine_status", return_value={}):
            rows = rows_for_app(self._app(
                {"goal": 10, "days": 3, "known": True}))
        self.assertEqual(rows[-1]["label"], "Goal streak")
        self.assertEqual(rows[-1]["value"], "3 days at goal 10")
        self.assertEqual(len(rows), 6)

    def test_the_headline_counts_six_rows(self):
        rows = [{"label": "row", "value": "ok", "ok": True}
                for _index in range(6)]
        self.assertEqual(doctor_headline(rows),
                         "Setup ready. The six checks have what they need.")

    def test_an_unread_goal_is_not_zero(self):
        with mock.patch("vanta.core.resources.engine_status", return_value={}):
            rows = rows_for_app(self._app(
                {"goal": 10, "days": 0, "known": False}))
        self.assertEqual(rows[-1]["value"], "not read yet")

    def test_an_off_goal_says_off_and_a_single_day_is_singular(self):
        with mock.patch("vanta.core.resources.engine_status", return_value={}):
            rows = rows_for_app(self._app(
                {"goal": 0, "days": 0, "known": True}))
            self.assertEqual(rows[-1]["value"], "goal off")
            rows = rows_for_app(self._app(
                {"goal": 5, "days": 1, "known": True}))
            self.assertEqual(rows[-1]["value"], "1 day at goal 5")


if __name__ == "__main__":
    unittest.main()
