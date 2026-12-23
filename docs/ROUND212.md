# Round 212: wins and matches targets in the farm plan

## What changed

- `vanta/core/streaks.py`: new `brawler_totals(rows, brawler)` counts wins and
  decided matches over ledger rows (dicts or objects): `win` and `victory`
  count as a win and a match, `loss`, `defeat` and `draw` count as a match,
  an unknown result or another brawler is skipped.
- `vanta/core/farmplan.py`: `WINS` (off, 5, 10, 25, 50), `MATCHES` (off, 10,
  25, 50, 100), `normalise_wins`, `next_wins`, `normalise_matches`,
  `next_matches`; plan rows with `kind: wins` or `kind: matches` are written
  `carl=wins10` and `shelly=matches25` in `plan_text` and read by
  `parse_plan_text`; `plan_kind` returns `wins` or `matches`; `set_wins`,
  `set_matches`, `next_wins_for` and `next_matches_for`; `set_target`,
  `set_streak`, `set_wins` and `set_matches` share `_set_kind`, and the
  `next_*_for` helpers share `_next_for`; `plan_row_text` and `target_arg`
  turn a row into text or a `--brawler-targets` item; `plan_summary` uses
  `plan_row_text`; `reached` and `next_brawler` take `wins` and `matches`; a
  bad wins or matches target is an error.
- `vanta/core/farm.py`: `FarmCycle` takes `wins` and `matches`; a streak
  target wins over wins, matches and trophies for the same brawler, and wins
  and matches win over trophies; `_pick_name` keeps a brawler until its total
  wins or decided matches reach the target and skips it after that; the
  summary carries `wins` and `matches`.
- `vanta/core/live.py`: `parse_brawler_targets` returns four maps (trophies,
  streaks, wins, matches) and reads `winsN` and `matchesN` before `wN`;
  `--brawler-targets` accepts both; the `FarmCycle` call passes `wins` and
  `matches`.
- `vanta/ui/pages/brawlers.py`: the pick card gains a second row under the
  plan tools with an `other targets` hint and `wins` and `matches` buttons
  that cycle off, 5, 10, 25 and 50 wins or off, 10, 25, 50 and 100 matches
  for the picked brawler; the plan note writes `Carl wins 10` and
  `Shelly matches 25`; the `plan` and `streak` buttons show off while the
  row is a wins or matches target.
- `vanta/core/plan_cli.py`: `plan_line` uses `plan_row_text`; `--set` accepts
  `carl=wins10` and `shelly=matches25`.
- `vanta/ui/ui_live.py`, `scripts/farm_daemon.py`: the window and daemon
  commands pass every row through `target_arg`, so wins and matches rows
  reach the live CLI.
- `vanta/ui/i18n.py`: `brawlers.wins_off`, `brawlers.wins_set`,
  `brawlers.matches_off`, `brawlers.matches_set` and `brawlers.goal_hint` in
  Spanish, English and Portuguese.
- `tests/test_round212.py`: 22 checks across the rule, the plan, the farm
  cycle, the commands, the CLI and the windowed controls; `tests/test_round211.py`
  unpacks the four maps from `parse_brawler_targets`.
- Version 0.9.11 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FARM_LOOP, LIVE_SESSION, UI, RESEARCH-0.9.11 and this file.

## Why

Alyp sets Trophies, Matches and Wins targets per brawler, and PylaAI's queue
entry carries `type: wins` with a wins count. VANTA's farm plan only had
trophy and win-streak targets, so a player who wanted N wins or N matches on
a brawler had no target for it, even though the ledger already kept every
decided match.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round212 tests.test_round211
  tests.test_round210 tests.test_round209 tests.test_round205
  tests.test_farm_daemon tests.test_i18n tests.test_round198
  tests.test_round193 tests.test_docs_numbers tests.test_release_doc
  tests.test_brand tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round212`, `tests.test_round211`,
  `tests.test_round210`, `tests.test_round209`, `tests.test_round205`,
  `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
