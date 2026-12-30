# Round 223: sharper repo agent

## What changed

- `vanta/core/repo_agent.py`: learning v2.
  - `recent_rate(kind, memory)` reads the newest 8 outcomes; `context_rate`
    reads the exact `(kind, context)` pair; `effective_rate` blends all-time
    (0.4), recent (0.2) and context (0.4). `rate(kind)` keeps the shared
    Laplace formula.
  - Stats rows keep per-kind and per-context `streak` and `best_streak`;
    a success resets the streak. `confidence` (`tries / (tries + 2)`) and
    `confidence_level` (`none`, `low`, `medium`, `high`) show in `status()`
    and the CLI.
  - A blocked `(kind, context)` now rests for a 7-day cooldown
    (`BLOCK_COOLDOWN_S`) with `cooldown_until`; after the cooldown it can be
    retried, a failed retry starts a new cooldown, a success clears the block.
  - `choose_candidate` skips blocked actions and explores a lower untried
    action once when the top available kind already has 4 tries and the lower
    candidate scores at least 60% of it. History rows record `explored`.
  - New checks: `readme_cli` (every visible CLI flag is in the README),
    `commit_trailers` (last 50 commits have no tool trailers and use the
    ezurinho author) and `agent_ignore` (`.gitignore` covers local agent
    state and keeps `memory.json` tracked).
  - New actions: `sync_readme_flags` (adds missing flags to the README
    Command-line options section) and `fix_gitignore` (adds the specific
    ignore rules and removes a broad `.agent/` ignore).
  - Observation reads each file once per cycle through a read cache, shares
    one CLI flag map between `readme_truth` and `readme_cli`, uses one
    `git log` call for the commit check and caches the GitHub remote slug.
- `vanta/core/agent_cli.py`: `status` prints confidence, recent rate, streak
  and the blocked action's retry time.
- `tests/test_round223.py`: 16 checks for context rates, recency, streaks,
  cooldown retries, exploration, confidence, memory validation, the new
  checks and actions, the read cache and the real cycle.
- `tests/test_round222.py`, `tests/test_round198.py`: version 0.9.22 and the
  new checks in the observation.
- Version 0.9.22 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.22 and this file.
- `.agent/memory.json`: committed memory from the real cycle on the repo.

## Why

The 0.9.21 agent learned one rate per action kind and blocked a failing
action forever. This round makes the learning sharper without breaking the
shared interface: context-aware and recency-weighted rates react faster, the
failure streak and confidence make the memory readable, a cooldown lets a
one-time failure recover, and exploration gives an untried action a chance.
The new checks cover real gates the agent could not see before (README flag
coverage, commit trailers, agent ignore rules), and observation does less
repeated work per cycle.

## Agent line

- `python -m vanta agent run`: `agent: refresh test cache · hit rate 100% (3/3) · 0 blocked`
  (12/12 light tests passed; suite 3919 tests: 3679 headless, 240 Tk-window).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (3/3) · 0 blocked`.
- `python -m vanta agent status`:
  `agent: refresh test cache · hit rate 100% (3/3) · 0 blocked`.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round223.py`: 16 passed, 7 subtests passed.
- `python -m pytest -q tests/test_round222.py tests/test_round198.py
  tests/test_release_doc.py tests/test_readme_flags.py tests/test_brand.py
  tests/test_docs_numbers.py`: 54 passed, 1 skipped, 426 subtests passed
  (the skip is the measured-coverage check, which runs in CI after coverage).
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag (light mode on the device: no heavy builds or full suites
  locally).
