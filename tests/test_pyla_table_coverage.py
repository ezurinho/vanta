"""Every scenario needs one expectation row, and every row a scenario."""

import unittest

from vanta.harness import check_env  # noqa: E402


class TableCoverage(unittest.TestCase):
    def test_the_tables_match_the_scenario_list(self):
        missing, unknown, doubled = check_env.table_gaps()
        self.assertEqual(missing, [], "scenarios with no expectation row")
        self.assertEqual(unknown, [], "rows that name a dead scenario")
        self.assertEqual(doubled, [], "scenarios with two row kinds")

    def test_a_new_scenario_without_a_row_is_named(self):
        # The failure the table must catch: a scenario is added and nobody
        # writes the row that says what the engine should do in it.
        missing, _unknown, _doubled = check_env.table_gaps(
            check_env.SCENARIOS + ["a_scenario_without_a_row"]
        )
        self.assertEqual(missing, ["a_scenario_without_a_row"])

    def test_a_row_for_a_removed_scenario_is_named(self):
        kept = [name for name in check_env.SCENARIOS if name != "ball_free"]
        _missing, unknown, _doubled = check_env.table_gaps(kept)
        self.assertEqual(unknown, ["ball_free"])

    def test_one_scenario_in_two_tables_is_named(self):
        self.assertNotIn("map_known", check_env.EXPECT_KICKS)
        check_env.EXPECT_KICKS["map_known"] = 0
        try:
            missing, _unknown, doubled = check_env.table_gaps()
        finally:
            del check_env.EXPECT_KICKS["map_known"]
        self.assertEqual(doubled, ["map_known"])
        self.assertEqual(missing, [])

    def test_a_sign_without_a_kick_row_is_named(self):
        check_env.EXPECT_SIGN["map_raises"] = -1
        try:
            missing, _unknown, _doubled = check_env.table_gaps()
        finally:
            del check_env.EXPECT_SIGN["map_raises"]
        self.assertEqual(missing, ["map_raises"])

if __name__ == "__main__":
    unittest.main()
