# Round 222: the repo agent

## What changed

- `vanta/core/repo_agent.py`: new module with the shared interface:
  `observe()`, `decide()`, `act()`, `learn()`, `run_cycle()` and `status()`
  plus `reset_memory()`, `ui_line()` and `report_line()`. `observe()` reads
  the version files, docs index, README truth, offline action pins, workflow
  hygiene, the English copy check, the saved test cache, docs test counts,
  dependency signals, recent log errors and the memory. `decide()` ranks
  candidates with `base * (0.25 + 0.75 * rate(kind))`. `act()` applies the
  action for real or computes a dry run. `learn()` writes
  `.agent/memory.json` atomically, blocks a `(kind, context)` after two
  consecutive failures and clears the block on a success.
- `vanta/core/repo_agent.py`: seven actions: `sync_version`,
  `sync_readme_commands`, `sync_docs_counts`, `fix_workflow_hygiene`,
  `refresh_tests_cache`, `repair_memory` and `compact_memory`. All are
  idempotent, safe and hidden (`hidden_kwargs()` for every subprocess).
- `vanta/core/agent_cli.py`: `vanta agent run [--dry-run] [--json]`,
  `vanta agent status [--json]` and `vanta agent reset-memory`;
  `python -m vanta.core.repo_agent` runs the same commands.
- `vanta/__main__.py`: `agent` is a root command and dispatches to
  `agent_cli.main`.
- `vanta/ui/pages/settings.py`: the data card shows the agent line
  (`agent: <last decision> · hit rate NN% (wins/tries) · N blocked`) in the
  theme accent color. It shares the saved line's quiet block so the data
  card folds both together before the minimum window cuts them; the light
  and dark palettes both use the live `T.ACCENT`.
- `tools/check_english.py`: the copy check is now `check(root)` and
  `clean_files(root)` with `main()` keeping the same CLI output and exit
  codes, so the agent can call it in-process.
- `tests/test_round222.py`: 34 checks across learning, checks, actions,
  dry run, the real cycle, CLI, module entry point and the Settings line.
- `.agent/memory.json`: committed memory from real cycles on the repo.
- `.gitignore`: ignores the test cache, memory archives and corrupt copies.
- Version 0.9.21 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.21 and this file.

## Why

Every repo now gets one autonomous agent with no LLM, following the same
pattern as the ezur-bot research agent. VANTA already had strong separate
gates (release doc, docs numbers, README flags, action pins, workflow
hygiene, English copy, the test suite), but nothing read them together,
fixed the mechanical drift or remembered what worked. The repo agent closes
that loop: it observes the real checks, ranks safe actions with learned
success rates, fixes the best one, and saves every outcome so an action that
fails twice is left alone and the hit rate moves with real results.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round222.py`: 34 passed, 22 subtests
  passed.
- Targeted suites: `tests/test_round222.py`, `tests/test_release_doc.py`,
  `tests/test_readme_flags.py`, `tests/test_brand.py`, `tests/test_round221.py`
  passed (97 tests, 419 subtests). `tests/test_docs_numbers.py` passed (one
  skip for measured coverage). `tests/test_round216.py` passed (30 tests).
  Windowed modules (`tests/test_ui_app.py`, `tests/test_ui_mode.py`) were not
  opened for the zero-window rule; their headless checks and the round 222
  tests cover the new label.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_workflow_hygiene.py`, `python tools/check_action_pins.py
  --self-test`, `python tools/check_commit_trailers.py --self-test`: green.
- The full headless suite and the module-by-module run were checked on the
  repo; the only failures outside this round's pin update were subprocess
  start errors (`0xC0000142`) and one 50 ms frame budget timeout from the
  loaded machine, and the affected modules pass when run directly.
  `tests/test_round198.py` was updated to pin 0.9.21.
