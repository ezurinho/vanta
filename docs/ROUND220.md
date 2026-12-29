# Round 220: plan progress for every target

## What changed

- `vanta/core/farmplan.py`: new `plan_needs_trophies(plan)` and
  `plan_needs_ledger(plan)`; new `plan_counts(plan, rows)` builds `streaks`,
  `wins` and `matches` maps with the same rules full auto uses; new
  `plan_row_progress(plan, trophies, streaks, wins, matches)` returns one row
  per brawler (`brawler`, `kind`, `target`, `have`, `done`). A row without a
  known count has `have: None`, and a wins, matches or streak row with no
  ledger match has `have: 0`.
- `vanta/core/history_week.py`, `vanta/core/history.py`: new
  `farm_ledger_rows(path=None)` reads the farm match ledger and keeps the dict
  rows; a missing or broken file gives `[]`.
- `vanta/core/plan_cli.py`: `--progress` reads the ledger for wins, matches
  and streak rows and only needs the grid when a plan row is a trophy target;
  unknown grid names do not count as a read. New `--json` (with `--progress`)
  prints `done`, `total`, `next` and `rows`; an empty plan prints the zero
  object; `--json` without `--progress` exits 2.
- `vanta/core/brief.py`: `build_brief(..., rows=None)` reads the saved ledger
  when the plan needs it, sets `plan.known` from the data the plan needs and
  adds `plan_rows` to the JSON. `format_brief` prints partial progress for a
  mixed plan (`plan progress: 1 of 2 done, next: Bull`) and keeps
  `plan progress: no trophies read yet` when nothing is done and the grid is
  missing.
- `vanta/ui/pages/brawlers.py`: `_plan_note` reads the ledger for wins,
  matches and streak rows, so a plan with only those rows shows progress with
  no grid read; a mixed plan without the grid keeps the plan line only.
- `tests/test_round220.py`: 23 checks across the count and row helpers, the
  ledger reader, the CLI text and JSON, the brief object and lines, and the
  hidden-window Brawlers note in English and Spanish.
- Version 0.9.19 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.19 and this file. The remaining Spanish docs
  (`docs/LIVE_SESSION.md`, the real calibration files and
  `logs/session-report.md`) were translated to English.

## Why

Full auto has judged wins, matches and win-streak rows since 0.9.10 and
0.9.11, but the three progress surfaces added later read only the grid
trophies. A `carl=wins10` row never turned done, a plan with only those rows
failed with `no trophies read yet`, and the Brawlers note stayed silent. The
fix reads the same farm ledger with the same rules full auto uses, so the
three surfaces agree with the picker.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round220 tests.test_round219
  tests.test_round218 tests.test_round217 tests.test_round216
  tests.test_round215 tests.test_round214 tests.test_round212
  tests.test_round198 tests.test_docs_numbers tests.test_release_doc
  tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: 3552 tests ran with 40 failures. Two
  were `test_release_doc` before the release row commit, and 38 were Windows
  subprocess launch errors (`0xC0000142`) during a device session drop. The 8
  affected test classes passed when rerun one by one.
