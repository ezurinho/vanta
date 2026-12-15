import os
import sys
import tempfile
import unittest
from unittest import mock

from vanta.harness import doctor


class DoctorTest(unittest.TestCase):
    def test_missing_playstyle_and_logs_say_what_is_needed(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.38",
                    "latest": "0.1.38",
                    "playstyle": False,
                    "chart": True,
                    "logs": 0,
                }
            )
        )
        self.assertEqual(rows["Installed"], "0.1.38")
        self.assertEqual(rows["Latest release"], "0.1.38 - up to date")
        self.assertIn("releases/tag/v0.1.38", rows["Release page"])
        self.assertEqual(rows["Pyla file"], "Missing - pyla_ball_hawk.pyla")
        self.assertEqual(rows["Match log"], "None - capture one")
        self.assertIn("pyla_ball_hawk.pyla", rows["Data needed"])
        self.assertEqual(rows["Last error"], "None recorded")

    def test_newer_release_found_files_and_last_error(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.38",
                    "latest": "0.1.39",
                    "playstyle": True,
                    "chart": True,
                    "logs": 2,
                    "last_error": "zip has no pyla_ball_hawk.pyla",
                }
            )
        )
        self.assertEqual(rows["Latest release"], "0.1.39 - update available")
        self.assertEqual(rows["Pyla file"], "Found")
        self.assertEqual(rows["Match log"], "2 found")
        self.assertEqual(
            rows["Data needed"], "Nothing. The harness can check and replay a match."
        )
        self.assertIn("zip has no", rows["Last error"])

    def test_python_and_log_folder_have_clear_causes(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.42",
                    "latest": "",
                    "playstyle": True,
                    "chart": True,
                    "logs": 0,
                    "python": "3.9.18",
                    "python_ok": False,
                    "log_dir": "C:/logs",
                    "log_dir_found": True,
                }
            )
        )
        self.assertEqual(rows["Python"], "3.9.18 - needs 3.10 or newer")
        self.assertEqual(rows["Setup"], "Fix one item")
        self.assertIn("Python 3.10", rows["Data needed"])
        self.assertEqual(rows["Log folder"], "Found - C:/logs")

    def test_a_missing_chart_is_named_before_a_missing_log(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.42",
                    "playstyle": True,
                    "chart": False,
                    "logs": 0,
                    "python": "3.12.0",
                    "python_ok": True,
                }
            )
        )
        self.assertIn("playstyle_chart.py", rows["Data needed"])
        self.assertEqual(rows["Python"], "3.12.0 - OK")
        self.assertEqual(rows["Setup"], "Fix one item")

    def test_a_log_folder_that_is_not_found_says_what_to_set(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.42",
                    "playstyle": True,
                    "chart": True,
                    "logs": 0,
                    "python": "3.12.0",
                    "python_ok": True,
                    "log_dir": "C:/missing",
                    "log_dir_found": False,
                }
            )
        )
        self.assertEqual(rows["Log folder"], "Not found - C:/missing")
        self.assertIn("PYLA_MATCH_LOGS", rows["Data needed"])
        self.assertNotIn("Capture one", rows["Data needed"])

    def test_a_ready_setup_has_one_clear_status(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.42",
                    "latest": "0.1.42",
                    "playstyle": True,
                    "chart": True,
                    "logs": 2,
                    "python": "3.12.0",
                    "python_ok": True,
                    "log_dir": "logs",
                    "log_dir_found": True,
                }
            )
        )
        self.assertEqual(rows["Setup"], "Ready")
        self.assertEqual(
            rows["Data needed"], "Nothing. The harness can check and replay a match."
        )

    def test_the_packaged_harness_has_the_chart_inside_the_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "frozen", True, create=True):
                facts = doctor.local_facts(root=tmp, log_dir=tmp)
        self.assertTrue(facts["chart"])

    def test_the_chart_ships_inside_the_package(self):
        # The chart module moved into vanta.harness: it is always importable,
        # so the setup check never reports it missing.
        with tempfile.TemporaryDirectory() as tmp:
            facts = doctor.local_facts(root=tmp, log_dir=tmp)
        self.assertTrue(facts["chart"])

    def test_a_plain_jsonl_log_counts_because_the_replay_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "plain.jsonl"), "w", encoding="utf-8").close()
            open(os.path.join(tmp, "gzip.jsonl.gz"), "w", encoding="utf-8").close()
            facts = doctor.local_facts(root=os.getcwd(), log_dir=tmp)
        self.assertEqual(facts["logs"], 2)

    def test_no_logs_is_the_next_missing_item_after_the_playstyle(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.38",
                    "latest": "",
                    "playstyle": True,
                    "chart": True,
                    "logs": 0,
                }
            )
        )
        self.assertEqual(rows["Latest release"], "Not checked")
        self.assertIn("Capture one", rows["Data needed"])

    def test_the_report_row_names_the_recent_form(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.48", "latest": "0.1.48", "playstyle": True,
            "chart": True, "report": True, "logs": 1,
            "python": "3.12.0", "python_ok": True,
        }))
        self.assertEqual(rows["Report"], "Ready - recent form")

    def test_an_old_chart_module_names_the_report_fix(self):
        rows = dict(doctor.doctor_report({
            "version": "0.1.48", "latest": "", "playstyle": True,
            "chart": True, "report": False, "logs": 0,
            "python": "3.12.0", "python_ok": True,
        }))
        self.assertEqual(rows["Report"], "Missing - recent form")
        self.assertIn("recent-form report", rows["Data needed"])

if __name__ == "__main__":
    unittest.main()

class WhatsNewTest(unittest.TestCase):
    def test_release_body_becomes_two_short_bullets(self):
        body = (
            "## Changes\n"
            "Some prose.\n"
            "- Add the [update strip](https://example.com) with a short changelog.\n"
            "* Keep the **paper** warning first.\n"
            "- A third bullet that must not appear.\n"
        )
        self.assertEqual(
            doctor.release_notes(body),
            [
                "Add the update strip with a short changelog.",
                "Keep the paper warning first.",
            ],
        )
        long = doctor.release_notes("- " + "x" * 200)
        self.assertEqual(len(long), 1)
        self.assertTrue(long[0].endswith("\u2026"))
        self.assertEqual(len(long[0]), doctor.NOTE_WIDTH)

    def test_local_changelog_is_the_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "CHANGELOG.md")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "# Changelog\n\n## 0.1.51\n\n- First change.\n- Second change.\n- Third.\n\n"
                    "## 0.1.50\n\n- Old change.\n"
                )
            self.assertEqual(
                doctor.changelog_notes("0.1.51", path),
                ["First change.", "Second change."],
            )
            self.assertEqual(doctor.changelog_notes("9.9.9", path), [])

    def test_the_update_rows_carry_the_notes(self):
        rows = dict(
            doctor.update_rows(
                "0.1.51",
                {
                    "tag": "0.1.52",
                    "url": "https://example.test/v0.1.52",
                    "state": "known",
                    "source": "network",
                    "notes": ["Add the update strip.", "Keep the paper warning first."],
                },
            )
        )
        self.assertEqual(
            rows["What's new"],
            "Add the update strip. · Keep the paper warning first.",
        )

    def test_the_doctor_report_shows_whats_new(self):
        rows = dict(
            doctor.doctor_report(
                {
                    "version": "0.1.51",
                    "latest": "0.1.52",
                    "latest_state": "known",
                    "notes": ["Add the update strip."],
                    "playstyle": True,
                    "chart": True,
                    "logs": 1,
                }
            )
        )
        self.assertEqual(rows["What's new"], "Add the update strip.")
