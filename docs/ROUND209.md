# Round 209: trophy sign results and farm plan sharing

## What changed

- `vanta/core/fullauto.py`: new `RESULT_DELTA` band and
  `_result_trophy_sign` helper. It reads the white plus or minus glyph in
  front of the printed trophy change and the digit beside it with no OCR.
  In the `result_buttons` branch it runs after the title and rank delta
  checks: a plus sets `outcome: victory`, a minus sets `outcome: defeat`,
  with `outcome_reason: trophy_sign` and `trophy_sign: 1` or `-1`. The real
  `result-rank3.png` capture now reads `victory` and `result-rank4.png`
  reads `defeat`; titled panels keep `outcome_reason: title`.
- `vanta/core/farmplan.py`: `plan_text` writes one plain line
  (`bull=500, piper=1000`) and `parse_plan_text` reads ids or display names
  with `=`, `:` or one space. A repeated brawler updates its target; a bad
  row, unknown brawler, bad target or a full queue raises `ValueError`.
- `vanta/core/plan_cli.py` and `vanta/__main__.py`: new `python -m vanta
  plan` command with `--set PLAN`, `--clear`, `--export PATH` and
  `--import PATH`. It reads and writes the same `farm_plan` key through
  `load_settings` / `save_settings`, so `VANTA_CONFIG` isolates it.
- `vanta/ui/pages/brawlers.py` and `vanta/ui/i18n.py`: the pick card gains
  `copy plan` and `paste plan` ghost buttons beside `plan`, with log lines
  for copied, pasted, empty and bad plans in Spanish, English and Portuguese.
- `tests/test_round209.py`: 14 checks across the sign reader, the real
  captures, the plan text, the CLI and the windowed copy / paste buttons.
- Version 0.9.8 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, FULLAUTO, RESULT_COVERAGE, FARM_LOOP, UI, RESEARCH-0.9.8 and
  this file.

## Why

A Showdown rank panel has no VICTORY or DEFEAT word, so the ledger row said
`unknown` even after 0.9.7 accepted the panel. The printed trophy sign is
already on the panel and needs no OCR. The farm plan was trapped in one
settings file; a plain text form, copy / paste and a CLI let a player move
the same plan between machines or keep it in a text file.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round209 tests.test_farm_cycle
  tests.test_result_coverage tests.test_screen_fixtures tests.test_i18n
  tests.test_docs_numbers tests.test_release_doc tests.test_brand
  tests.test_round198 tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit`, `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure`: green.
