# Round 224: repo agent v3

## What changed

- `vanta/core/repo_agent.py`: learning v3.
  - `ucb_bonus(kind, memory)` is `sqrt(2 * ln(total_tries + 2) / (tries + 1))`
    and `ucb_score(candidate, memory)` adds `UCB_WEIGHT * base * bonus`.
    `choose_candidate()` considers close lower kinds or kinds with a higher
    UCB score after the top kind has `EXPLORE_AFTER` tries and tries the best
    UCB candidate once. The shared score formula stays the same.
  - `trend(kind, memory)` and `trend_delta(kind, memory)` compare the recent
    window rate with the all-time rate; `memory_summary()` adds `trend`,
    `trend_delta` and `ucb_bonus` per kind.
  - `cooldown_seconds(failures)` starts at 7 days and doubles on each failed
    retry, capped at 28 days (`COOLDOWN_BACKOFF_CAP`). `cooldown_left`,
    `learn()` and `_compacted()` use the same function.
  - New check `installer_deps` compares the core and `live` dependencies in
    `pyproject.toml` with `installer-manifest.json`. New action
    `sync_installer_deps` adds missing packages, updates changed floors in
    place, keeps the manifest order and honors dry run.
- `vanta/core/agent_cli.py`: `status` prints the trend and UCB bonus.
- `tests/test_round224.py`: 9 checks for UCB scoring and exploration, trend,
  adaptive cooldown, the installer dependency check and action, and the real
  cycle.
- `tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round198.py`:
  version 0.9.23 and the new `installer_deps` check.
- `installer-manifest.json`: the real agent cycle added `pillow>=10.0` to the
  runtime dependencies, matching `pyproject.toml`.
- Version 0.9.23 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.23 and this file.
- `.agent/memory.json`: committed memory from the real cycles on the repo.

## Why

The 0.9.22 agent explored only untried kinds and used the same cooldown for
every failed retry. This round adds a UCB bonus to choose the best close lower
action, shows the trend between recent and all-time rates, backs off longer
after a failed retry, and adds a real check that caught a missing Pillow
dependency in the installer manifest.

## Agent line

- `python -m vanta agent run`: `agent: sync installer deps · hit rate 100% (4/4) · 0 blocked`
  (result: `updated installer-manifest.json (added pillow>=10.0)`; before the
  action the failing checks were `installer_deps`, `tests_cache` and
  `docs_counts`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (5/5) · 0 blocked`
  (result: `12/12 light tests passed; suite 3928 tests (3688 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (5/5) · 0 blocked`.
- `python -m vanta agent status`:
  `agent: refresh test cache · hit rate 100% (5/5) · 0 blocked`, with
  `trend steady` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round224.py`: 9 passed.
- Targeted headless tests (round 224, 223, 222, 198, release doc, README
  flags, docs numbers, brand): 79 passed, 1 skipped, 442 subtests passed
  (the skip is the measured-coverage check, which runs in CI after coverage).
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
