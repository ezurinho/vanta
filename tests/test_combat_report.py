"""The per-match combat report: counts, not impressions."""
import json
import os
import tempfile
import unittest

from vanta.core.combat_report import CombatReportConfig, CombatReporter


def frame(reporter, now=0.0, index=0, threats=0):
    reporter.begin_frame(now, index)
    reporter.observe_threats(threats)


class EmptyReportTest(unittest.TestCase):
    def test_an_empty_match_has_zeroes_and_no_division_error(self):
        reporter = CombatReporter()
        summary = reporter.summary()
        for name in ("frames", "decisions", "dodges_clear", "dodges_blocked",
                     "dodges_late", "supers_fired", "supers_wasted",
                     "targets_seen", "deaths", "avoidable_deaths"):
            self.assertEqual(summary[name], 0, name)
        self.assertEqual(summary["dodge_good_rate"], 0.0)
        self.assertEqual(summary["mean_threats"], 0.0)
        self.assertEqual(summary["max_threats"], 0)


class DodgeTest(unittest.TestCase):
    def test_a_hp_drop_after_a_clear_dodge_is_an_impact(self):
        reporter = CombatReporter()
        frame(reporter, now=0.0, threats=1)
        reporter.observe_hp(1.0)
        reporter.record_dodge((1.0, 0.0), cleared=True)
        frame(reporter, now=0.2, index=1, threats=0)
        reporter.observe_hp(0.8)

        summary = reporter.summary()
        self.assertEqual(summary["dodges_clear"], 1)
        self.assertEqual(summary["dodges_impact"], 1)
        self.assertEqual(summary["dodges_clear_impact"], 1)
        self.assertEqual(summary["dodge_impact_rate"], 1.0)
        self.assertEqual(summary["dodge_clear_impact_rate"], 1.0)

    def test_an_impact_after_a_blocked_step_is_not_a_clear_impact(self):
        reporter = CombatReporter()
        frame(reporter, now=0.0, threats=1)
        reporter.observe_hp(1.0)
        reporter.record_dodge((0.0, 0.0), cleared=False, blocked=True)
        frame(reporter, now=0.2, index=1, threats=0)
        reporter.observe_hp(0.8)

        summary = reporter.summary()
        self.assertEqual(summary["dodges_impact"], 1)
        self.assertEqual(summary["dodges_clear_impact"], 0)

    def test_a_cleared_step_is_a_good_dodge(self):
        reporter = CombatReporter()
        frame(reporter, threats=1)
        reporter.record_dodge((1.0, 0.0), cleared=True)

        summary = reporter.summary()
        self.assertEqual(summary["decisions"], 1)
        self.assertEqual(summary["dodges_clear"], 1)
        self.assertEqual(summary["dodge_good_rate"], 1.0)

    def test_a_late_dodge_is_bad_and_kept_apart(self):
        reporter = CombatReporter()
        frame(reporter, threats=1)
        reporter.record_dodge(None, cleared=False, late=True)

        summary = reporter.summary()
        self.assertEqual(summary["dodges_late"], 1)
        self.assertEqual(summary["dodges_blocked"], 0)
        self.assertEqual(summary["dodge_good_rate"], 0.0)

    def test_a_blocked_step_and_no_safe_step_are_both_bad(self):
        reporter = CombatReporter()
        frame(reporter, threats=1)
        reporter.record_dodge((0.0, 0.0), cleared=False, blocked=True)
        reporter.record_dodge(None, cleared=False)

        summary = reporter.summary()
        self.assertEqual(summary["decisions"], 2)
        self.assertEqual(summary["dodges_blocked"], 2)
        self.assertEqual(summary["dodges_clear"], 0)

    def test_a_good_and_a_bad_dodge_make_a_rate(self):
        reporter = CombatReporter()
        frame(reporter, threats=1)
        reporter.record_dodge((1.0, 0.0), cleared=True)
        reporter.record_dodge(None, cleared=False, blocked=True)
        self.assertEqual(reporter.summary()["dodge_good_rate"], 0.5)


class SuperTest(unittest.TestCase):
    def test_a_super_below_the_threshold_is_wasted(self):
        reporter = CombatReporter(CombatReportConfig(super_min_chance=0.6))
        reporter.record_target("enemy-1", 0.8)
        frame(reporter)
        reporter.record_super(True, 0.4, era="enemy-1")

        summary = reporter.summary()
        self.assertEqual(summary["supers_ready_frames"], 1)
        self.assertEqual(summary["supers_fired"], 1)
        self.assertEqual(summary["supers_wasted"], 1)

    def test_a_super_at_the_threshold_is_not_wasted(self):
        reporter = CombatReporter(CombatReportConfig(super_min_chance=0.6))
        reporter.record_target("enemy-1", 0.8)
        frame(reporter)
        reporter.record_super(True, 0.6, era="enemy-1")

        summary = reporter.summary()
        self.assertEqual(summary["supers_fired"], 1)
        self.assertEqual(summary["supers_wasted"], 0)

    def test_a_super_without_a_target_is_wasted(self):
        reporter = CombatReporter()
        frame(reporter)
        reporter.record_super(True, 0.95, era=None)
        self.assertEqual(reporter.summary()["supers_wasted"], 1)

    def test_a_held_super_counts_its_frame_but_not_a_shot(self):
        reporter = CombatReporter()
        frame(reporter)
        reporter.record_super(False, 0.2, era="enemy-1")
        summary = reporter.summary()
        self.assertEqual(summary["supers_ready_frames"], 1)
        self.assertEqual(summary["supers_fired"], 0)
        self.assertEqual(summary["supers_wasted"], 0)


class DeathTest(unittest.TestCase):
    def test_a_death_with_an_uncleared_threat_is_avoidable(self):
        reporter = CombatReporter(CombatReportConfig(grace_ms=800.0))
        reporter.begin_frame(1.0, 1)
        reporter.observe_threats(1)
        reporter.record_dodge(None, cleared=False, blocked=True)
        reporter.observe_hp(0.5)
        reporter.begin_frame(1.2, 2)
        reporter.observe_hp(0.0)

        summary = reporter.summary()
        self.assertEqual(summary["deaths"], 1)
        self.assertEqual(summary["avoidable_deaths"], 1)

    def test_a_death_with_a_cleared_dodge_is_not_avoidable(self):
        reporter = CombatReporter()
        reporter.begin_frame(1.0, 1)
        reporter.observe_threats(1)
        reporter.record_dodge((1.0, 0.0), cleared=True)
        reporter.observe_hp(0.5)
        reporter.begin_frame(1.1, 2)
        reporter.observe_hp(0.0)

        summary = reporter.summary()
        self.assertEqual(summary["deaths"], 1)
        self.assertEqual(summary["avoidable_deaths"], 0)

    def test_a_death_without_a_recent_threat_is_not_avoidable(self):
        reporter = CombatReporter(CombatReportConfig(grace_ms=500.0))
        reporter.begin_frame(1.0, 1)
        reporter.observe_threats(1)
        reporter.observe_hp(0.5)
        reporter.begin_frame(3.0, 2)
        reporter.observe_hp(0.0)

        summary = reporter.summary()
        self.assertEqual(summary["deaths"], 1)
        self.assertEqual(summary["avoidable_deaths"], 0)

    def test_an_unknown_hp_reading_resets_the_baseline(self):
        reporter = CombatReporter()
        reporter.begin_frame(1.0, 1)
        reporter.observe_hp(0.5)
        reporter.observe_hp(None)
        reporter.begin_frame(1.1, 2)
        reporter.observe_hp(0.0)
        self.assertEqual(reporter.summary()["deaths"], 0)


class ThreatCountTest(unittest.TestCase):
    def test_threats_report_a_mean_and_a_max(self):
        reporter = CombatReporter()
        for index, count in enumerate((0, 2, 4)):
            reporter.begin_frame(index, index)
            reporter.observe_threats(count)
        summary = reporter.summary()
        self.assertEqual(summary["frames"], 3)
        self.assertEqual(summary["max_threats"], 4)
        self.assertEqual(summary["mean_threats"], 2.0)

    def test_targets_seen_counts_distinct_ids(self):
        reporter = CombatReporter()
        reporter.begin_frame(0.0, 0)
        reporter.record_target("a", 0.9)
        reporter.record_target("a", 0.8)
        reporter.record_target("b", 0.7)
        self.assertEqual(reporter.summary()["targets_seen"], 2)


class WriteTest(unittest.TestCase):
    def test_the_report_is_valid_json_with_the_counts(self):
        reporter = CombatReporter()
        reporter.begin_frame(0.5, 0)
        reporter.observe_threats(1)
        reporter.record_dodge((1.0, 0.0), cleared=True)
        reporter.observe_hp(0.9)
        reporter.finish(0.5)

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "match.json")
            written = reporter.write(path)
            self.assertEqual(written, path)
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)

        self.assertEqual(data["version"], 1)
        self.assertEqual(data["counts"]["dodges_clear"], 1)
        self.assertEqual(data["counts"]["frames"], 1)
        self.assertTrue(data["events"])
        self.assertEqual(data["events"][0]["kind"], "dodge")


if __name__ == "__main__":
    unittest.main()
