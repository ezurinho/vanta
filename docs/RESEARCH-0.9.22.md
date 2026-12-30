# Research for round 0.9.22

Date: 2026-12-30. Scope: making VANTA's repo agent learn better and work
faster, one round after it first shipped in 0.9.21.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tools/check_commit_trailers.py`,
`tools/check_readme_cli.py`, `tools/check_english.py`, `tools/check_action_pins.py`,
`tools/check_workflow_hygiene.py`, `.gitignore`, `docs/QUALITY.md`,
`docs/ARCHITECTURE.md`, `docs/FEATURES.md`, `docs/RELEASES.md`,
`docs/RELEASE_NOTES.md`, `scripts/headless_suite.py` and the release workflow.
A web search was tried for bandit exploration and recency weighting, but the
shared daily quota was already used by the other threads, so no external page
was fetched this round. The design below comes from the repo code, the shared
spec and standard practice for rule-based agents with outcome memory; no
outside product claim is made here.

## What the 0.9.21 agent did not do yet

| Gap | What 0.9.21 did | What can go wrong |
| --- | --- | --- |
| One rate per kind | `rate(kind)` pooled every context of an action. | Two failures on one workflow file lowered the score for every other workflow file, even a clean one. |
| No recency | The Laplace rate used all outcomes forever. | An action that stopped working kept a high rate for many cycles. |
| No stored streak | Consecutive failures were counted from history only when a loss happened. | Status could not show how close an action is to a block, or the best failure streak. |
| Permanent block | A blocked `(kind, context)` stayed blocked until a success, which the agent never tried. | A one-time environment error (disk full, locked file) blocked a real fix forever. |
| No exploration | The top available candidate always won. | A lower-ranked fix that was never tried never got a chance to prove its rate. |
| No confidence | Status showed wins, tries and rate only. | One lucky win looked the same as ten wins. |
| Repeated reads | `observe()` read `README.md` and the version files several times and parsed the CLI sources twice. | Every cycle repeated the same disk work and AST parses. |
| Missing checks | No check for README flag coverage, commit trailers or the agent ignore rules. | A new visible CLI flag could ship without a README line; a tool trailer could slip into a commit; a broad `.agent/` ignore could hide `memory.json`. |

## What we implemented

1. **Context-aware rates**: `context_rate(kind, context, memory)` is a
   Laplace rate over that exact `(kind, context)` pair. Each stats row keeps a
   `contexts` map with wins, losses, tries, streak and best streak.
2. **Recency window**: `recent_rate(kind, memory)` is a Laplace rate over the
   newest `RECENT_WINDOW = 8` outcomes of the kind. `effective_rate` blends
   the all-time rate (0.4), the recent rate (0.2) and the context rate (0.4).
   With one context and at most eight outcomes the three values are equal, so
   the score still matches the shared `base * (0.25 + 0.75 * rate)` formula.
   `rate(kind, memory)` keeps the exact shared Laplace formula.
3. **Failure streak and confidence**: every outcome updates a per-kind and
   per-context `streak` and `best_streak`; a success resets the streak to
   zero. `confidence(kind)` is `tries / (tries + 2)` and `confidence_level`
   names `none`, `low`, `medium` or `high`. `status()` and the CLI print
   confidence, recent rate, streak and the context rows.
4. **Cooldown**: a blocked entry now stores `cooldown_until` and rests for
   `BLOCK_COOLDOWN_S = 7 days`. `is_blocked` respects the cooldown, so the
   action is free to retry after it; a retry that fails starts a new cooldown
   with the next failure count, and a success removes the block. Old entries
   with an unreadable `since` stay blocked, so old memory keeps its meaning.
5. **Exploration**: `choose_candidate` picks the best available action. A
   blocked top action is skipped for the next available one. When the top
   available kind already has `EXPLORE_AFTER = 4` tries and a lower untried
   kind scores at least `EXPLORE_RATIO = 0.6` of the top, the lower one is
   tried once so its real rate can be learned. History rows record `explored`.
6. **New checks and actions**: `readme_cli` checks that every visible CLI
   flag (skipping subcommand-only and `argparse.SUPPRESS` flags) is named in
   the README, and `sync_readme_flags` adds missing flags to the Command-line
   options section. `commit_trailers` checks the last 50 commits with the
   pure helpers from `tools/check_commit_trailers.py` (one `git log` call).
   `agent_ignore` checks that `.gitignore` covers local agent state and does
   not hide `memory.json`; `fix_gitignore` adds the specific rules and
   removes a broad `.agent/` ignore. All actions are safe, idempotent and
   honor dry run.
7. **Faster observation**: a per-cycle read cache reads each file once and
   is shared by the version, docs index, README, dependency and ignore
   checks; the CLI flag map is parsed once and shared by `readme_truth` and
   `readme_cli`; the GitHub remote slug is cached per checkout and the `gh`
   call has a 5 second timeout.

## What we did not do

- **No LLM and no network prompt**: every decision is a deterministic rule
  plus the learned rates.
- **No history rewrite**: `commit_trailers` reports a bad trailer or foreign
  author but never amends commits, because rewriting pushed history is not a
  safe automatic action.
- **No external source**: the shared web search quota was exhausted when this
  round tried it; no page was fetched on 2026-12-30.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests and docs named in this file.
- No external URL was fetched on 2026-12-30.
