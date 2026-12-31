# Round 225: repo agent v4

## What changed

- `vanta/core/repo_agent.py`: learning and checks v4.
  - New check `installer_probe` reads the module list from
    `installer.py::_verify_runtime` and compares it with the manifest
    packages through `INSTALLER_MODULES`. New action `sync_installer_probe`
    appends missing modules to the import line in place, keeps the existing
    order and print line, honors dry run and is idempotent.
  - `choose_candidate()` falls back to the available candidate with the best
    UCB score when the top ranked action is blocked.
  - `memory_summary()` returns `retry_ready` for blocks whose cooldown ended;
    `_memory_needs_compaction()` sees expired blocks and `_compacted()` drops
    them.
  - `_context_summary()` adds `confidence`, `confidence_level` and
    `best_streak` per context.
- `vanta/core/agent_cli.py`: `status` prints blocks ready to retry.
- `installer.py`: the real agent cycle added `psutil` and `PIL` to the
  runtime probe import line.
- `tests/test_round225.py`: 8 checks for the installer probe check and
  action, manifest-driven probe, missing file and line cases, UCB fallback,
  context confidence, retry-ready and expired block compaction, and the real
  cycle.
- `tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
  `tests/test_round198.py`: version 0.9.24 and the new `installer_probe`
  check.
- Version 0.9.24 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.24 and this file.
- `.agent/memory.json`: committed memory from the real cycles on the repo.

## Why

The 0.9.23 installer dependency check caught the missing Pillow package in
the manifest, but the runtime probe still did not import Pillow or psutil.
This round adds the probe check and a safe action to sync it, gives UCB a
say when the top action is blocked, shows retry-ready blocks and per-context
confidence in status, and drops expired blocks during compaction.

## Agent line

- `python -m vanta agent run`: `agent: sync installer probe · hit rate 100% (6/6) · 0 blocked`
  (result: `added psutil, PIL to the installer runtime probe`; before the
  action the failing checks were `installer_probe`, `tests_cache` and
  `docs_counts`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (7/7) · 0 blocked`
  (result: `12/12 light tests passed; suite 3936 tests (3696 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (7/7) · 0 blocked`.
- `python -m vanta agent status`:
  `agent: refresh test cache · hit rate 100% (7/7) · 0 blocked`, with
  `trend steady` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round225.py`: 8 passed.
- Targeted headless tests (round 225, 224, 223, 222, 198, release doc, README
  flags, docs numbers, brand): 87 passed, 1 skipped, 451 subtests passed
  (the skip is the measured-coverage check, which runs in CI after coverage).
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- `python -m pytest -q tests/test_installer.py -k manifest`: 3 passed.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
