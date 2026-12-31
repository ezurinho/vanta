# Research for round 0.9.26

Date: 2026-12-31. Scope: improving VANTA's repo agent one round after 0.9.25.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round226.py`,
`.agent/memory.json`, `docs/RELEASE_NOTES.md`, `docs/RELEASES.md`,
`docs/QUALITY.md`, `docs/ARCHITECTURE.md`, `docs/FEATURES.md`,
`scripts/headless_suite.py` and the release workflows. A web search for
discounted context-specific rates in non-stationary bandits returned an
arXiv paper on discounted nonstationary generalized linear bandits, the PMC
paper "Action Centered Contextual Bandits" (2017), a ResearchGate paper on
contextual bandits in a non-stationary environment and a 2025 MDPI paper on
Thompson sampling for non-stationary bandits; no page was fetched this
round. The design below comes from the repo code, the shared spec and the
standard idea of discounting old evidence per context; no outside product
claim is made here.

## What the 0.9.25 agent did not do yet

| Gap | What 0.9.25 did | What can go wrong |
| --- | --- | --- |
| Saved stats could drift from history | `memory_validity` checked only the shape of `.agent/memory.json`; nothing compared per-kind and per-context counts with the history rows. | Old entries written before context tracking left `refresh_tests_cache` with 5 tries but 4 context tries, and `repair_memory` with no context row. The learned rates and status were built on numbers that no longer matched the log. |
| Context rate ignored age | `context_rate` used the all-time Laplace rate for one `(kind, context)` pair; only the kind rate had a time-decayed part. | A context that failed weeks ago kept its full penalty even after a clean streak, while a stale success kept its full reward. |
| Status hid context decay | Per-context rows showed rate, confidence, streak and best streak only. | A person could not see how much old outcomes pulled a context's rate down. |

## What we implemented

1. **Memory consistency check**: `memory_consistency` compares every saved
   per-kind and per-context win, loss and try count with the history rows and
   checks that wins plus losses equal tries and that context tries do not
   exceed the kind tries. When the history is capped at 200 rows, it checks
   only arithmetic, because older totals can no longer be rebuilt from the
   newest rows. The real repo check found the two context gaps named above.
2. **Rebuild memory stats action**: `sync_memory_stats` replays the history
   rows in order to rebuild stats, contexts, failure streaks and best streaks
   exactly as `learn` records them. It keeps blocks and history, honors dry
   run, is idempotent and refuses to rebuild when history is capped. The
   first real cycle fixed the two real context gaps.
3. **Decayed context rate**: `context_decayed_rate(kind, context, memory)`
   weights only that context's history rows by `0.5 ** (whole_days / 7)`.
   `effective_rate` now blends the all-time rate (0.35), the newest eight
   outcomes (0.2), the context rate (0.15), the decayed context rate (0.15)
   and the kind decayed rate (0.15). Fresh outcomes still match the shared
   Laplace value exactly.
4. **Status**: per-context rows add `decayed_rate`, and the shared half-life
   helper is reused by both decayed rates.
5. **Docs and tests**: `tests/test_round227.py` covers the check, the action,
   replay of failures and streaks, capped history, invalid memory, decayed
   context rates, status and the real cycle.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No change to the memory schema**: stats, blocked and history keep the
  same shape; the new check only compares them.
- **No external page fetched**: the web search returned result links only.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests, docs and `.agent/memory.json`.
- Web search results:
  https://arxiv.org/abs/2605.25590,
  https://pmc.ncbi.nlm.nih.gov/articles/PMC5719505/,
  https://www.researchgate.net/publication/325358638_Learning_Contextual_Bandits_in_a_Non-stationary_Environment,
  https://www.mdpi.com/1099-4300/27/1/51
  (links only; no page fetched on 2026-12-31).
