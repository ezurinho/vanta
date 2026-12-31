# Research for round 0.9.25

Date: 2026-12-31. Scope: improving VANTA's repo agent one round after 0.9.24.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
`tests/test_round225.py`, `docs/RELEASE_NOTES.md`, `docs/RELEASES.md`,
`docs/QUALITY.md`, `docs/ARCHITECTURE.md`, `docs/FEATURES.md`,
`scripts/headless_suite.py` and the release workflows. A web search for
exponential decay and half-life weighting in non-stationary bandits returned
the PMC paper "Non Stationary Multi-Armed Bandit: Empirical Evaluation of a
..." (2021), the Stanford GSB page on stochastic bandits with non-stationary
rewards, a Stack Exchange question on weighted averages in a non-stationary
bandit and the Sutton and Barto chapter summary; no page was fetched this
round. The design below comes from the repo code, the shared spec and the
standard half-life weighting idea; no outside product claim is made here.

## What the 0.9.24 agent did not do yet

| Gap | What 0.9.24 did | What can go wrong |
| --- | --- | --- |
| Old outcomes kept full weight | `effective_rate` blended the all-time Laplace rate, the newest eight outcomes and the exact context rate. | A win from weeks ago counted the same as a win from today in the all-time and context parts, so a kind that stopped working kept a high score for too long. |
| Release assets could drift from the notes | `docs/RELEASE_NOTES.md` listed the release assets by hand; no check compared the top section with the six files the release workflow uploads. | A new release could publish with notes that miss an asset or name the wrong installer version, and the agent could not fix it. |
| Status did not show decay | `status()` showed the all-time rate, recent rate, trend and confidence. | A person could not see how much older outcomes were pulling a kind's score down. |

## What we implemented

1. **Time-decayed rate**: `decayed_rate(kind, memory)` weights every
   history outcome by `0.5 ** (whole_days / half_life_days)` with
   `DECAY_HALF_LIFE_DAYS = 7`. Today's outcomes count at full weight, a
   week-old outcome counts half and a row with no readable timestamp counts
   at full weight. Whole days keep today's fresh outcomes at exactly full
   weight, so a short history still matches the shared Laplace formula
   exactly. `effective_rate` now blends the all-time rate (0.35), the newest
   eight outcomes (0.2), the exact context rate (0.3) and the decayed rate
   (0.15).
2. **Decayed rate in status**: `memory_summary()` adds `decayed_rate` per
   kind, `status()` adds `decay_half_life_days`, and `vanta agent status`
   prints `decayed` beside the recent rate.
3. **Release notes assets check and action**: `release_notes_assets` reads
   the top `# VANTA <version>` section of `docs/RELEASE_NOTES.md` and checks
   that all six release assets are named there with exact asset-name
   matching, so `release-manifest.json.sig` never stands in for
   `release-manifest.json`. `sync_release_notes_assets` replaces a partial
   `- Assets:` line with the full list or appends one at the end of the top
   section, keeps older sections untouched, honors dry run and is idempotent.
   The real repo check found the new 0.9.25 section without the assets line;
   the first real cycle added it.
4. **Docs and tests**: `tests/test_round226.py` covers the decayed rate,
   status and CLI output, exact asset matching, the check and action, missing
   heading and file cases, and the real cycle.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No change to the release workflow**: the six assets stay the same; only
  the notes check and sync are new.
- **No external page fetched**: the web search returned result links only.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests and docs named in this file.
- Web search results:
  https://pmc.ncbi.nlm.nih.gov/articles/PMC8004723/,
  https://www.gsb.stanford.edu/faculty-research/publications/stochastic-multi-armed-bandit-problem-non-stationary-rewards,
  https://ai.stackexchange.com/questions/5057/what-is-a-weighted-average-in-a-non-stationary-k-armed-bandit-problem
  (links only; no page fetched on 2026-12-31).
