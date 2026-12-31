# Round 226: repo agent v5

## What changed

- `vanta/core/repo_agent.py`: learning and checks v5.
  - `DECAY_HALF_LIFE_DAYS = 7` and `decayed_rate(kind, memory)` weigh every
    history outcome by `0.5 ** (whole_days / half_life_days)`. Today's
    outcomes keep full weight, a week-old outcome counts half and a row with
    no readable timestamp counts at full weight. `effective_rate` blends the
    all-time rate (0.35), the newest eight outcomes (0.2), the context rate
    (0.3) and the decayed rate (0.15).
  - `memory_summary()` adds `decayed_rate` per kind and `status()` adds
    `decay_half_life_days`.
  - New check `release_notes_assets` reads the top `# VANTA <version>`
    section of `docs/RELEASE_NOTES.md` and checks all six release assets
    with exact asset-name matching. New action `sync_release_notes_assets`
    replaces a partial `- Assets:` line or appends a full one at the end of
    the top section, keeps older sections untouched, honors dry run and is
    idempotent.
- `vanta/core/agent_cli.py`: `status` prints `decayed` beside the recent
  rate.
- `docs/RELEASE_NOTES.md`: the real agent cycle added the `- Assets:` line
  for 0.9.25.
- `tests/test_round226.py`: 8 checks for the decayed rate, status and CLI
  output, exact asset matching, the check and action, missing heading and
  file cases, and the real cycle.
- `tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
  `tests/test_round225.py`, `tests/test_round198.py`: version 0.9.25 and the
  new `release_notes_assets` check.
- Version 0.9.25 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.25 and this file.
- `.agent/memory.json`: committed memory from the real cycles on the repo.

## Why

The 0.9.24 score treated a win from weeks ago the same as a win from today.
This round adds a time-decayed rate with a 7-day half life, shows it in
status and the CLI, and adds a release notes assets check with a safe sync
action so the top release notes section always names all six release assets.

## Agent line

- `python -m vanta agent run`: `agent: sync release notes assets · hit rate 100% (8/8) · 0 blocked`
  (result: `added release assets to docs/RELEASE_NOTES.md`; before the
  action the failing checks were `release_notes_assets`, `tests_cache` and
  `docs_counts`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (9/9) · 0 blocked`
  (result: `12/12 light tests passed; suite 3944 tests (3704 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (9/9) · 0 blocked`.
- `python -m vanta agent status`:
  `agent: refresh test cache · hit rate 100% (9/9) · 0 blocked`, with
  `decayed`, `trend steady` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round226.py`: 8 passed.
- Targeted headless tests: round 225 (8 passed), round 224 + 198 + release
  doc + README flags + brand (26 passed, 397 subtests passed), docs numbers
  (3 passed, 1 skipped, 19 subtests passed), round 223 (16 passed, 10
  subtests passed), round 222 (34 passed, 34 subtests passed).
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- `python -m pytest -q tests/test_installer.py -k manifest`: 3 passed, 20
  deselected.
- `.agent/memory.json` `last_observation.failed` is `[]`; the last three
  history entries are `sync_release_notes_assets` and `refresh_tests_cache`,
  all ok.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
