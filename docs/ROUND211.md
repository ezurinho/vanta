# Round 211: win-streak targets, farm hours and the frozen screen restart

## What changed

- `vanta/core/streaks.py`: new `current_win_streak(rows, brawler)` reads
  ledger rows (dicts or objects): `win` and `victory` count, `loss` and
  `defeat` reset, a draw or unknown result is skipped.
- `vanta/core/farmplan.py`: `STREAKS` (off, 2, 3, 5, 10), `normalise_streak`,
  `next_streak`, `plan_kind`, `set_streak`, `next_streak_for`; plan rows with
  `kind: streak` are written `bull=w3` in `plan_text` and read by
  `parse_plan_text`; `reached` and `next_brawler` take `streaks`; a bad streak
  is an error.
- `vanta/core/farm.py`: `FarmCycle` takes `streaks`; a streak target wins
  over a trophy target for the same brawler; `_pick_name` keeps a brawler
  until its current win run reaches the target and skips it after that; the
  summary carries `streaks`.
- `vanta/core/live.py`: `parse_brawler_targets` reads `bull=500,piper=w3`
  into trophy and streak targets; `--brawler-targets` accepts `wN`; the
  `FarmCycle` call passes `streaks`. `FrozenScreen` restarts Brawl Stars
  after a full minute of frozen frames even when the game is alive in front
  (`am force-stop`, then the hidden `monkey` launch, recorded as
  `reload_restart`); `LiveSession` gains `on_good_frame` and calls it on
  every good frame.
- `vanta/core/framehealth.py`: `FROZEN_RESTART_SECONDS = 60.0` and
  `FrozenScreen` (timer on a frozen reason, reset on any other reason or a
  good frame).
- `vanta/core/schedule.py`: new pure module with `WINDOWS` (off, 22-06,
  23-07, 00-08, 01-09), `normalise_hours`, `next_hours`, `parse_hours`,
  `in_window`, `next_start`, `window_end` and `seconds_left`.
- `vanta/core/resources.py`: `farm_hours` default `""`, normalised on load
  and save.
- `vanta/ui/pages/settings.py`: Settings (advanced) gains a `farm hours` row
  that cycles always on, 22:00-06:00, 23:00-07:00, 00:00-08:00 and
  01:00-09:00 and saves `farm_hours`; simple hides it.
- `vanta/ui/pages/brawlers.py`: the pick card gains a `streak` button that
  cycles off, 2, 3, 5 and 10 wins for the picked brawler; the plan note
  writes `Bull w3`; the plan button shows `plan off` while the row is a
  streak target.
- `vanta/core/plan_cli.py`: `plan_line` prints `bull w3`; `--set` accepts
  `bull=w3`.
- `vanta/ui/ui_live.py`, `scripts/farm_daemon.py`: the window and daemon
  commands pass streak rows as `bull=w3`; the daemon gains `wait_for_window`
  and `live_command(..., seconds=7200)`; outside the window it waits in
  one-minute chunks (the stop file still ends it), inside the window it
  shortens `--live` to the time left, never under 60 seconds, and `--once`
  outside the window logs and returns 0.
- `vanta/ui/i18n.py`: `settings.farm_hours*`, `brawlers.streak_*` in
  Spanish, English and Portuguese.
- `tests/test_round211.py`: 37 checks across the rule, the farm cycle, the
  commands, the CLI, the schedule, the settings, the daemon, the frozen
  screen and the windowed controls.
- Version 0.9.10 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FARM_LOOP, LIVE_SESSION, UI, RESEARCH-0.9.10 and this file.

## Why

PylaAI has a win-streak mode and restarts a frozen game after a minute;
brawlfarm schedules sessions through the day. VANTA's farm plan only had
trophy targets, the night daemon played around the clock, and a frozen game
process that was alive in front was never restarted by the live loop.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round211 tests.test_round205
  tests.test_round207 tests.test_round209 tests.test_round210
  tests.test_farm_daemon tests.test_i18n tests.test_round198
  tests.test_round193`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round211`, `tests.test_round205`,
  `tests.test_round209`, `tests.test_round210`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
