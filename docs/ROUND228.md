# Round 228: repo agent v7

## What changed

- `vanta/core/repo_agent.py`: learning and checks v7.
  - New check `readme_release_assets` reads the top `Release [<version>]`
    paragraph in `README.md` and checks all six release assets with exact
    asset-name matching. New action `sync_readme_release_assets` replaces a
    partial `Assets:` sentence or appends the full backticked list at the end
    of the paragraph, keeps older release lines untouched, honors dry run and
    is idempotent.
  - `streak_penalty(kind, context, memory)` subtracts `0.05` per live
    failure in that context, capped at `0.15`; `effective_rate` applies it
    and a success resets the streak and the penalty.
  - `_context_summary()` adds `streak_penalty` per context.
- `README.md`: the real agent cycle added the `Assets:` sentence to the
  0.9.27 release line.
- `tests/test_round228.py`: 7 checks for the README check and action,
  partial and missing cases, exact asset matching, streak penalty values and
  reset, effective score and status, and the real cycle.
- `tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
  `tests/test_round225.py`, `tests/test_round226.py`, `tests/test_round227.py`,
  `tests/test_round198.py`: version 0.9.27 and the new
  `readme_release_assets` check.
- Version 0.9.27 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.27 and this file.
- `.agent/memory.json`: committed memory from the real cycles on the repo.

## Why

The 0.9.26 agent checked the release notes assets but not the README release
line on the GitHub front page, and a live failure streak did not lower the
score. This round adds the README release assets check and safe sync action,
and gives a live failure streak a small penalty that a success clears.

## Agent line

- `python -m vanta agent run`: `agent: sync README release assets · hit rate 100% (12/12) · 0 blocked`
  (result: `added release assets to README.md`; before the action the
  failing checks were `readme_release_assets`, `tests_cache` and
  `docs_counts`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (13/13) · 0 blocked`
  (result: `12/12 light tests passed; suite 3958 tests (3718 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (13/13) · 0 blocked`.
- `python -m vanta agent status`: `agent: refresh test cache · hit rate 100% (13/13) · 0 blocked`,
  with `decayed`, `trend steady` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .`: clean.
- `python -m pytest -q tests/test_round228.py`: 7 passed.
- Targeted headless tests: `tests/test_round222.py` 34 passed, 37 subtests;
  `tests/test_round223.py` 16 passed, 12 subtests;
  `tests/test_round227.py`, `test_round226.py`, `test_round225.py`,
  `test_round224.py`, `test_round198.py`, `test_release_doc.py`,
  `test_readme_flags.py` and `test_brand.py` 49 passed, 409 subtests;
  `tests/test_docs_numbers.py` 3 passed, 1 skipped, 19 subtests.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: all
  clean (3 files, 100 flags, 13 commands, version 0.9.27; 13 pin cases;
  commit trailer self-test holds).
- `python -m pytest -q tests/test_installer.py -k manifest`: 3 passed,
  20 deselected.
- `python -m vanta agent status`: memory `.agent/memory.json` ok,
  `memory stats match 13 history entries`, and the 13/13 hit rate line above.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
