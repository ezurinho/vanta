from __future__ import annotations

import unittest

from vanta.core.doctor import doctor_headline, doctor_rows, doctor_text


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


if __name__ == "__main__":
    unittest.main()
