# Round 227: repo agent v6

## What changed

- `vanta/core/repo_agent.py`: learning and checks v6.
  - New check `memory_consistency` compares saved per-kind and per-context
    stats with the history rows and their arithmetic. When history is capped
    at 200 rows it checks arithmetic only. New action `sync_memory_stats`
    replays history to rebuild stats, contexts, streaks and best streaks,
    keeps blocks and history, honors dry run and is idempotent.
  - `context_decayed_rate(kind, context, memory)` weights one context's
    outcomes by `0.5 ** (whole_days / 7)`. `effective_rate` blends the
    all-time rate (0.35), the newest eight outcomes (0.2), the context rate
    (0.15), the decayed context rate (0.15) and the kind decayed rate (0.15).
  - `_context_summary()` adds `decayed_rate` per context; both decayed rates
    share `_weighted_laplace()`.
- `.agent/memory.json`: the real agent cycle rebuilt the stats from history,
  adding the missing `refresh_tests_cache/tests_cache` and
  `repair_memory/memory` context rows.
- `tests/test_round227.py`: 7 checks for the check and action, replay of
  failures and streaks, capped history, invalid memory, decayed context
  rates, status and the real cycle.
- `tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
  `tests/test_round225.py`, `tests/test_round226.py`, `tests/test_round198.py`:
  version 0.9.26, the new `memory_consistency` check and the new score blend.
- Version 0.9.26 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.26 and this file.

## Why

The 0.9.25 memory showed 5 tries for `refresh_tests_cache` but only 4 tries
in its `tests_cache` context, and `repair_memory` had no context row: old
entries predated context tracking. This round adds a real check and a safe
action to rebuild stats from history, and gives each context its own
time-decayed rate so stale context evidence fades out.

## Agent line

- `python -m vanta agent run`: `agent: rebuild memory stats · hit rate 100% (10/10) · 0 blocked`
  (result: `rebuilt memory stats from 9 history entries (refresh_tests_cache/tests_cache wins=4, history=5; refresh_tests_cache/tests_cache tries=4, history=5; repair_memory/memory wins=0, history=1)`).
- `python -m vanta agent run` again: `agent: refresh test cache · hit rate 100% (11/11) · 0 blocked`
  (result: `12/12 light tests passed; suite 3951 tests (3711 headless, 240 Tk-window)`).
- `python -m vanta agent run` again: `agent: nothing to do · hit rate 100% (11/11) · 0 blocked`.
- `python -m vanta agent status`: `agent: refresh test cache · hit rate 100% (11/11) · 0 blocked`,
  with `decayed`, `trend steady` and `ucb` shown for each kind.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round227.py`: 7 passed.
- Targeted headless tests: round 226 + 225 + 224 + 198 + release doc + README
  flags + brand (42 passed, 403 subtests passed), docs numbers (3 passed, 1
  skipped, 19 subtests passed), round 223 (16 passed, 11 subtests passed),
  round 222 (34 passed, 35 subtests passed).
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- `python -m pytest -q tests/test_installer.py -k manifest`: 3 passed, 20
  deselected.
- `.agent/memory.json` `last_observation.failed` is `[]`; the check reports
  `memory stats match 11 history entries`; the last two history entries are
  `sync_memory_stats` and `refresh_tests_cache`, both ok.
- The full headless suite and the release build run in GitHub Actions on the
  push and tag.
