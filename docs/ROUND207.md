# Round 207: connection dialogs, the night farm plan and a stuck-loop watchdog

## What changed

- `vanta/core/fullauto.py`: new `DIALOG_BUTTON` band and `_dialog_button`
  helper. A dark panel with white text and a wide bright bottom button is
  now named `disconnect` with `dialog_kind: connection`, and its `action`
  is the measured button centre (about 0.50, 0.90). The Idle Disconnect
  template and overlay paths now carry `dialog_kind: idle`; any other dialog
  carries `dialog_kind: other`. A thin progress bar does not reach the
  button height, and the drawn lobby keeps its own label.
- `vanta/core/farm.py`: `FarmPolicy` gains `max_connection_dismissals` (8),
  `max_connection_restarts` (3) and `connection_backoff` (2, 4, 8, 12, 15 s).
  `_step_connection` retries the measured button with that wait and its own
  counters (`connection_reloads`, `connection_restarts`), then restarts the
  app once and answers the dialog again if it returns. A connection dialog
  that clears resets its counters; it never spends the Idle Disconnect
  dismissal budget. The relaunch wait has its own timeout instead of being
  stopped early by the recover timer. The summary carries the two new
  counters and the `disconnect_resolved` line names them.
- `scripts/farm_daemon.py`: `live_command(settings, status_path)` reads the
  saved `farm_plan` and passes `--brawlers`, `--brawler` and
  `--brawler-targets`, and resolves the saved playstyle; with no plan it
  keeps `bull,brock` and `universal`. `watch_live` and `run_live` start the
  child with `Popen`, pass `--ui-status`, and restart it when the status
  file stops changing for 180 s (`VANTA_FARM_STALL`). `ensure_game` reads
  the resumed activity and brings Brawl Stars back to the front when another
  app covers it. `recover_screen` handles a connection dialog with four
  taps and a 2, 4, 8, 8 s wait before the force-stop.
- `tests/test_round207.py`: 30 checks across the connection dialog, the
  farm cycle, the daemon plan, the watchdog and the daemon recovery.
- Version 0.9.6 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FULLAUTO, FARM_LOOP, LIVE_SESSION, RESEARCH-0.9.6 and this
  file.

## Why

The sources agree on two gaps a full-AFK run still had. First, the Brawl
Stars "Connection lost / Try again" and "Another device / Reload" dialogs:
the tests showed the dark panel with a wide bottom button read as `unknown`,
and the old disconnect tap point was the Idle Disconnect RELOAD label, so a
Wi-Fi drop ended the night run. Second, the daemon ignored the farm plan
built on the Brawlers page and waited forever on a hung live child. This
round closes both with bounded retries and a heartbeat check.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round207 tests.test_farm_daemon
  tests.test_farm_cycle tests.test_farm_recovery tests.test_fullauto
  tests.test_real_screens`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit`, `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure` green.
- `tests.test_docs_numbers`, `tests.test_release_doc`, `tests.test_i18n`,
  `tests.test_brand` and `tests.test_round198` green.
