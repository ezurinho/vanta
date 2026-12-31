# Research for round 0.9.23

Date: 2026-12-30. Scope: improving VANTA's repo agent one round after 0.9.22.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `installer.py`,
`installer-manifest.json`, `pyproject.toml`, `tools/check_commit_trailers.py`,
`tools/check_readme_cli.py`, `tools/check_english.py`,
`tools/check_action_pins.py`, `tools/check_workflow_hygiene.py`, `.gitignore`,
`docs/QUALITY.md`, `docs/ARCHITECTURE.md`, `docs/FEATURES.md`,
`docs/RELEASES.md`, `docs/RELEASE_NOTES.md`, `scripts/headless_suite.py` and
the release workflows. A web search was tried for the UCB1 formula and
exponential backoff, but the shared daily quota was already used by the other
threads, so no page was fetched this round. The design below comes from the
repo code, the shared spec and standard practice for rule-based agents with
outcome memory; no outside product claim is made here.

## What the 0.9.22 agent did not do yet

| Gap | What 0.9.22 did | What can go wrong |
| --- | --- | --- |
| Exploration only tried untried kinds | After four tries, `choose_candidate` only looked at lower kinds with zero tries and picked the first close one in score order. | A lower kind with a few tries could never be explored, and among close untried kinds the highest base was not chosen with an uncertainty bonus. |
| No trend in status | Status showed the all-time rate and the recent rate as two numbers. | A person reading status had to subtract them to see whether an action is getting better or worse. |
| Fixed cooldown | Every blocked action rested for the same 7 days, even after a failed retry. | An action that keeps failing on a real environment problem came back every week forever. |
| Installer manifest drift | Nothing compared `installer-manifest.json` dependencies with `pyproject.toml`. | The embedded installer installed only the manifest list, which was missing `pillow>=10.0` while the live extra and OCR/overlay code need Pillow. |

## What we implemented

1. **UCB exploration**: `ucb_bonus(kind, memory)` is
   `sqrt(2 * ln(total_tries + 2) / (tries + 1))` and `ucb_score` adds
   `UCB_WEIGHT = 0.06` times the candidate base times that bonus. After the
   top kind has `EXPLORE_AFTER = 4` tries, `choose_candidate` considers lower
   kinds that are close in score (at least `EXPLORE_RATIO = 0.6` of the top)
   or have a higher UCB score, then picks the one with the highest UCB score.
   This keeps the shared score formula unchanged while using the uncertainty
   bonus only to choose what to explore.
2. **Trend in status**: `trend_delta(kind, memory)` is the recent window rate
   minus the all-time Laplace rate; `trend` names `up`, `down` or `steady`
   with `TREND_EPSILON = 0.05`. `memory_summary` includes `trend`,
   `trend_delta` and `ucb_bonus` per kind, and `vanta agent status` prints
   the trend and the UCB bonus beside confidence and streak.
3. **Adaptive cooldown**: `cooldown_seconds(failures)` starts at 7 days for
   two failures and doubles for each failed retry, capped at 28 days
   (`COOLDOWN_BACKOFF_CAP = 4`). `cooldown_left`, `learn` and memory
   compaction all use the same function, so a retry that fails stays blocked
   longer while a success still clears the block.
4. **New check and action**: `installer_deps` reads the core and `live`
   dependencies from `pyproject.toml`, skips the `tomli` marker for Python
   3.11 and newer, and checks that `installer-manifest.json` lists each one
   with the same spec. `sync_installer_deps` updates changed floors in place,
   appends missing packages and keeps the manifest order, honoring dry run
   and staying idempotent. The real repo check found `pillow>=10.0` missing
   from the manifest; the first real cycle added it.
5. **Faster observation**: `_installer_deps_check` reuses the per-cycle read
   cache for `pyproject.toml` and `installer-manifest.json`, and the new
   check does no subprocess call.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No extra installer change**: the action updates the manifest only; the
  installer's own runtime probe was left as it was so the change stays small
  and testable.
- **No external source**: the shared web search quota was exhausted when this
  round tried it; no page was fetched on 2026-12-30.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests and docs named in this file.
- No external URL was fetched on 2026-12-30.
