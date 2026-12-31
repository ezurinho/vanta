# Research for round 0.9.24

Date: 2026-12-31. Scope: improving VANTA's repo agent one round after 0.9.23.

Sources read: the shared repo agent spec
(`C:/Users/Administrator/.capy/work/agent_spec.md`), VANTA's own code and
docs: `vanta/core/repo_agent.py`, `vanta/core/agent_cli.py`,
`tests/test_round222.py`, `tests/test_round223.py`, `tests/test_round224.py`,
`installer.py`, `installer-manifest.json`, `pyproject.toml`,
`tools/check_commit_trailers.py`, `tools/check_readme_cli.py`,
`tools/check_english.py`, `tools/check_action_pins.py`,
`tools/check_workflow_hygiene.py`, `.gitignore`, `docs/QUALITY.md`,
`docs/ARCHITECTURE.md`, `docs/FEATURES.md`, `docs/RELEASES.md`,
`docs/RELEASE_NOTES.md`, `scripts/headless_suite.py` and the release
workflows. A web search for the UCB1 rule and fallback behavior returned the
Wikipedia "Multi-armed bandit" page and a GeeksforGeeks explainer; no page
was fetched this round. The design below comes from the repo code, the shared
spec and standard practice for rule-based agents with outcome memory; no
outside product claim is made here.

## What the 0.9.23 agent did not do yet

| Gap | What 0.9.23 did | What can go wrong |
| --- | --- | --- |
| Installer probe drift | `installer_deps` compared `installer-manifest.json` with `pyproject.toml`, but nothing checked the runtime probe in `installer.py`. | The probe imported `numpy`, `onnxruntime`, `mss`, `cv2` and `tkinter` only; Pillow and psutil were installed but never verified, so a broken wheel could pass the installer check. |
| Blocked fallback ignored UCB | When the top action was blocked, `choose_candidate` took the next available candidate in score order. | A lower untried action with a better uncertainty bonus could sit behind a tried action, so the fallback did not learn as much as it could. |
| Expired blocks lingered | `memory_summary` hid blocks whose cooldown ended, but memory kept them and status had no retry-ready list. | A blocked action that was never picked again left a dead entry in `.agent/memory.json` forever. |
| Context rows had no confidence | Per-context rows showed wins, losses, tries, rate, streak and last. | A person could not tell a two-try context from a ten-try context at a glance. |

## What we implemented

1. **Installer probe check and action**: `installer_probe` reads the module
   list from `installer.py::_verify_runtime` and compares it with the
   manifest packages through `INSTALLER_MODULES` (`numpy`, `psutil`,
   `onnxruntime`, `mss`, `opencv-python -> cv2`, `pillow -> PIL`).
   `sync_installer_probe` appends missing modules to the import line in
   place, keeps the existing order and print line, honors dry run and is
   idempotent. The real repo check found `psutil` and `PIL` missing; the first
   real cycle added them.
2. **UCB fallback when the top is blocked**: `choose_candidate` now picks the
   available candidate with the best `ucb_score` when the ranked top is
   blocked, instead of taking the first available one. This keeps the shared
   score formula unchanged and gives the uncertainty bonus a say in recovery
   after a block.
3. **Retry-ready and expired block cleanup**: `memory_summary` now returns a
   `retry_ready` list for blocks whose cooldown ended, and the CLI prints
   `ready to retry: ...` for them. `_memory_needs_compaction` sees expired
   blocks and `_compacted` drops them, so the existing `compact_memory`
   action cleans them up.
4. **Per-context confidence**: `_context_summary` adds `confidence`
   (`tries / (tries + 2)`), `confidence_level` and `best_streak` beside the
   rate and streak.
5. **Faster observation**: `_installer_probe_check` reuses the per-cycle read
   cache for `installer.py`, `pyproject.toml` and `installer-manifest.json`,
   with no subprocess call.

## What we did not do

- **No LLM and no network prompt**: every decision is still a deterministic
  rule plus the learned rates.
- **No change to the installer runtime code**: only the import probe line is
  extended; the install steps stay the same.
- **No external page fetched**: the web search returned result links only.

## Sources

- Shared spec: `C:/Users/Administrator/.capy/work/agent_spec.md`.
- Repository code, tools, tests and docs named in this file.
- Web search results: https://en.wikipedia.org/wiki/Multi-armed_bandit and
  https://www.geeksforgeeks.org/machine-learning/multi-armed-bandit-problem-in-reinforcement-learning/
  (links only; no page fetched on 2026-12-31).
