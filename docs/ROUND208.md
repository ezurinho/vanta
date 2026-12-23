# Round 208: Showdown rank panels, connecting screens and daemon recovery

## What changed

- `vanta/core/fullauto.py`: `result_buttons` now accepts a gray PLAY AGAIN
  row when the PROCEED side is bright, the rank corner is bright and
  coloured, and the defeat title strip is present. The new signal
  `gray_buttons` names that path. The real `result-rank4.png` capture now
  reads `result` with `result_buttons: 1` and `gray_buttons: 1`; the outcome
  stays unknown. `result-rank3.png` keeps its yellow path.
- `vanta/core/fullauto.py`: new `CONNECTING_BAR` band and `_progress_bar`
  helper. A dark screen with a thin bright bottom progress bar reads as
  `loading` with `connecting: 1` and no action, checked before the dialog
  rules. A tall dialog button, a dock, the real lobby, match, pass and
  reward frames do not match.
- `vanta/core/farm.py`: `FarmPolicy` gains `connecting_timeout` (90 s).
  `FarmCycle` starts that clock when `connecting: 1` appears and restarts
  the app once after it, with the reason `connecting screen stuck for Ns`.
  A plain loading screen keeps `loading_timeout` (45 s).
- `scripts/farm_daemon.py`: new `next_failure`, `restart_mumu` and
  `restart_game`. Two MuMu ready failures run `MuMuManager control -v 0
  restart`; two game failures or two stalled live loops in a row force-stop
  and start Brawl Stars. A clean exit resets the stall streak.
  `recover_screen` uses `restart_game` for its final step.
- `tests/test_round208.py`: 26 checks across the gray result row, the
  connecting screen, the farm wait and the daemon recovery chain.
- Version 0.9.7 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FULLAUTO, FARM_LOOP, LIVE_SESSION, RESEARCH-0.9.7 and this
  file.

## Why

The night logs and the real captures show three failures a long farm run
can hit. A Showdown 4th-place panel has a gray PLAY AGAIN button and read
as `matchmaking`, so the farm waited on it. A connecting screen with a
progress bar read as `unknown`, and the farm sent Back. The daemon retried
a dead emulator or a wedged game process forever, and two stalled live
loops in a row never restarted the game.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round208 tests.test_farm_reward
  tests.test_screen_fixtures tests.test_fullauto tests.test_real_screens
  tests.test_farm_cycle tests.test_farm_recovery tests.test_farm_daemon
  tests.test_round207`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit`, `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure` green.
- `tests.test_docs_numbers`, `tests.test_release_doc`, `tests.test_i18n`,
  `tests.test_brand` and `tests.test_round198` green.
