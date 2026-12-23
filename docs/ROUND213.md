# Round 213: push all, and a fixed installed exe

## What changed

- `vanta/core/resources.py`: new `farm_root()` returns the app data folder
  when the exe is frozen and the checkout root in development.
- `vanta/core/farm.py`: `FarmCycle` takes `data_root`; with no explicit root
  it uses `farm_root()`, and an explicit `root` keeps its data beside it. The
  match ledger, the live stats file, the OCR crops, the pick and debug
  captures and the cup watch helper use `data_root`; `root` still holds the
  bundled OCR script. The cup watch helper is started through
  `cupwatch.watch_command`.
- `vanta/core/live.py`: the live route hands the overlay the data root.
- `vanta/core/overlay.py`: new `overlay_command(root, parent_pid, frozen,
  executable)` picks `--overlay-run` for a frozen exe and `-m vanta.overlay`
  for a checkout; `spawn_overlay` uses it.
- `vanta/core/cupwatch.py`: new `watch_command(root, data_root, adb, serial,
  frozen, executable)` picks `--cupwatch-run` for a frozen exe and
  `-m vanta.core.cupwatch` for a checkout; `--data-root` names the folder for
  logs and captures; `read_once` takes `data_root`; OpenCV and numpy are
  imported inside `read_once`.
- `run_gui.py`: new `--overlay-run` and `--cupwatch-run` flags run the
  overlay and cup watch mains in this process and never hand off to the
  launcher.
- `scripts/build_exe.py`: bundles `scripts/ocr_windows.ps1` under `scripts`,
  adds the hidden import `vanta.core.cupwatch` and stops excluding Pillow, so
  the installed exe can read numbers again.
- `vanta/core/farmplan.py`: `PUSH_TARGET` is 1000 and `push_all_plan(
  trophies, target, limit)` returns the rows for every known brawler under
  the target, lowest trophies first, plus how many known brawlers did not
  fit. A name that is not a brawler is dropped and a brawler with no known
  count is never guessed.
- `vanta/core/farmstats.py`: `stats_paths()` names the app data stats file
  and the checkout one; `read_grid_trophies(paths)` reads
  `brawler_trophies_map` from the newest readable file and skips broken or
  empty ones.
- `vanta/ui/pages/brawlers.py`: the targets row gains a `push all` button
  that fills the farm plan from the last grid read, refreshes the card and
  logs `plan built · N brawlers` (with the left-out count when the queue is
  full), or leaves the plan alone with `no trophies read yet` or `every
  brawler is at 1000 or more`.
- `vanta/ui/i18n.py`: `brawlers.push_all`, `log.plan_pushed`,
  `log.plan_pushed_skipped`, `log.plan_push_empty` and `log.plan_push_done`
  in Spanish, English and Portuguese.
- `tests/test_round213.py`: 29 checks across the frozen data root, the
  overlay and cup watch commands, the `run_gui` helper entries, the build
  script contract, the push all plan, the grid trophies reader and the
  windowed push button and targets row.
- Version 0.9.12 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FARM_LOOP, LIVE_SESSION, UI, RESEARCH-0.9.12 and this file.

## Why

The installed exe was the weak spot. A frozen one-file build unpacks its
files into a temp folder that is deleted on exit, so the match ledger, live
stats, overlay file and OCR crops vanished with the process. The 0.9.11 exe
archive also had no `ocr_windows.ps1`, no RapidOCR, no Tesseract and no
Pillow (the build excluded PIL), so `_crop` returned None and every number
read came back empty. The overlay and the cup watch helper started
`sys.executable -m ...`, which a frozen exe ignores and runs its GUI entry,
so the installed exe opened a second app window for them.

On the farm side, Pyla-RL has Push All 1k and PylaAI has Push All below
target. VANTA already kept the collection grid's trophy counts in
`farm-stats.json` and a 12-row plan queue, but there was no button to fill
the plan from them.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round213 tests.test_round212
  tests.test_round211 tests.test_round210 tests.test_round209
  tests.test_round205 tests.test_farm_cycle tests.test_farmloop
  tests.test_match_ledger tests.test_i18n tests.test_launcher
  tests.test_coverage_ocr_overlay tests.test_coverage_live_session
  tests.test_ui_live_route tests.test_round198 tests.test_round193
  tests.test_docs_numbers tests.test_release_doc tests.test_brand
  tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round213`, `tests.test_round212`,
  `tests.test_round211`, `tests.test_round210`, `tests.test_round209`,
  `tests.test_round205`, `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
