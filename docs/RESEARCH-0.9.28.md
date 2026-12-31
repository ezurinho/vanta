# Research for round 0.9.28

Date: 2026-12-31. Scope: improving VANTA's repo agent one round after 0.9.27.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round228.py`,
`.agent/memory.json`, `README.md`, `docs/RELEASE_NOTES.md`,
`docs/RELEASES.md`, `docs/QUALITY.md`, `docs/ARCHITECTURE.md`,
`docs/FEATURES.md`, `.github/workflows/windows-release.yml`,
`scripts/headless_suite.py` and the release workflows.
A brief web search on non-stationary bandit exploration returned
Garivier and Moulines on UCB policies for non-stationary bandit problems
(arXiv:0805.3415) and Russac et al. on weighted linear bandits for
non-stationary environments (NeurIPS 2019); the result links were read, no
page was fetched. The design below comes from the repo code, the shared spec
and the simple rule that a fading action should make room for a close
alternative sooner; no outside product claim is made here.

## What the 0.9.27 agent did not do yet

| Gap | What 0.9.27 did | What can go wrong |
| --- | --- | --- |
| Release workflow asset list had no check | `release_notes_assets` and `readme_release_assets` checked the two docs, but nothing checked the Windows release workflow that actually uploads and verifies the six assets. | The workflow could upload five assets or verify five patterns while both docs still named six, and a release would ship incomplete. |
| Exploration threshold was fixed | `choose_candidate` used `EXPLORE_RATIO = 0.6` for every top kind, even when its recent rate had fallen below its all-time rate. | A top action that was trending down kept the same wide gap before the agent tried a close alternative, so a fading action could stay in charge longer. |
| Status hid the adaptive ratio | Status showed `explore_after` and `ucb_weight`, but not the lower close ratio used for a fading kind. | A person could not see why the agent tried an alternative sooner. |

## What we implemented

1. **Release workflow assets check**: `workflow_release_assets` reads
   `.github/workflows/windows-release.yml` and checks that the `$files` upload
   list names all six release assets and that the `gh release download` line
   passes a `--pattern` for each one. The setup asset accepts either
   `VANTA-Setup-$version.exe` or the `$setupName` alias the workflow already
   uses. Exact asset-name matching keeps `release-manifest.json.sig` from
   standing in for `release-manifest.json`.
2. **Sync workflow release assets action**: `sync_workflow_release_assets`
   adds missing entries to the `$files` list and missing `--pattern`
   arguments before `--dir` on the download line, keeps the rest of the file
   untouched, honors dry run and is idempotent. The 0.9.28 workflow was
   stripped of the `release-manifest.json.sig` and `LICENSE` entries before
   the first real cycle; the action added them back.
3. **Fading-kind exploration**: `explore_ratio(kind, memory)` returns
   `EXPLORE_DOWN_RATIO = 0.5` when `trend(kind, memory) == "down"` and
   `EXPLORE_RATIO = 0.6` otherwise. `choose_candidate` uses that ratio when
   the top kind already has four tries, so a close lower action can be tried
   sooner while the UCB bonus still ranks the lower actions.
4. **Status**: `status()` adds `explore_down_ratio` beside `explore_after`
   and `ucb_weight`.
5. **Docs and tests**: `tests/test_round229.py` covers the workflow check and
   action, missing workflow and missing list cases, the setup name alias,
   the fading ratio, `choose_candidate` using it, and the real cycle.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No change to the memory schema**: the trend and ratio come from the
  existing stats and history rows.
- **No external page fetched**: the web search returned result links only.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests, docs and `.agent/memory.json`.
- Web search results:
  https://arxiv.org/abs/0805.3415,
  http://papers.neurips.cc/paper/9372-weighted-linear-bandits-for-non-stationary-environments.pdf,
  https://www.emergentmind.com/topics/upper-confidence-bound-ucb-algorithm,
  https://towardsdatascience.com/the-upper-confidence-bound-ucb-bandit-algorithm-c05c2bf4c13f/
  (links only; no page fetched on 2026-12-31).
