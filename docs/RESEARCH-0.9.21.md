# Research for round 0.9.21

Date: 2026-12-29. Scope: giving VANTA its own autonomous repo agent with no
LLM, the same loop as the ezur-bot research agent: OBSERVE, DECIDE, ACT and
LEARN.

Sources read: VANTA's own code, tools, tests and docs: `tools/check_action_pins.py`,
`tools/check_workflow_hygiene.py`, `tools/check_english.py`,
`tools/check_readme_cli.py`, `tests/test_release_doc.py`,
`tests/test_docs_numbers.py`, `tests/test_readme_flags.py`,
`tests/test_brand.py`, `scripts/headless_suite.py`, `docs/QUALITY.md`,
`docs/RELEASES.md`, `docs/RELEASE_NOTES.md`, `vanta/__main__.py`,
`vanta/core/safefile.py`, `vanta/core/input.py` and
`vanta/ui/pages/settings.py`. External web search was not available this
round: the search quota was exhausted until 2026-12-30 00:00 UTC, so no
external page was fetched. The findings below come from the repo code, tests
and docs and from standard practice for rule-based agents with outcome
memory; no outside product claim is made here.

## What the code showed

| Gap | What the repo did before this round | What can go wrong |
| --- | --- | --- |
| No repo-level agent | Checks lived in separate scripts and tests: release pages, docs counts, README flags, action pins, workflow hygiene, English copy and the test suite. Nothing read them together or fixed the easy drift. | A version bump that misses one file, a new CLI command that never reaches the README or a test count that moved makes CI red and waits for a person. |
| No memory of outcomes | Every script ran on its own and forgot what it changed or what failed. | The same failing action can be retried forever, and there is no signal about which action actually works in this repo. |
| Docs test counts drift | `tests/test_docs_numbers.py` derives the real counts and fails on any stale number in README, ARCHITECTURE, QUALITY and FEATURES. | The gate is right, but the fix is manual: run the loader, find each number and edit four files. |
| Workflow hygiene is manual | `tools/check_workflow_hygiene.py` checks job timeouts, checkout credentials and the pinned linter. | Adding a job without `timeout-minutes` or a checkout without `persist-credentials: false` fails the action-pins job; the fix is a two-line edit. |
| README commands drift | `tools/check_readme_cli.py` fails when a root command is missing from the README. | A new command ships without a README line and the gate fails until a person edits the Helpers list. |
| Test result is not cached | The full suite takes minutes; the light gate modules take under a second. | An agent cycle cannot run the full suite, and without a saved light result it has no test signal at all. |
| Memory file can be damaged | There was no agent memory. | A hand-edited or half-written JSON file would crash a naive agent instead of being archived and replaced. |

## What we implemented

1. **One module, six entry points** (`vanta/core/repo_agent.py`): `observe()`
   returns the version, the saved tests result, nine real checks, the CI state
   (workflow files plus the last `gh run list` result when `gh` answers),
   recent errors from the logs and memory, dependency signals from
   `pyproject.toml` and an ISO 8601 UTC timestamp. `decide()` ranks
   candidates with `score = base * (0.25 + 0.75 * rate(kind))`, where
   `rate(kind) = (wins + 1) / (wins + losses + 2)` starts at 0.5. `act()`
   applies a candidate for real or computes it on a dry run. `learn()` writes
   the outcome to `.agent/memory.json` atomically (temp file and replace),
   caps history at 200, blocks a `(kind, context)` after two consecutive
   failures and clears the block on a success. `run_cycle()` and `status()`
   complete the shared interface.
2. **Real checks on the repo's own rules**: version consistency across
   `pyproject.toml`, `vanta/__init__.py`, `.github/version`, README badge,
   download link and install step, `SECURITY.md` and `docs/RELEASES.md`; the
   docs index (`docs/RESEARCH-<version>.md`, the round doc, release rows,
   README links, the Repo agent section); README truth (flags and commands
   against the parsers); offline action pins using
   `tools/check_action_pins.py`; workflow hygiene using
   `tools/check_workflow_hygiene.py`; the English copy check using
   `tools/check_english.py` (now importable as `check(root)`); the saved test
   cache; the docs test counts; and memory validity.
3. **Safe, idempotent actions**: `sync_version`, `sync_readme_commands`,
   `sync_docs_counts`, `fix_workflow_hygiene`, `refresh_tests_cache`,
   `repair_memory` and `compact_memory`. Each one returns
   `{ok, changed, detail}`, writes only when the content really moves, never
   deletes user data, never pushes and never publishes. Every subprocess runs
   hidden with `hidden_kwargs()`.
4. **CLI and Settings line**: `vanta/core/agent_cli.py` wires
   `python -m vanta agent run [--dry-run] [--json]`,
   `python -m vanta agent status [--json]` and
   `python -m vanta agent reset-memory`; `python -m vanta.core.repo_agent`
   runs the same commands. The Settings data card shows the one-line status
   (`agent: <last decision> · hit rate NN% (wins/tries) · N blocked`) in the
   theme's accent color, with the same fold rule as the saved line so the
   1120x700 window still fits.
5. **Tests** (`tests/test_round222.py`, 34 checks): initial rate and score
   formula; successes raise the rate and change the chosen action; two
   failures block and skip; other contexts stay free; a success clears the
   block; the 200-entry cap; persistence and status; report-line format; bad
   memory shapes; every check and action on a temporary copy of the real
   repo; dry run writing nothing; the real cycle on the repo's checks; CLI
   text and JSON; the module entry point; and the Settings agent line with
   the light palette.

## What we did not do

- **No LLM and no chatbot**: every decision is a deterministic rule plus the
  learned rate; there is no model call, no network prompt and no free text.
- **No network pin verification in `observe`**: the online
  `check_action_pins.py` gate stays in CI. The agent's offline check verifies
  full commit pins, release labels and duplicate labels; it does not call
  `git ls-remote` on every cycle.
- **No automatic release or push**: the agent fixes files in the checkout
  and writes its memory; committing, tagging and publishing stay manual.
- **No full suite inside a cycle**: `refresh_tests_cache` runs the three
  light gate modules (release doc, README flags, brand) and counts the full
  suite with the same loader the docs test uses; the full suite stays CI's
  job.
- **No new external sources**: web search was unavailable this round, as
  noted above.

## Sources

- Repository code, tools, tests and docs named in this file (`vanta/core/`,
  `tools/`, `tests/`, `scripts/headless_suite.py`, `docs/`).
- No external URL was fetched on 2026-12-29; the web search quota was
  exhausted until 2026-12-30 00:00 UTC.
