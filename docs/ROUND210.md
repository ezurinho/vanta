# Round 210: trophy stop and farm plan tools

## What changed

- `vanta/core/trophystop.py`: new pure module with the stops (off, 10, 20,
  30, 50), `normalise_stop`, `next_stop`, `net_trophies` and `stop_reached`.
  Only known integer `trophy_delta` values count; a missing or damaged read
  is skipped, never guessed.
- `vanta/core/farm.py`: `FarmCycle` takes `trophy_stop`; it sums the known
  deltas from rows written since the cycle started and stops with
  `trophy stop: lost N trophies` and `retry_failures=False` when the loss
  reaches the stop. The summary carries `trophy_stop` and `trophy_net`.
- `vanta/core/live.py`, `vanta/ui/ui_live.py`, `scripts/farm_daemon.py`:
  new `--trophy-stop N` flag, validated against the supported stops. The
  window and daemon commands pass the saved value when it is on.
- `vanta/ui/pages/settings.py`: Settings (advanced) gains a `trophy stop`
  row that cycles off, 10, 20, 30 and 50 and saves `trophy_stop`.
- `vanta/core/farmplan.py`, `vanta/core/plan_cli.py`,
  `vanta/ui/pages/brawlers.py`: `sort_plan` orders by target (lowest first)
  or name; `python -m vanta plan` gains `--sort target|name` and
  `--remove NAME`; the Brawlers page gains a `sort plan` button.
- `scripts/farm_daemon.py`: `clean_stop_reason` reads the last result reason
  in the status file; the daemon stops when the live loop finished a farm
  plan or spent the trophy stop, and still restarts after a plain exit.
- `tests/test_round210.py`: 19 checks across the rule, the farm cycle, the
  commands, the CLI, the daemon and the windowed controls.
- Version 0.9.9 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FARM_LOOP, LIVE_SESSION, UI, RESEARCH-0.9.9 and this file.

## Why

A bad sitting could keep playing after losing many trophies because the
tilt guard only suggested a break and the session limit only watched the
clock. The farm plan could be shared but not sorted or trimmed, and the
night daemon restarted a finished plan or a spent stop after 15 seconds.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round210 tests.test_farm_cycle
  tests.test_farm_reward tests.test_farm_daemon tests.test_round207
  tests.test_round208 tests.test_round209 tests.test_ui_live_route
  tests.test_round193 tests.test_i18n tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round210`, `tests.test_round209`,
  `tests.test_round205`, `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
