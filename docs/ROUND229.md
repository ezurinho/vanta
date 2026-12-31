# Round 229: repo agent v8

## What changed

- `vanta/core/repo_agent.py`: learning and checks v8.
  - New check `workflow_release_assets` reads
    `.github/workflows/windows-release.yml` and checks that the `$files`
    upload list names all six release assets and that the `gh release
    download` line passes a `--pattern` for each one; the setup asset accepts
    `VANTA-Setup-$version.exe` or the `$setupName` alias.
  - New action `sync_workflow_release_assets` adds missing `$files` entries
    and missing `--pattern` arguments before `--dir`, honors dry run and is
    idempotent.
  - `explore_ratio(kind, memory)` returns `EXPLORE_DOWN_RATIO = 0.5` when the
    kind trends down and `EXPLORE_RATIO = 0.6` otherwise; `choose_candidate`
    uses it when the top kind already has four tries.
  - `status()` adds `explore_down_ratio`.
- `tests/test_round229.py`: 7 checks for the workflow check and action,
  missing cases, setup name alias, fading ratio, exploration choice and the
  real cycle.
- `tests/test_round198.py`, `tests/test_round222.py`, `tests/test_round223.py`,
  `tests/test_round224.py`, `tests/test_round225.py`, `tests/test_round226.py`,
  `tests/test_round227.py`, `tests/test_round228.py`: version 0.9.28 and the
  new `workflow_release_assets` check.
- Version 0.9.28 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.28 and this file.
- `.agent/memory.json`: committed memory from the real cycles on the repo.

## Why

The 0.9.27 agent checked the release notes and README release assets but not
the Windows release workflow that uploads and verifies them. It also used one
fixed close-action ratio even when the top kind was trending down. This round
adds the workflow release assets check and sync action, and lowers the close
ratio for a fading kind so a close alternative can be tried sooner.

## Agent line

- `python -m vanta agent run`: `agent: sync workflow release assets · hit rate 100% (14/14) · 0 blocked`
  (result: `added release assets to .github/workflows/windows-release.yml`;
  before the action the failing checks were `workflow_release_assets`,
  `tests_cache` and `docs_counts`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (15/15) · 0 blocked`
  (result: `12/12 light tests passed; suite 3965 tests (3725 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (15/15) · 0 blocked`.
- `python -m vanta agent status`: `agent: refresh test cache · hit rate 100% (15/15) · 0 blocked`,
  with `decayed`, `trend steady`, `streak 0` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .`: clean.
- `python -m pytest -q tests/test_round229.py`: 7 passed.
- Targeted headless tests: `tests/test_round229.py`, `tests/test_round228.py`,
  `tests/test_round227.py`, `tests/test_round226.py`, `tests/test_round225.py`,
  `tests/test_round224.py`, `tests/test_round198.py`, `tests/test_release_doc.py`,
  `tests/test_readme_flags.py` and `tests/test_brand.py`: 63 passed,
  415 subtests; `tests/test_round222.py`: 34 passed, 39 subtests;
  `tests/test_docs_numbers.py` and `tests/test_round223.py`: 19 passed,
  1 skipped, 32 subtests.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: all
  clean (3 files; 100 flags, 13 commands, version 0.9.28; 13 pin cases;
  commit trailer self-test holds).
- `python -m pytest -q tests/test_installer.py -k manifest`: 3 passed,
  20 deselected.
- `.agent/memory.json` `last_observation.failed` is `[]`; the check reports
  `memory stats match 15 history entries`; the last entries include
  `sync_workflow_release_assets` and `refresh_tests_cache`, both ok.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
