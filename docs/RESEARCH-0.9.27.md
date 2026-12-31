# Research for round 0.9.27

Date: 2026-12-31. Scope: improving VANTA's repo agent one round after 0.9.26.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round227.py`,
`.agent/memory.json`, `README.md`, `docs/RELEASE_NOTES.md`,
`docs/RELEASES.md`, `docs/QUALITY.md`, `docs/ARCHITECTURE.md`,
`docs/FEATURES.md`, `scripts/headless_suite.py` and the release workflows.
A web search for failure streak penalties and agent evaluation metrics
returned general agent evaluation guides (Medium, AI Workforce, AI
Accelerator Institute, Skan.ai and a task success rate article); no page was
fetched this round. The design below comes from the repo code, the shared
spec and the simple rule that a live failure streak should lower a score
until a success clears it; no outside product claim is made here.

## What the 0.9.26 agent did not do yet

| Gap | What 0.9.26 did | What can go wrong |
| --- | --- | --- |
| README release line had no check | `release_notes_assets` checked `docs/RELEASE_NOTES.md`, but nothing checked the top `Release [<version>]` paragraph in `README.md`. | The GitHub front page could publish a release summary without the six asset names, or name an old installer, while the notes stayed correct. |
| Failure streak did not lower the score | The failure streak was tracked and shown in status, and the recent, context and decayed rates reacted to losses. | A context on a live failure streak still carried a score close to a clean context with the same counts, so the agent could retry a failing action sooner than it should. |
| Status hid the penalty | Per-context rows showed rate, decayed rate, confidence, streak and best streak. | A person could not see how much the live streak lowered the context's score. |

## What we implemented

1. **README release assets check**: `readme_release_assets` finds the top
   `Release [<version>]` paragraph in `README.md` and checks that all six
   release assets are named there with exact asset-name matching, so
   `release-manifest.json.sig` never stands in for `release-manifest.json`.
   The 0.9.27 README paragraph was written without the assets sentence; the
   first real cycle added it.
2. **Sync README release assets action**: `sync_readme_release_assets`
   replaces a partial `Assets:` sentence with the full backticked list or
   appends it at the end of the top release paragraph, keeps older release
   lines untouched, honors dry run and is idempotent.
3. **Failure streak penalty**: `streak_penalty(kind, context, memory)`
   subtracts `0.05` per live failure in that context, capped at `0.15`.
   `effective_rate` subtracts the penalty after the blend (never below zero)
   and a success resets the streak, so the penalty clears with it. Fresh
   histories with no streak still match the shared Laplace formula exactly.
4. **Status**: per-context rows add `streak_penalty` beside `streak` and
   `decayed_rate`.
5. **Docs and tests**: `tests/test_round228.py` covers the README check and
   action, partial and missing cases, exact asset matching, streak penalty
   values, resets, effective score and status, and the real cycle.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No change to the memory schema**: streak and streak_penalty come from the
  existing context rows and history.
- **No external page fetched**: the web search returned result links only.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests, docs and `.agent/memory.json`.
- Web search results:
  https://medium.com/online-inference/ai-agent-evaluation-metrics-strategies-and-best-practices-8a00a5b17377,
  https://www.aiworkforce.co.uk/blogs/ai-agent-kpis,
  https://www.aiacceleratorinstitute.com/your-guide-to-ai-agent-evaluation-metrics-methods-and-best-practices/,
  https://www.skan.ai/blogs/process-metrics-for-ai-agents
  (links only; no page fetched on 2026-12-31).
