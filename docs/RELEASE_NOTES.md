# VANTA 0.9.28

Repo agent v8: release workflow assets check and fading-kind exploration.

- **Release workflow assets check and action**: `workflow_release_assets` checks that `.github/workflows/windows-release.yml` publishes and verifies all six release assets with exact names (the setup asset may use `$version` or `$setupName`). New action `sync_workflow_release_assets` adds missing entries to the `$files` list and missing `--pattern` arguments to the download line, honors dry run and is idempotent. The real repo check found the workflow without the `release-manifest.json.sig` and `LICENSE` entries; the first real cycle added them.
- **Fading-kind exploration**: `explore_ratio(kind, memory)` drops the close-action threshold from `0.6` to `0.5` when the top kind trends down, so `choose_candidate` tries a close alternative sooner. Status adds `explore_down_ratio`.
- **Tests**: `tests/test_round229.py` (7 checks). Docs counts updated (3965 tests, 3725 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.28.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.27

Repo agent v7: README release assets check and failure streak penalty.

- **README release assets check and action**: `readme_release_assets` checks that the top `Release [<version>]` paragraph in `README.md` names all six release assets with exact asset-name matching. New action `sync_readme_release_assets` replaces a partial `Assets:` sentence or appends the full one at the end of the paragraph, keeps older release lines untouched, honors dry run and is idempotent. The real repo check found the 0.9.27 README release line without the assets sentence; the first real cycle added it.
- **Failure streak penalty**: `streak_penalty(kind, context, memory)` subtracts `0.05` per live failure in a context, capped at `0.15`; `effective_rate` applies it and a success resets the streak and the penalty. Status per-context rows add `streak_penalty`.
- **Tests**: `tests/test_round228.py` (7 checks). Docs counts updated (3958 tests, 3718 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.27.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.26

Repo agent v6: memory consistency check and decayed context rates.

- **Memory consistency check and action**: `memory_consistency` compares the saved per-kind and per-context stats with the history rows and their arithmetic. The real check found `refresh_tests_cache/tests_cache` and `repair_memory/memory` missing context counts from older entries. New action `sync_memory_stats` replays the history to rebuild stats, contexts, streaks and best streaks, preserves blocks and history, honors dry run and is idempotent. When history is capped at 200, the check verifies arithmetic only and the action refuses to rebuild all-time totals.
- **Decayed context rate**: `context_decayed_rate()` weights one context's outcomes by `0.5 ** (whole_days / 7)`; `effective_rate` now blends the all-time rate (0.35), the newest eight outcomes (0.2), the context rate (0.15), the decayed context rate (0.15) and the kind decayed rate (0.15). A stale context fades out while fresh outcomes still match the shared Laplace value exactly.
- **Status**: per-context rows add `decayed_rate`.
- **Tests**: `tests/test_round227.py` (7 checks). Docs counts updated (3951 tests, 3711 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.26.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.25

Repo agent v5: time-decayed rates and the release notes assets check.

- **Time-decayed rate**: `decayed_rate(kind, memory)` weights each history outcome by `0.5 ** (whole_days / half_life_days)` with `DECAY_HALF_LIFE_DAYS = 7`, so today's outcomes keep full weight, a week-old outcome counts half and a row with no readable timestamp counts at full weight. `effective_rate` now blends the all-time Laplace rate (0.35), the newest eight outcomes (0.2), the exact context rate (0.3) and the decayed rate (0.15); a short history from today still matches the shared Laplace value exactly.
- **Decayed rate in status**: `memory_summary()` and `status()` add `decayed_rate` per kind and `decay_half_life_days`, and `vanta agent status` prints `decayed` beside the recent rate.
- **Release notes assets check and action**: `release_notes_assets` checks that the top `# VANTA <version>` section of `docs/RELEASE_NOTES.md` lists all six release assets, matching exact asset names. New action `sync_release_notes_assets` replaces a partial `- Assets:` line or appends a full one at the end of the top section, keeps older sections untouched, honors dry run and is idempotent.
- **Tests**: `tests/test_round226.py` (8 checks). Docs counts updated (3944 tests, 3704 headless, 240 Tk-window).

- Assets: VANTA.exe, VANTA-Setup-0.9.25.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.24

Repo agent v4: installer runtime probe, UCB fallback, retry-ready and context confidence.

- **Installer probe check and action**: `installer_probe` checks that the runtime probe in `installer.py::_verify_runtime` imports every package listed in `installer-manifest.json` (`numpy`, `psutil`, `onnxruntime`, `mss`, `opencv-python -> cv2`, `pillow -> PIL`). The real repo check found `psutil` and `PIL` missing; `sync_installer_probe` adds them to the import line in place, keeps the existing order and print line, honors dry run and is idempotent.
- **UCB fallback**: when the top ranked action is blocked, `choose_candidate()` now picks the available action with the best UCB score instead of the first available one.
- **Retry-ready and expired blocks**: `memory_summary()` returns a `retry_ready` list for blocks whose cooldown ended and `vanta agent status` prints them. Memory compaction drops expired blocks.
- **Per-context confidence**: per-context rows in `status()` now include `confidence`, `confidence_level` and `best_streak`.
- **Tests**: `tests/test_round225.py` (8 checks). Docs counts updated (3936 tests, 3696 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.24.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.23

Repo agent v3: UCB exploration, trend, adaptive cooldown and installer dependency sync.

- **UCB exploration**: `ucb_bonus(kind, memory)` is `sqrt(2 * ln(total + 2) / (tries + 1))`; `ucb_score` adds `UCB_WEIGHT = 0.06` times the candidate base times that bonus. When the top kind already has four tries, `choose_candidate()` looks at lower kinds that are close in score or have a higher UCB score and tries the best one once, so a lower action with a few tries can still prove its rate. The shared score formula is unchanged.
- **Trend in status**: `trend(kind, memory)` compares the recent window rate with the all-time Laplace rate and names `up`, `down` or `steady` (`TREND_EPSILON = 0.05`). `status()` and `vanta agent status` print the trend, `trend_delta` and the UCB bonus beside confidence, recent rate and streak.
- **Adaptive cooldown**: a blocked `(kind, context)` starts with a 7-day cooldown; each failed retry doubles it, capped at 28 days (`COOLDOWN_BACKOFF_CAP = 4`). A success still clears the block and resets the streak.
- **Installer dependency check and action**: `installer_deps` compares the core and `live` dependencies in `pyproject.toml` with `installer-manifest.json`. The real repo check found `pillow>=10.0` missing from the manifest; `sync_installer_deps` adds missing packages, updates changed floors in place, keeps the list order, honors dry run and is idempotent.
- **Tests**: `tests/test_round224.py` (9 checks). Docs counts updated (3928 tests, 3688 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.23.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.22

Sharper repo agent: context-aware rates, recency, streaks, cooldown and exploration.

- **Context-aware rates**: `decide()` now scores with `effective_rate`, a blend of the all-time Laplace rate (0.4), the newest eight outcomes (0.2) and the rate for that exact `(kind, context)` pair (0.4). A clean workflow file is no longer punished for another file's failures, and a short history still matches the shared Laplace value exactly. `rate(kind)` keeps the shared formula.
- **Recency and streaks**: `recent_rate` reads the newest eight outcomes so the score reacts faster when an action stops working. Each kind and context now tracks a failure `streak` and `best_streak`; a success resets the streak to zero.
- **Cooldown**: a blocked `(kind, context)` now rests for a 7-day cooldown (`BLOCK_COOLDOWN_S`) instead of forever. Once the cooldown passes the action is available again; a retry that fails starts a new cooldown and a success clears the block.
- **Exploration**: `choose_candidate()` skips blocked top actions (the next available action wins) and, when the top available kind already has four tries and a lower untried kind scores at least 60% of it, tries the lower one once so its real rate can be learned. History rows record `explored`.
- **Confidence in status**: `status()` and `vanta agent status` show per-kind `confidence` (`tries / (tries + 2)`), its level (`none`, `low`, `medium`, `high`), `recent_rate`, `streak`, `best_streak` and per-context rows, plus the blocked action's `cooldown_until`.
- **New checks and actions**: `readme_cli` checks that every visible CLI flag is named in the README; `commit_trailers` checks the last 50 commits for tool trailers and the allowed author; `agent_ignore` checks that `.gitignore` covers local agent state and keeps `memory.json` tracked. New actions `sync_readme_flags` (adds missing flags to the Command-line options section) and `fix_gitignore` (adds the local agent ignore rules and removes a broad `.agent/` ignore). All are safe and idempotent.
- **Faster observation**: each file is read once per cycle through a read cache, the CLI flag map is parsed once and shared by `readme_truth` and `readme_cli`, the commit check uses one `git log` call and the GitHub remote slug is cached per checkout.
- **Tests**: `tests/test_round223.py` (16 checks). Docs counts updated (3919 tests, 3679 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.22.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.21

The repo agent: observe, decide, act and learn.

- **Repo agent**: `vanta/core/repo_agent.py` runs on the repo's own checks with no LLM. `observe()` reads the version files, docs index, README truth, pinned workflow actions, workflow hygiene, the English copy check, the saved test cache, dependencies, recent errors and memory. `decide()` ranks safe actions with rules (`base * (0.25 + 0.75 * rate)`), `act()` applies the best one for real or computes it on a dry run, and `learn()` saves every outcome in `.agent/memory.json`. An action that fails twice on the same context is blocked and skipped; a success clears the block.
- **Actions**: sync version files, sync README commands, sync docs test counts, fix workflow hygiene, refresh the test cache, repair memory and compact memory. Every action is idempotent and safe; nothing deletes user data, pushes or publishes.
- **CLI**: `python -m vanta agent run [--dry-run] [--json]`, `python -m vanta agent status [--json]` and `python -m vanta agent reset-memory`; `python -m vanta.core.repo_agent` runs the same commands.
- **Settings**: the data card shows the same one-line status (`agent: <last decision> · hit rate NN% (wins/tries) · N blocked`) in the app's light and dark palettes.
- **Tests**: `tests/test_round222.py` (34 checks). Docs counts updated (3903 tests, 3663 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.21.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.20

Crash-safe data files, HUD validation and playstyle tuning.

- **Safe data files**: `vanta/core/safefile.py` writes settings, learning and playstyle options atomically through a temp file and `os.replace`, keeps the last good copy as `.bak`, restores it when the main file is damaged and copies the broken bytes to `.corrupt`. A damaged file with no backup loads defaults instead of crashing; a failed write leaves no `.tmp` file and still records `settings: ...` or `learning: ...`. Settings shows `recovered: ...` or `load warning: ...` (Spanish and Portuguese too) before the saved line.
- **HUD layout check**: `HudLayout.from_dict` validates calibration files (`frame`, three ammo boxes, a super box or point plus radius, and a clock box) with clear errors; the super point+radius now uses square pixels on 16:9 frames and clamps to the frame. `HudLayout.load` wraps errors with the path, `vanta doctor` and `--check` add a `hud_layout` line, `--hud-layout bad.json` exits 9 before a run, and `--layout` JSON is validated with clear errors.
- **Playstyle tuning**: `pyla.resolve` finds imported playstyles in the user folder as well as the bundled ones, skipping a broken unrelated file; `vanta compare --json` prints one object (`schema`, `modes`, `matches`, `seed`, `brawler`, `lead`, `ally`, `playstyles` with per-mode rows, `best`) and `vanta --bench --json` prints rows with `mode`, `runs`, `done`, `done_pct`, `min_s`, `median_s`, `max_s`, `deaths`, `dealt`, `taken`, `kills`, `hit_pct` and `obj_pct`.
- **Tests**: `tests/test_round221.py` (51 checks). Docs counts updated (3869 tests, 3629 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.20.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.19

Plan progress for every target.

- **Plan progress reads the ledger**: `farmplan.plan_counts` and `plan_row_progress` read the farm ledger for wins, matches and win-streak plan rows with the same rules full auto uses (a draw counts as a match, a loss resets the run, an unknown result is skipped). `python -m vanta plan --progress`, `vanta brief` and the Brawlers page note now judge those rows instead of counting them as not done. A plan with only those rows needs no grid read.
- **Partial mixed plans**: `vanta brief` prints `plan progress: 1 of 2 done, next: Bull` for a mixed plan while the grid is still missing, and the plan JSON keeps `known: false` until every row can be judged.
- **Per-row JSON**: `python -m vanta plan --progress --json` prints `done`, `total`, `next` and one row per brawler (`brawler`, `kind`, `target`, `have`, `done`); `vanta brief --json` adds the same list as `plan_rows`.
- **Tests**: `tests/test_round220.py` (23 checks). Docs counts updated (3818 tests, 3578 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.19.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.18

Daily brief and the trophy goal week.

- **Week brief fix**: `week_brief` now reads the real `trophies` rows from the farm ledger (and keeps the old `net` key), so the Home net cups, today's trophies, the trophy goal label and the recap stop showing zero.
- **Trophy goal week and streak**: `trophygoal.goal_week` and `goal_streak` show the last seven days against the goal. The Home goal label adds the run (`goal 50 reached · 2d at goal`), and History gains a `trophy goal` card with seven day cells (`2/4 days at goal · 1d in a row`); with the goal off it says `trophy goal off`, and with no rows `No trophy rows in the last 7 days.`
- **Daily brief**: `python -m vanta brief [--json]` prints the last 7 days, today's record, the trophy goal line and the plan progress from the saved data, with no window and no network.
- **Brief row fit**: the Home brief hides the strip and the secondary labels before they can touch the history button at the 1120x700 minimum.
- **Tests**: `tests/test_round219.py` (28 checks). Docs counts updated (3795 tests, 3555 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.18.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.17

Trophy goal for today.

- **Trophy goal**: Settings (advanced) gains a `trophy goal` row that cycles off, 50, 100, 200 and 300 net trophies and saves `trophy_goal`. The Home week brief shows the progress beside today's record: `goal +45 of 100`, `goal 100 reached`, or `goal: no trophies read yet` when no match today has a real trophy read. Only matches with a real trophy delta count; a missing read is skipped, never guessed.
- **Tests**: `tests/test_round218.py` (12 checks). Docs counts updated (3767 tests, 3527 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.17.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.16

Ladder plan and trophies by brawler.

- **Ladder plan**: the Brawlers page targets row gains a `ladder` button that reads the last grid trophies and fills the farm plan with the next target above each brawler's trophies (`0 -> 100`, `100 -> 250`, `250 -> 500`, `500 -> 750`, `750 -> 1000`), lowest first, up to 12 rows. It logs `ladder plan built · N brawlers` (or `· N left out` when the plan is full); with every brawler at 1000 or more it logs `every brawler is at 1000 or more`, and with no trophies read yet `no trophies read yet`. `python -m vanta plan --ladder [--target N]` builds the same plan from the command line; `--target 500` (or 100, 250, 750, 1000) caps the ladder at that target.
- **Trophies by brawler**: History gains a `trophies by brawler` card that totals the net trophies and matches of each brawler in the last 7 days from the farm ledger. The top five by size of the move show as flat bars, gainers right in green and losers left in red, with `+12 · 4 matches` beside each bar. The header names the top gainer (`top Bull +12`); with no rows it says `No trophy rows in the last 7 days.`
- **Push all fix**: `push all` with only unknown names in the stats file now logs `no trophies read yet` instead of `every brawler is at 1000 or more`.
- **Tests**: `tests/test_round217.py` (35 checks). Docs counts updated (3755 tests, 3515 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.16.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.15

Backup file, clear plan and plan progress on the command line.

- **Backup file**: `python -m vanta backup --export [PATH]` packs the settings, the learning and the playstyle options into one JSON file (`vanta-backup-YYYYMMDD-HHMMSS.json` in the logs folder by default). `--import PATH` restores a file and `--latest` restores the newest backup in the logs folder. A file that is not a VANTA backup is refused with a clear line and nothing changes; a backup with no learning or options keeps the files already on disk. Settings (advanced) gains `export backup` and `import backup` buttons in the data card; a restore reloads the settings and the learning and logs `backup restored · restart to apply all`.
- **Clear plan**: the Brawlers page targets row gains a `clear plan` button that empties the farm plan in one click and logs `plan cleared · N brawlers`; with no plan it says `no plan to clear`.
- **Plan progress on the command line**: `python -m vanta plan --progress` prints `plan progress: 1 of 2 done, next: Piper` from the last grid read; with every row done it prints `2 of 2 done`, with no plan `plan progress: empty`, and with no trophies read yet it exits 1 with `plan progress: no trophies read yet`.
- **Tests**: `tests/test_round216.py` (30 checks). Docs counts updated (3720 tests, 3480 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.15.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.14

Plan progress, push all target and capture profiles.

- **Plan progress**: the Brawlers page note shows how far the farm plan got from the last grid read (`farm plan: Bull 500 · Piper 1000 · 1 of 2 done · next: Piper`). When every row reached its target it says `2 of 2 done`; with no trophies read yet the note stays as it was. The next brawler is the same one full auto picks.
- **Push all target**: `python -m vanta plan --push-all --target 500` builds the plan under a chosen target (100, 250, 500, 750 or 1000) instead of 1000. `--target` needs `--push-all`, a bad target is refused, and the done message names the target (`every brawler is at 500 or more`). A stats file with only unknown names now says `no trophies read yet`.
- **Capture profiles**: Settings (advanced) has a `capture profile` row that cycles balanced, low-end, quality and high-ips. The live route passes `--max-size`, `--max-fps` and `--bit-rate` for the choice (low-end is 480p, 30 fps and 2M; quality is 1080p, 60 fps and 8M; high-ips is 720p, 90 fps and 6M); balanced keeps the engine defaults.
- **Tests**: `tests/test_round215.py` (21 checks). Docs counts updated (3690 tests, 3450 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.14.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.13

Roster search and push all from the command line.

- **Roster search**: the Brawlers page header gains a search field. It filters the 109 cards by name, id or role as you type, ignores case, accents and punctuation (`8 bit` finds 8-Bit, `él primo` finds El Primo, `tank` finds every tank), and says how many brawlers match (`16 of 109`). When nothing fits it shows `no brawler matches · try another name`; the `clear` button or Esc empties the field and shows every card again. The field sits on the header line, so the grid keeps its five whole rows at the 1120x700 window, and the labels are in Spanish, English and Portuguese.
- **Push all from the command line**: `python -m vanta plan --push-all` fills the farm plan from the last grid read in `farm-stats.json`, the same way the `push all` button does: every known brawler under 1000 trophies, lowest first, up to the 12-row queue. It says how many known brawlers were left out when the queue is full, and leaves the plan alone with `no trophies read yet` or `every brawler is at 1000 or more`.
- **Tests**: `tests/test_round214.py` (17 checks). Docs counts updated (3669 tests, 3429 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.13.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.12

Push all, and a fixed installed exe.

- **Push all**: the Brawlers page pick card gains a `push all` button in the targets row. It reads the last brawler trophy counts the farm wrote to `farm-stats.json` (the collection grid read) and fills the farm plan with every known brawler under 1000 trophies, lowest first, up to the 12-row queue. A brawler with no known count is never guessed, and a name that is not a brawler is dropped. The log says `plan built · N brawlers` and names how many known brawlers were left out when the queue is full; with no trophies read yet the plan stays as it was.
- **Installed exe data folder**: a frozen exe now keeps its match ledger, live stats, overlay file and OCR crops in the app data folder (`%LOCALAPPDATA%\Vanta`) instead of the temp folder that is deleted on exit. `resources.farm_root()` picks the folder and `FarmCycle` takes a `data_root`; a checkout keeps its logs beside the code.
- **Installed exe OCR**: the build now bundles `scripts/ocr_windows.ps1` and Pillow. Before this round the installed exe had neither, so every number read came back empty.
- **Installed exe helpers**: the overlay card and the cup watch helper now start through the exe's own entry flags (`--overlay-run`, `--cupwatch-run`) instead of `-m`, which opened a second app window in the installed exe. The cup watch helper takes `--data-root` for its logs and captures.
- **Tests**: `tests/test_round213.py` (29 checks). Docs counts updated (3652 tests, 3412 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.12.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.11

Wins and matches targets in the farm plan.

- **Wins and matches targets**: the farm plan accepts a wins target (`carl=wins10`) and a matches target (`shelly=matches25`) per brawler, like Alyp and PylaAI. The Brawlers page pick card gains a second row with `wins` and `matches` buttons: `wins` cycles off, 5, 10, 25 and 50 wins and `matches` cycles off, 10, 25, 50 and 100 matches, saving the row with `kind: wins` or `kind: matches`. `--brawler-targets bull=500,piper=w3,carl=wins10,shelly=matches25`, `python -m vanta plan --set "carl=wins10"` and the plan text (`carl=wins10`, `shelly=matches25`) use the same targets. Full auto keeps a brawler until its total wins or decided matches reach the target, then skips it; a loss still counts as a match and never takes a win away. A wins or matches target wins over a trophy target for the same brawler, and a streak target wins over both. A bad wins (`wins4`) or matches (`matches5`) target is an error, never a silent drop.
- **Tests**: `tests/test_round212.py` (22 checks). Docs counts updated (3623 tests, 3383 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.11.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.10

Win-streak targets, farm hours and the frozen screen restart.

- **Win-streak targets**: the farm plan accepts a win-streak target per brawler. The Brawlers page pick card gains a `streak` button that cycles off, 2, 3, 5 and 10 wins and saves the row with `kind: streak`; `--brawler-targets bull=500,piper=w3`, `python -m vanta plan --set "bull=w3"` and the plan text (`bull=w3`) use the same target. Full auto keeps a brawler until its current win run reaches the target, then skips it; a loss resets the run. A streak target wins over a trophy target for the same brawler, and a bad streak (`w4`, `w0`) is an error, never a silent drop.
- **Farm hours**: Settings (advanced) gains a `farm hours` row that cycles always on, 22-06, 23-07, 00-08 and 01-09 and saves `farm_hours`. The night daemon waits outside the window in one-minute chunks (the stop file still ends it), and inside the window it shortens the live run to the window end. Off by default; the window Start button ignores it.
- **Frozen screen restart**: a frozen frame for a full minute now restarts Brawl Stars even when the game process is alive in front. Before this round the live loop skipped the reload while the game was alive, so a stuck game stayed frozen. A good frame or any other bad-frame reason resets the timer, and the reload is recorded as `reload_restart`.
- **Tests**: `tests/test_round211.py` (37 checks). Docs counts updated (3601 tests, 3361 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.10.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.9

Trophy stop and farm plan tools.

- **Trophy stop**: Settings (advanced) gains a `trophy stop` row that cycles off, 10, 20, 30 and 50 trophies. When the known net trophies since the sitting started reach that loss, the farm stops with `trophy stop: lost N trophies` instead of chasing the loss. Only matches with a real trophy read count; a missing read is skipped, never guessed. `--trophy-stop N` sets the same guard from the command line, and the night daemon stops when the live loop spends it.
- **Farm plan tools**: the Brawlers page pick card gains a `sort plan` button that orders the saved plan by target, lowest first. `python -m vanta plan` gains `--sort target|name` and `--remove NAME`, so a plan can be reordered or trimmed without replacing the whole line. A bad sort, unknown brawler or brawler not in the plan is an error and leaves the saved plan alone.
- **Daemon clean stop**: `scripts/farm_daemon.py` reads the last result reason in the status file and stops when the live loop finished a farm plan or spent the trophy stop, instead of starting the same run again after 15 seconds. A plain exit still restarts as before.
- **Tests**: `tests/test_round210.py` (19 checks). Docs counts updated (3601 tests, 3361 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.9.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.8

Trophy sign results and farm plan sharing.

- **Trophy sign results**: a Showdown rank panel has no VICTORY or DEFEAT word, but it prints a white plus or minus in front of the trophy change. `_result_trophy_sign` reads that sign and the digit beside it with no OCR: a plus sets `outcome: victory`, a minus sets `outcome: defeat`, with `outcome_reason: trophy_sign` and `trophy_sign: 1` or `-1`. The real `result-rank3.png` capture reads `victory` (+3) and `result-rank4.png` reads `defeat` (-1). A title or a rank delta read first keeps its own verdict, and an unclear glyph leaves the outcome unknown. The ledger reads `signals["outcome"]`, so History and the Dashboard get a real result on those panels.
- **Farm plan sharing**: the Brawlers page pick card gains `copy plan` and `paste plan` buttons. Copy puts one plain line on the clipboard (`bull=500, piper=1000`); paste reads ids or display names (`8-Bit=500`) with `=`, `:` or one space, saves the plan and refreshes the card. A bad line logs `bad plan · ...` and leaves the saved plan alone. `python -m vanta plan` shows the saved plan, `--set "bull=500, piper=1000"` replaces it, `--clear` empties it, and `--export PATH` / `--import PATH` save or load the same text file. A bad plan never changes the saved one.
- **Tests**: `tests/test_round209.py` (14 checks). Docs counts updated (3545 tests, 3305 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.8.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.7

Showdown fourth place, connecting screens and the daemon recovery chain.

- **Showdown fourth place**: a Showdown 4th-place panel paints PLAY AGAIN gray instead of yellow, so `ScreenVision` missed the button row and named the panel `matchmaking`; the farm then waited on it. The reader now also accepts a gray button row when the PROCEED side is bright, the rank corner is bright and coloured, and the defeat title strip is present. The real `result-rank4.png` capture now reads `result` with `result_buttons: 1` and `gray_buttons: 1`; the farm closes the panel and the outcome stays unknown because VANTA has no OCR.
- **Connecting screen**: a dark connecting or reconnecting screen with a thin bottom progress bar now reads as `loading` with `connecting: 1` and no action, instead of `unknown`. `FarmCycle` waits `connecting_timeout` (90 seconds) on it before one restart and starts that clock when the bar appears; a plain loading screen keeps its 45-second timeout. No Back tap is sent while the game is connecting.
- **Daemon recovery chain**: `scripts/farm_daemon.py` now counts failures. Two MuMu ready failures run `MuMuManager control -v 0 restart`; two game failures run `am force-stop` and start Brawl Stars again; two stalled live loops in a row restart the game; a clean exit resets the stall streak. The first failure only waits, and the stop file still ends the daemon.
- **Tests**: `tests/test_round208.py` (26 checks). Docs counts updated.
- Assets: VANTA.exe, VANTA-Setup-0.9.7.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.6

Connection dialogs, the night farm follows your plan and a stuck-loop watchdog.

- **Connection dialogs**: `ScreenVision` now names the Brawl Stars connection lost, login failed and session conflict dialogs as `disconnect` with `dialog_kind: connection`, and taps the measured Try again / Reload button at the bottom centre. `FarmCycle` retries that button with a growing wait (2, 4, 8, 12, 15 s) before it restarts the game, and allows three restarts; a Wi-Fi drop no longer ends the night run. The Idle Disconnect dialog keeps its own RELOAD label path.
- **Daemon follows the plan**: `scripts/farm_daemon.py` now reads the saved settings and passes the farm plan as `--brawlers` and `--brawler-targets` (and the saved playstyle), so the plan built on the Brawlers page reaches the night farm. With no plan it keeps `bull,brock` and `universal`.
- **Stuck-loop watchdog**: the daemon passes `--ui-status` and watches that file; when the live loop stops writing for 180 seconds (`VANTA_FARM_STALL`), it stops and restarts the child. The stop file still ends the daemon between runs.
- **Foreground recovery**: `ensure_game` reads the resumed activity; when Brawl Stars is alive behind another app, it brings the game back to the front instead of starting a second copy.
- **Pre-loop recovery**: `recover_screen` taps the connection dialog up to four times with backoff before it force-stops the game.
- **Tests**: `tests/test_round207.py` (30 checks). Docs counts updated.
- Assets: VANTA.exe, VANTA-Setup-0.9.6.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.5

MuMu Player 12 rare resolutions, stale profile self-heal and full-AFK start.

- **Rare MuMu 12 viewports**: `profiles.resolution_problem` now accepts a known measured frame or any plausible game frame: at least 640x360 with an aspect between 1.5 and 2.4. The real MuMu 12 window frames (`1297x780`, `1920x1120`, `1600x928`, `1280x748`), the 540p frames (`960x540`, `960x536`) and the scaled scrcpy frames (`720x404`, `720x408`) are accepted instead of refused as `not a supported viewport`. A tiny frame, a 4:3 desktop or a strip is still refused, and the message names the rule.
- **Stale profile self-heal**: when the live `wm size` is plausible but more than 15 % away from the saved profile, VANTA moves the profile to the live size (with the live DPI and rotation), saves it when the profile file exists, and the `screen` line says `profile updated from AxB to WxH`. A resolution change in MuMu no longer blocks a full-auto run until `vanta setup` is run again. A rotation is not drift and no longer warns.
- **Scaled taps**: a scaled capture (a scrcpy `--max-size` stream or a resized window) now scales every adb tap, swipe and hold from frame pixels to the live device size, so taps land on the same fraction of the screen. The scrcpy control server keeps frame coordinates and maps them itself.
- **Full-auto game launch**: an armed full-auto run with Brawl Stars closed launches it through the hidden `monkey` intent and waits for its pid. `--check` stays read-only and never launches the game. A note line every five seconds keeps the window's stall watchdog calm during a slow boot.
- **Tests**: `tests/test_round206.py` (25 checks) and updated `tests/test_emulators.py`, `tests/test_geometry_gate.py` and `tests/test_round186.py`. Docs counts updated.
- Assets: VANTA.exe, VANTA-Setup-0.9.5.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.4

Session breaks, never-tap words and the farm plan queue.

- **Session breaks**: Settings (advanced) gains a `session breaks` row that cycles off, 30, 45, 60 and 90 minutes. After that much play the chain rests for 10 minutes, the pill, the rail and Home say `on break`, and the session starts again by itself when auto next is on. The sitting keeps its limit deadline across the break; Stop cancels a break. Off by default.
- **Session limit fix**: the limit now waits for its deadline. Before this round the first poll after Start stopped the sitting at once and logged `session limit reached` after a few milliseconds.
- **Never-tap words**: the purchase guard blocks ACCEPT, EQUIP NOW, UPGRADE, BUY, GET, VAULT and any gem price on a suspect frame, even when the frame is not a pay sheet. A team invite or an upgrade button cancels the touch without stopping the app; a gem price or a vault still stops it like a pay sheet.
- **Farm plan queue**: the Brawlers page pick card gains a `plan` button that cycles a trophy target for the picked brawler (off, 100, 250, 500, 750, 1000) and saves `farm_plan` in settings. Full auto plays the plan in order, skips a brawler whose grid trophies reached its target, and stops cleanly (`plan done: every brawler reached its target`) when every target is done.
- **Picked brawler reaches full auto**: the live route now passes `--brawlers` with the picked brawler (or the plan list) and `--brawler-targets bull=500,piper=1000`; before this round full auto always rotated `bull`.
- **New modules**: `vanta/core/breaks.py`, `vanta/core/farmplan.py`.
- **Copy in three languages**: the break row, the break log lines, the plan button and the plan note in English, Spanish and Portuguese.
- **Tests**: `tests/test_round205.py` (25 checks) and 5 new checks in `tests/test_purchaseguard.py`. Docs counts updated.
- Assets: VANTA.exe, VANTA-Setup-0.9.4.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.3

Simple and advanced workspace.

- **Header switch**: the header now carries a two-side `simple` | `advanced` switch (`T.Segmented` in `vanta/ui/ui_controls.py`) instead of a chip that only named the current mode. Both sides stay visible, the active side is lit and the thumb slides. Clicking a side or using Left/Right on the focused switch changes the workspace and saves `ui_mode` in settings; the next start restores it.
- **Simple (default)**: keeps Home, Dashboard, Queue, Settings and Updates. In Settings it hides the fine rows and cards: the record toggle, the tilt guard, the engine card and the data folders. On Updates it hides the `Check my setup` button. A small `more settings` card names what Advanced holds and switches in one click.
- **Advanced**: opens every page (Brawlers, Playstyles, History, Profile, Logs, Debug) and every row and card in Settings and Updates.
- **Layout**: the Settings fold logic now counts only the rows and panels the current mode shows, so both modes fit the 1120x700 minimum; the pending About fit job is cancelled on destroy.
- **Copy in three languages**: the `more settings` card and its button in English, Spanish and Portuguese.
- **Tests**: `tests/test_ui_mode.py` (7 checks: the switch click and keys, the saved choice, the rows each mode shows, and the Settings page fitting at the minimum in both modes). Docs counts updated (3419 tests, 3179 headless, 240 Tk-window).
- Assets: VANTA.exe, VANTA-Setup-0.9.3.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.2

Panic key, session time limit and playstyle import.

- **Panic key**: press `Ctrl+Alt+S` from any window to stop the session at once. The app registers one global hotkey (`RegisterHotKey`), writes the stop file the live engine already watches and stops the run on its next tick, so it works when VANTA is minimised or behind the game. Home's goal line shows the key beside the session limit. A key another app already owns is logged and never stops the app from starting.
- **Session time limit**: Home's goal line gains a `limit` button that cycles off, 30, 60, 120 and 240 minutes. The clock starts when a sitting starts and is kept across auto-next matches; a sitting that reaches its limit stops, logs `session limit reached · 60 min · session stopped` and never schedules the next match. Off by default.
- **Playstyle import**: the Playstyles page gains an `import` button. Pick a `.pyla` file; the app checks it with the engine's parser and copies it into the user playstyles folder under a free name (`demo-2.pyla` when the name is taken, `universal-2.pyla` when it would shadow a bundled file). A broken file or a used id is refused with the parser's own sentence. An import never overwrites a file.
- **Layout fix**: the Home page cancels its pending size job when the page is destroyed, so a window closed right after opening no longer prints a Tcl error.
- **New modules**: `vanta/core/panic.py`, `vanta/core/limit.py`, `vanta/core/playstyle_import.py`.
- **Copy in three languages**: the limit button, the panic key hint and the new log lines in English, Spanish and Portuguese.
- **Tests**: `tests/test_round203.py` (28 checks). Docs counts updated (3415 tests, 3179 headless).
- Assets: VANTA.exe, VANTA-Setup-0.9.2.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.1

Wounded enemy bars and a cleaner harness.

- **Wounded enemy bar**: the half-scale scan now finds an enemy bar when the health number covers one end of it. A wider row can continue a group when the other edge stays put, and the group's spread still has to stay inside the same limit. On saved frame 040 the enemy bar is found (71x8, fill 0.35) and the bench reports `out_of_range` instead of `enemy_not_detected`.
- **Track edge**: `_confirm` looks one pixel further for the dark track when the candidate's edge pixel is not already the track, so a wounded bar whose fill ends on the antialiased pixel is still measured by its track.
- **Top-left HUD**: the red "0%" bar in the top-left corner is no longer read as an enemy body.
- **Bench**: `scripts/fire_bench.py` resets a shared detector before each saved frame, so a frame's reading no longer depends on the file before it.
- **Harness names**: `check_env.SAFE_GLOBALS` is built from `sandbox.SAFE_BUILTINS` plus the engine's own helpers. A playstyle that uses `bool`, `sorted`, `list`, `enumerate`, `any` or `all` runs in the harness the same way it runs in the live sandbox.
- **Cleanup**: removed the unused `vanta/core/vision_onnx.py` and its test; `vanta/core/model.py` owns the model loading path.
- **Tests**: new checks in `tests/test_screenvision.py`, `tests/test_fire_bench.py` and `tests/test_pyla_check_env_summary.py` (8 checks). Docs counts updated (3387 tests, 3151 headless).
- Assets: VANTA.exe, VANTA-Setup-0.9.1.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.9.0

Playstyle options and per-brawler playstyles.

- **Playstyle options**: a `.pyla` header can declare controls (`options`): toggle, number, select and text. The Playstyles page gains a `playstyle options` card for the active file. Each row has the control its header declares: a toggle for on/off, `-` and `+` buttons for numbers, a cycling button for selects and a text field for text. Every change saves at once and logs `option <name> = <value>`; `reset` returns the file to its header defaults.
- **Saved per playstyle**: values live in `playstyle-options.json` under the app data folder, keyed by playstyle id. Only values that differ from the header default are stored, so a new default in a playstyle update reaches everyone who never touched that control. Every value is cleaned against the header: toggles must be booleans, numbers clamp to `min`/`max`, selects must be one of the choices, text must be a string. A broken file reads as empty; a failed save logs `could not save the option <name>`.
- **Applied at runtime**: live, sandbox and capture replay runs use the saved values. The order is declared defaults, header parameters, saved values, caller options. A saved value equal to the default never overrides a header parameter of the same name. A bench and a plain build stay on the declared defaults.
- **Per-brawler playstyle**: the Brawlers page pick card gains a `playstyle:` button. Click it to cycle `use global` and every `.pyla` file for the picked brawler. The choice is saved as `brawler_playstyles` in the settings file. Full auto switches the brain when it picks a brawler (`style   <brawler> -> <file>` in the log); a single-brawler run starts with the brawler's own file. A missing or broken file falls back to the global playstyle.
- **Brain swap**: `Bot.use_playstyle` swaps the playstyle, options, API version, persistent state, dodge config and shell tracker on a running bot without rebuilding the world or the HUD.
- **New modules**: `vanta/core/playstyle_options.py`, `vanta/core/brawler_styles.py`, `vanta/ui/ui_playstyle_options.py`.
- **Copy in three languages**: the options card, the Brawlers page button and the new log lines in English, Spanish and Portuguese.
- **Tests**: `tests/test_round201.py` (26 checks). Docs counts updated (3384 tests, 3148 headless).
- Assets: VANTA.exe, VANTA-Setup-0.9.0.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.8.0

Signed updates and safe rollback.

- **Signed release manifest**: every release ships `release-manifest.json` and `release-manifest.json.sig`. The manifest lists the version, tag and every release file with its SHA-256 and size. The signature is Ed25519. The app carries the public key and checks the signature before it downloads the big file. A release from 0.8.0 on with no valid signature is refused, and nothing is downloaded.
- **Pinned version and hash**: the manifest binds the version, the file name, the size and the SHA-256. A changed manifest, a manifest for another version, a wrong key or a digest that does not match is refused with a short sentence.
- **Verified copies**: `apply_extracted` hashes every copied file before it replaces the old one, and the in-place swap checks the staged SHA-256 before it touches `VANTA.exe`. A bad copy rolls back the files already changed.
- **Trial start and rollback**: the launcher keeps `VANTA.exe.old` after an update and writes a trial marker. If the new version crashes at once (a quick non-zero exit), the launcher puts the old exe back and starts it. A clean start (exit 0 or 20 seconds open) clears the marker and removes the old exe.
- **New modules**: `vanta/core/ed25519.py` (pure Python RFC 8032 sign and verify, no dependency), `scripts/sign_release.py` (`keygen`, `manifest`, `verify`).
- **Release workflow**: the Windows release job signs the manifest with the `VANTA_SIGNING_KEY` secret, uploads the manifest and its signature, and verifies them after upload. A missing secret stops the release before it publishes.
- **Tests**: `tests/test_round200.py` (21 checks: RFC 8032 vectors, signed manifest, wrong key, tampered manifest, wrong version, wrong size, legacy unsigned release, cache round trip, verified copies, swap hash, trial rollback, sign script). Docs counts updated (3358 tests, 3122 headless).
- Assets: VANTA.exe, VANTA-Setup-0.8.0.exe, LICENSE, SHA256SUMS.txt, release-manifest.json, release-manifest.json.sig.

# VANTA 0.7.9

Filter the Logs console and keep every saved log file.

- **Console filter**: the Logs header gains a `filter` field. Type one or more words and the console keeps only the lines that contain all of them, in any order and ignoring case. The count reads `N of M lines` or `no lines match`; clearing puts every line back and returns the view to the tail.
- **Stored text untouched**: the filter hides rows with a tag and never rewrites the console text, so copy and save still write every line. The filter re-applies as the engine writes, and Clear resets it with the console.
- **Unique log names**: saving a log twice inside the same second no longer overwrites the first file: `console-<stamp>.txt`, then `-2`, then `-3`.
- **New module**: `vanta/core/logview.py` (`filter_terms`, `filter_text`, `filter_count`, `unique_log_name`).
- **Copy in three languages**: `logs.filter.*`.
- **Tests**: `tests/test_round199.py` (18 checks). Docs counts updated (3300 tests, 3064 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.9.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.8

Release notes reach the Updates page and the console as plain text, not raw markdown.

- **Reading area**: the changelog box printed GitHub markdown raw (`## VANTA 0.7.7`, `**Today line**`). Both the page and `format_check` now pass their text through `plain_notes`: heading marks go and the words stay, bold stars, backticks and link targets leave only the sentence, bullets stay as `- `, rules and repeated blank lines disappear. CRLF folds to LF and anything that is not text returns empty.
- **Raw body kept**: the check, the cache and the log still hold the release body unchanged; only the display is cleaned. Running the helper twice changes nothing.
- **New helper**: `plain_notes` in `vanta/core/updates.py`, exported in `__all__`.
- **Tests**: `tests/test_round198.py` (5 checks). Docs counts updated (3300 tests, 3064 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.8.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.7

The sitting today on the Home week brief: decided matches today, win rate and minutes.

- **Today line**: the Home week brief now carries `today · 2W 1L · 67% · 48 min` beside the seven-day record. It counts only decided matches of the local day; draws, failed runs, other days and unreadable rows are ignored.
- **Span**: the minutes are the span between the first and last decided match today, at least one minute, zero without matches.
- **Honest empty**: a day without decided matches paints nothing, never a false zero.
- **New module**: `vanta/core/session_stats.py` (`session_stats`, `session_line`); `week_brief` carries the `today` block.
- **Copy in three languages**: `home.brief.today`.
- **Tests**: `tests/test_round197.py` (7 checks). Docs counts updated (3179 tests, 2943 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.7.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.4

Start VANTA with Windows from the Settings page: one HKCU Run value, read back, no admin prompt.

- **Toggle**: Settings gains `start with windows` / `iniciar con Windows` / `iniciar com o Windows`. It writes `"<VANTA.exe>" --background` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` and reads it back; no admin prompt, no scheduled task, no shortcut touched. The launch flag starts the app minimized.
- **Honest state**: a refused write (policy, permissions, no registry) puts the toggle back and logs `could not change start with Windows`; the saved setting only turns on when the registry reads back the entry.
- **New module**: `vanta/core/autostart.py` (`launch_command`, `is_enabled`, `set_enabled`), injectable backend for tests, no registry access in the suite.
- **Copy in three languages**: `settings.start_with_windows`, `settings.start_with_windows_hint`, `log.startup_on`, `log.startup_off`, `log.startup_failed`.
- **Tests**: `tests/test_round196.py` (7 checks: quoted command with `--background`, enable/disable round trip, refused registry, no registry, settings default and round trip, Settings wiring, copy in every language). Docs counts updated (3172 tests, 2936 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.4.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.2

Save the visible log from the Logs page: one click writes the console to a timestamped file.

- **Save button**: the Logs header gains `save log` (icon disk) next to `copy`. It writes the visible console to `console-<YYYYMMDD-HHMMSS>.txt` inside the logs folder and logs `log saved · console-….txt`, so a report can attach the exact lines the page shows.
- **Empty console**: with nothing in the panel the button writes no file and logs `nothing to save yet`.
- **Real errors**: a failed write (no permission, disk full) logs `could not save the log`; nothing is thrown.
- **Copy in three languages**: `logs.save`, `log.saved`, `log.save_empty`, `log.save_failed` in Spanish, English and Portuguese.
- **Tests**: `tests/test_round195.py` (5 checks: timestamped file and content, empty console, write error, header wiring and method, copy in every language). Docs counts updated (3165 tests, 2929 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.2.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.1

Copy the visible log from the Logs page: one click puts the console on the clipboard.

- **Copy button**: the Logs header gains `copy` (icon copy) between `open folder` and `clear`. It puts the visible console, from the first line to the last, on the clipboard and logs `log copied · N lines`, so a problem can be pasted into a report without selecting lines by hand.
- **Empty console**: with nothing in the panel the button copies nothing and logs `nothing to copy yet`.
- **Real count**: the line count is the lines kept in the panel, not the disk log; the clipboard text is trimmed of the trailing newline only.
- **Copy in three languages**: `logs.copy`, `log.copied`, `log.copy_empty` in Spanish, English and Portuguese.
- **Tests**: `tests/test_round194.py` (4 checks: clipboard text and line count, empty console, header wiring and method, copy in every language). Docs counts updated (3160 tests, 2924 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.1.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.7.0

Stop at the daily goal: the chain ends on its own once today reaches the goal.

- **Settings toggle**: the session card has a `stop at daily goal` switch under `tilt guard` (`stop_at_goal`, off by default). The hint reads `The session ends on its own once today reaches the daily goal`.
- **End of the chain**: when the switch is on and a decided match (win or loss) brings today's decided matches to the daily goal (5, 10, 20 or 50, set from the Home goal line), the next-match countdown is cleared instead of scheduling another match, and the log reads `daily goal reached · 5 / 5 · session stopped`.
- **Never stops on its own data**: a goal of zero, the switch off, an unreadable history or a damaged value return no stop. The rule is pure: `goal_stop_reached` and `brief_today_matches` in `vanta/core/goal.py`.
- **Tests**: `tests/test_round193.py` (6 checks: the rule, the brief read, the settings round trip, the page wiring, the copy in three languages); the render test now checks the row sits inside the session card, under tilt guard and above the brawler row. Settings renders viewed at 1920x1080 and 1440x900.
- **Docs**: test counts updated (3156 tests, 2920 headless).
- Assets: VANTA.exe, VANTA-Setup-0.7.0.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.6.2

The updater, the doctor and the harness name the real release assets again.

- **Updater picks VANTA.exe, never Setup**: a release ships `VANTA.exe` (one-file build), `VANTA-Setup-<version>.exe` (per-user installer), `LICENSE` and `SHA256SUMS.txt`, with no zip. `parse_release` chooses `VANTA.exe`, `expected_sha256` reads `SHA256SUMS.txt`, `download_update` stages it as `payload/VANTA.exe`; the Setup installer is never selected. New test `test_release_with_setup_and_exe_picks_the_exe_never_the_setup`.
- **Live end-to-end proof**: a run against the real v0.6.1 release downloaded the 91,493,546-byte `VANTA.exe` in 2.4 s, matched SHA-256 `53cbb0e674609da231fb007f60060fcbda7aa3b573063512f7f940adb29c01d4`, staged it, applied it over a test install (exe hash equal to the release) and kept the user's `settings.json` byte for byte.
- **Doctor and harness**: `upgrade_commands` prints `VANTA-Setup-<version>.exe` (installer, silent `/S`) and `VANTA.exe` (portable) from the release; the removed `VANTA-<tag>-win64.zip` is no longer named, and the doctor hints say "release" instead of "release zip".
- **Updates hint**: Spanish and Portuguese no longer mention a zip; English is unchanged.
- **Tests**: `tests/test_update_e2e.py` (new release-shape test), `tests/test_pyla_update.py` (expects `VANTA-Setup-<ver>.exe` and `VANTA.exe`, not `win64.zip`), `tests/test_round192.py`; 55 passed in the targeted run. `ruff` clean.
- Assets: VANTA.exe, VANTA-Setup-0.6.2.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.6.1

A failure never leaves VANTA in a red `failed` state, and a running Brawl Stars is never relaunched.

- **Recoverable failures retry with backoff**: the new `vanta/core/recovery.py` holds the shared schedule (2, 5, 15 s, then every 15 s). A full-auto cycle that stops (`recovery limit reached`, `stuck`, `exit dialog did not close`, `could not return to the lobby`), a capture that stays unreadable while the game is already running, or a renderer that stayed black after three reloads no longer ends the session. The live loop waits out the delay, restarts the cycle (`FullAuto.retry_failed`) and resets the backoff as soon as the cycle moves again. Only Stop, ESC and the run's time limit end a session.
- **Window retries too**: a live engine child that exits non-zero shows `retry` and starts again after the same backoff instead of staying `failed`. The engine's plain `failed` state remains only for a stopped run or a disabled auto-next.
- **No relaunch of a running game**: confirmed end to end. Alive and in front: skip (`reload_skipped`); alive behind HOME: back to the front; only a dead process is launched. The restart call keeps its 90 s throttle. A full-auto log stays open across a retry so the event stream has no gap.
- **1920x1080 landscape MuMu window**: `trim_letterbox` in `vanta/core/framehealth.py` removes solid black pillarbox and letterbox bars from a window grab, so normalised taps and the HUD reader see only game pixels; a full 1920x1080 picture comes back unchanged. The 1080p device floor (378 px) accepts the full frame and the 720x404 stream.
- **PylaAI ONNX vision**: `vanta/core/vision_onnx.py` stays optional with the existing detector as the fallback; `CREDITS.md` keeps the PylaAI (CC BY-NC 4.0), sonREvenge/Alyp and nyavke/VvokAI credits.
- **Tests (tests/test_round192.py)**: backoff schedule, 50 failures never stop, cycle hits the recovery limit then retries and keeps logging, retry disabled keeps the old give-up, 100 bad frames with the game running never launch it, 100 match-cycle ticks never fail, live loop and window retry contract, letterbox/pillarbox trim, 1920x1080 guard acceptance, window grab trims bars.
- **Release test fix**: `tests/test_pyla_update.py` built the older release tag as `v0.6.-1` after the 0.6.0 bump, which is not a valid version and made both CI jobs fail. `bumped()` now borrows one minor (`v0.5.9`) so the older release stays a real tag. The app code is the same as 0.6.0 (tag v0.6.0 stays, its empty release is removed).
- Assets: VANTA.exe, VANTA-Setup-0.6.1.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.91

ONNX vision entry point, credits, Settings wrap fix and an end-to-end update test.

- **ONNX vision entry point**: `vanta/core/vision_onnx.py` builds the ONNX detector when a model file and onnxruntime are present, accepts an injected session for tests, and otherwise returns `None` so the game loop keeps its existing detector. `vision_status()` gives a one-line English status for Settings and doctor output.
- **Credits**: `CREDITS.md` (simple English) credits PylaAI (https://github.com/PylaAI/PylaAI, CC BY-NC 4.0), sonREvenge/Alyp and nyavke/VvokAI for the ONNX vision, aim and game-loop ideas. VANTA is its own project, not a fork.
- **Settings About card**: both notes now wrap from the right column width and start at a narrow wrap, so the panel shrinks and grows with the window again on every font metric (fixes the two windowed layout tests on the Windows runner).
- **Update end to end (tests/test_update_e2e.py)**: check the latest release, show a short changelog only when newer, retry after a dropped line, reject a wrong SHA-256 and throw the download away, then stage and apply the new exe while `%LOCALAPPDATA%` user data stays.
- **Tests (tests/test_vision_onnx.py)**: no model, empty file, injected session, broken model factory, status lines.
- Assets: VANTA.exe, VANTA-Setup-0.5.91.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.90

The farm loop no longer closes and reopens Brawl Stars on its own.

- **No relaunch of a running game**: on a bad or refused frame the loop now asks adb for the game pid and the resumed activity first. Alive and in front: it skips the reload (`reload_skipped` in the log) and keeps waiting. Alive behind HOME: it brings the game back to the front without closing it. Only a dead process gets launched. A game is never force-closed for a frame problem.
- **Capture floor follows the device**: the old fixed 1080-class demand refused every 720p capture (a 1280x720 MuMu streamed at 720x404 has a 404 short side), so every frame was bad and each bad frame relaunched the game. The floor is now 35 % of the device short side (1280x720 -> 252 px, 1920x1080 -> 378 px); the live log prints `capture floor 252 px for a 1280x720 device`.
- **Clear stop reason**: three skipped rounds in a row stop with `capture unreadable while Brawl Stars is already running (...); fix the emulator resolution or capture source` instead of looping or blaming a black renderer.
- **Restart throttle**: `restart_app` refuses a second restart inside 90 s (`restart skipped: previous restart Ns ago`), so a stuck panel cannot turn into a restart loop; the caller's lobby timeout still decides.
- **Tests (tests/test_round190.py)**: 19 checks for the device floor, the 720x404 capture, foreground parsing, skip/resume/launch decisions and the 90 s cooldown.
- Assets: VANTA.exe, VANTA-Setup-0.5.90.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.89

Green CI on Windows and the real Setup installer.

- **Headless gate fix**: the Windows job aborted with `Tcl_AsyncDelete: async handler deleted by the wrong thread`. The gate now switches automatic garbage collection off and collects on the test thread after every test, so Tk images and interpreters are never freed from a worker thread. `tests/test_ui_render_headless.py` keeps the setUp window apart from the per-size windows and destroys each one once (`_close_app_safely`), which also fixed a double `destroy()` error.
- **Real installer**: `VANTA-Setup-0.5.89.exe` is built by Inno Setup in CI: per-user install under `%LOCALAPPDATA%\Programs\VANTA`, Start Menu entry, Desktop shortcut, Apps list entry with Uninstall and Open file location (`UninstallDisplayIcon={app}\VANTA.exe`), English only, updates over the old version and keeps `%LOCALAPPDATA%\Vanta` data.
- **MuMu detection**: unchanged from 0.5.87/0.5.88; with MuMu running and no adb device the engine card says `MuMu Player 12 running · waiting for device`, the probe picks MuMu's own adb, and the resolution guide stays in Settings and Debug.
- **Tests (tests/test_round189.py)**: gate collects on the main thread, render test never destroys a window twice, installer contract (English only, per-user, Start Menu, Apps list, uninstall, data kept), release job builds exe and installer before publishing.
- Assets: VANTA.exe, VANTA-Setup-0.5.89.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.88

Full-auto chores in the live cycle, and MuMu port discovery.

- **Chores in the farm cycle**: `FarmCycle(..., chores=True)` (the live armed route) creates a `FullAutoPlan`. On an OFFER/shop page the plan taps the claim point once per cycle through `MenuActions.tap_at` (clamped inside the frame, behind the same tap guard) and then lets the cycle press BACK. Every step logs `chores` / `chores_cycle` / `chores_error`.
- **Live screen map**: `fullauto_plan.live_screen()` maps only proven menus (offer, lobby, brawler_select, match, result). Loading, matchmaking, countdown, exit dialog, disconnect and event_select return None, so the cycle keeps its own tested handling.
- **MuMu ports**: `setup.listen_ports_of()` reads the listening loopback ports of the running MuMu processes (best effort, no scan) and adds them to the `adb connect` candidates.
- **Tests (tests/test_round188.py)**: offer claim once then back, live screen map, quiet screens never tap, lobby/match/result match count, cycle chores on and off, failed tap soft, tap clamp, listening ports.
- Assets: VANTA.exe, VANTA-Setup-0.5.88.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.87

Real MuMu detection and the full-auto plan.

- **Right adb**: `setup.choose_adb` now uses the adb of the emulator that is running before a system adb (scrcpy / platform-tools), so MuMu Nx and MuMu 12 are found when they are open. `VANTA_ADB` still wins.
- **Never "not installed"**: when MuMu (or LDPlayer, BlueStacks) runs and no adb device answers yet, the device row says `MuMu Player running · waiting for device (enable ADB)`. `setup.running_emulator()` names the running emulator.
- **Real discovery in the probe**: with no saved serial, `_probe_device()` runs `setup.discover` (`adb devices`, then `adb connect` on the MuMu config/manager ports) and reads the real `wm size`. Device rows now carry the serial.
- **Guide in the app**: the resolution line sits under the engine rows in Settings and Debug, written from the real device size (`device reads 1920x1080 · use 1280x720 (DPI 240) or 1920x1080 in MuMu`).
- **Full-auto plan**: new `vanta/core/fullauto_plan.py` with `FullAutoPlan` and `Step`: rewards -> boxes -> quests -> lobby -> brawler -> mode -> match -> result -> repeat. Fractional tap points work on any resolution; chores, unknown screens and matches are bounded so a weak PC stays idle and a run stops cleanly.
- **Tests (tests/test_round187.py)**: adb choice, running emulator label, waiting/none/closed probe states, real size, resolution row, the full-auto plan.
- Assets: VANTA.exe, VANTA-Setup-0.5.87.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.86

MuMu is found on every installer, and the device state tells the truth.

- **MuMu detection**: the bundled profile now lists MuMu 12 (MuMuPlayer-12.0/shell/adb.exe), MuMu Nx / Global 15 (MuMuPlayer/nx_main/adb.exe and the nx_device/<version>/shell/adb.exe wildcard), Program Files (x86) and %LOCALAPPDATA% copies, the processes MuMuNxMain.exe, MuMuNxDevice.exe, MuMuPlayerRemoteBackend.exe, MuMuVMMHeadless.exe, NemuPlayer.exe, NemuHeadless.exe and port 5555 beside 16384+.
- **Real forwarded ports**: setup.parse_mumu_config_ports() reads port_forward.*.host_port from each instance vms/*/configs/vm_config.json before the documented port list, because the Nx manager prints no adb_port.
- **Capture state**: when mss is missing but ADB works, the engine card says "adb screencap ready" instead of "mss not installed"; mss is bundled explicitly in the PyInstaller spec.
- **No stuck device row**: device_status() waits briefly for its background probe and the engine card re-asks after 1.5 s while the row still says "checking device...".
- **Resolution guide**: doctor.resolution_guide() reads the real wm size / DPI and prints the profile to set in MuMu (device reads 1080x1920 / DPI 240 (MuMu): set MuMu to 1280x720 (DPI 240) or 1920x1080 ...); shown in vanta doctor as guide and in the JSON.
- **Tests (tests/test_round186.py)**: config port parsing, config-first order, wildcard expansion, bundled Nx paths/processes, capture state with and without ADB, resolution guide.
- Assets: VANTA.exe, VANTA-Setup-0.5.86.exe, LICENSE, SHA256SUMS.txt.

# VANTA 0.5.85

Your draft record, broken down by mode and by map.

- **History summary**: `draft.history_summary(entries)` groups the saved drafts by `mode` and by `map_id` (only decided drafts count), returning `wins`, `losses`, `played` and `winrate` per group, sorted by games played. `draft.history_summary_line(entries)` prints `by mode: bounty 2W-1L (67%) · gem_grab 1W-0L (100%)` and stays empty with no decided draft.
- **CLI and UI**: `vanta draft history` appends the `by mode:` line and its `--json` output carries `summary`; the draft card shows the same line under the history record.
- **Tests (`tests/test_draft.py`, `tests/test_draft_cli.py`)**: grouping, tie order, undecided drafts skipped, empty history, CLI text and JSON.
- Assets: `VANTA.exe`, `VANTA-Setup-0.5.85.exe`, `LICENSE`, `SHA256SUMS.txt`.

# VANTA 0.5.84

Updates announce themselves, and the live draft suggests picks.

- **Automatic update checks**: besides the launch check, the window asks GitHub every ten minutes while it is open and again when it comes back to the front (at most once a minute); busy work, a staged update waiting for a restart and its download are never interrupted. The header pill shows the new version and short changelog only when a newer release exists; the download keeps retries, `Range` resume and SHA-256.
- **Live draft pick suggestions**: `draft.live_draft()` now returns `suggest` (the ranked answers with `draft_match`, `counters_foes` and `why`) and `suggest_line` (`pick: Shelly (draft 0.82 · counters Bull) · Piper`), empty without answers.
- **Tests (`tests/test_update_auto.py`, `tests/test_draft.py`)**: timer and focus rules, launch dedupe, busy/staged/disabled skips, mixin repaint, pick suggestions and `suggest_line`.
- Assets: `VANTA.exe`, `VANTA-Setup-0.5.84.exe`, `LICENSE`, `SHA256SUMS.txt`.

# VANTA 0.5.83

`vanta compare` now ships in a release with the release gate green.

- **`vanta compare`** (new in 0.5.82, first release here): runs the headless bench for several playstyles on the same seeds and modes and prints one table (`playstyle`, `runs`, `done`, `done%`, `kills`, `deaths`, `hit%`, `obj%`) with a `best:` line. Options: `--modes gem_grab,heist`, `--matches N`, `--seed`, `--no-lead`, `--solo`, `--brawler`.
- **Release gate fixed**: the README-flags test now scans `vanta/core/compare.py`, and `docs/RELEASES.md` and the release notes state 0.5.83, so the release workflow publishes the assets instead of failing before upload.
- **Installer**: English-only wizard over a previous install keeps `%LOCALAPPDATA%\Vanta\settings.json` (same hash before and after the upgrade, and after uninstall).
- Assets: `VANTA.exe`, `VANTA-Setup-0.5.83.exe`, `LICENSE`, `SHA256SUMS.txt`.

# VANTA 0.5.82

Compare playstyles on the same seeded matches.

- **New command (`vanta compare`)**: runs the headless bench for every playstyle you name (default `ball_hawk` and `universal`) with the same seed, modes, brawler and ally setting, then prints one table: `playstyle`, `runs`, `done`, `done%`, `kills`, `deaths`, `hit%`, `obj%`, plus a `best:` line. Options: `--modes gem_grab,heist` (default all four bench modes), `--matches N` (default 2 per mode), `--seed`, `--no-lead`, `--solo`, `--brawler`. Unknown modes and missing playstyles exit with code 2 and a clear message.
- **Tests (`tests/test_compare_cli.py`)**: table formatting, empty rows, unknown mode exit code and one real bench match (`ball_hawk` on `gem_grab`) asserting the row, the percent columns and the `best:` line.
- **Docs**: test counts in README, ARCHITECTURE, QUALITY and FEATURES updated (3150 tests, 2914 headless).
- Assets: `VANTA.exe`, `VANTA-Setup-0.5.82.exe`, `LICENSE`, `SHA256SUMS.txt`.

# VANTA 0.5.81

English-only installer wizard.

- **Installer (`VANTA-Setup-0.5.81.exe`)**: the Inno Setup script in `installer/VANTA.iss` now declares only the English language entry (`Name: "english"; MessagesFile: "compiler:Default.isl"`), so the wizard shows no Spanish language picker or Spanish text. Everything else stays as 0.5.80 shipped: per-user install, Start Menu entry, Desktop shortcut task, Settings > Apps uninstall and user data kept in `%LOCALAPPDATA%\Vanta`.
- **Tests (`tests/test_installer.py`)**: a new case asserts the installer has an English-only language section and no Spanish language file.
- Assets: `VANTA.exe`, `VANTA-Setup-0.5.81.exe`, `LICENSE` and `SHA256SUMS.txt`.

# VANTA 0.5.80

Per-user installer with Start Menu entries, and a resumable update download.

- **Installer (`VANTA-Setup-0.5.80.exe`)**: the release now ships an Inno Setup installer beside the one-file exe. It installs per user under `%LOCALAPPDATA%\Programs\VANTA` with no administrator prompt, adds a Desktop shortcut (optional task) and a Start Menu entry, lists VANTA in Settings > Apps with Publisher, version, Install location and Uninstall, and points `Open file location` at the install folder. User data stays in `%LOCALAPPDATA%\Vanta`; an upgrade or an uninstall never touches settings, learning, profiles, logs or playstyles. `SHA256SUMS.txt` covers `VANTA.exe`, `VANTA-Setup-0.5.80.exe` and `LICENSE`, and the release workflow downloads and verifies both binaries after upload.
- **Resumable update download (`updates.download_update`)**: a dropped connection is retried up to four times and resumes from the saved `.part` file with a `Range` request; a `206` answer appends, a `200` answer restarts cleanly, a body shorter than its `Content-Length` is resumed instead of trusted, and a 4xx answer fails at once. The SHA-256 check runs only after a complete body. The update button still shows only when the release tag is newer, and the release keeps the exe-only shape the updater prefers.
- **Draft record (`draft.history_record()`)**: the history line now counts decided drafts (`last: bounty · pick Piper · w · 2W-1L`); `vanta draft --history` prints `history · 3 drafts · 2W-1L` and the JSON adds `record`.
- Tests: 5 new `tests/test_update_exe_asset.py` cases (network error then success, short body resumes with Range, server ignoring Range restarts, 404 not retried, gives up after the attempts) and 1 new `tests/test_draft.py` case; the CLI history test covers the record line.

# VANTA 0.5.79

Live draft state, decision why and win rate by map and mode.

- **Live draft (`draft.live_draft()`)**: takes the enemy picks in order and returns, for each foe, the best snapshotted answer that is still free (an earlier answer is not offered twice), its reason and the line `vs Bull: Shelly · vs Piper: no counter`. A foe with no counter in the snapshot says `no counter` instead of guessing.
- **Why (`draft.team_brief()`)**: the brief now carries `why` with the reason of the ban, the pick and the answer, taken from the same rows the card shows (`ban own 3-1 in bounty · meta S · map pick #1`). A row with no meta or own data says `local fit`.
- **Win rate by mode and map (`draft.winrate_table()`)**: the mode row is the real own record from the learning store when there are decided matches (`mode own 75% (3-1)`), else a snapshot `modes` rate, else `mode no decided games`; the map row is the snapshot map rate (`map 52%`) or `map no data`. The snapshot accepts optional `winrate` on brawlers, maps and a `modes` object (fraction 0..1, percent, or `55%`). The card lists every map of the mode with its snapshot rate and the snapshot mode rates.
- **Card**: the History draft co-pilot card adds an enemy box (name or id, then Enter, or the `enemy` button; up to five, `clear` empties them), a `why:` line, a `live:` line and a `winrate:` line. Picks and the plan skip the enemies; the brief, the live line and the why update on every enemy added. English, Spanish and Portuguese strings.
- **Updater**: verified end to end against the real 0.5.78 release: `check_for_update` reads the API, picks `VANTA.exe` from the exe-only release beside `SHA256SUMS.txt`, downloads it and matches the SHA-256; the controller goes `available` with asset `VANTA.exe` for an installed 0.5.77. A test locks the exe-only release shape and the `hash  VANTA.exe` checksum format.
- **Renders**: `docs/renders/draft-live-{1920x1080,1440x900,390x844}.png` (hidden zero-alpha window) show `brief`, `why`, `live`, `winrate` and the enemy box at three widths.
- Tests: `tests/test_draft.py` (live answers in order, no-counter honesty, why per decision, rate parsing, winrate table with own record and snapshot map, empty state), `tests/test_ui_app.py` (card enemy box, live line, why, winrate, duplicate foe, clear), `tests/test_update_exe_asset.py` (real release asset shape).

# VANTA 0.5.78

Draft history: the last ten saved draft briefs.

- **`draft.history_add()`, `load_history()`, `history_result()`, `history_line()`**: keep `draft-history.json` in the logs folder with the last 10 drafts, newest first (`mode`, `map_id`, `map_name`, `ban`, `pick`, `answer`, `foes`, `line`, `result`, `at`). A repeated brief moves to the top instead of duplicating; bad JSON reads as an empty list; `result` is `w`, `l` or empty.
- **CLI**: `python -m vanta draft --mode bounty --history [--vs bull] [--banned piper] [--result w|l] [--json]` saves the brief and prints `history · <n> drafts` then `last: <mode> · ban <name> · pick <name> · w`. `--result w` or `--result l` alone marks the newest saved draft; an unknown result exits 2.
- **History card**: the draft co-pilot card records each new brief (once per mode, map and brief line) and shows a `history:` line under the brief, rewritten on every map cycle, reload and mode change; it wraps at 390 px.
- **Copy**: new `draft.history` string in English, Spanish and Portuguese; README runbook and feature table updated.
- Tests: `tests/test_draft.py` (history cap, dedupe, result and bad JSON), `tests/test_draft_cli.py` (2 `--history`/`--result` cases), `tests/test_ui_app.py` (card history line and file).

# VANTA 0.5.77

Draft brief: one line for the whole draft.

- **`draft.team_brief()`**: wraps `ban_advice()`, `recommend()` and `vs_picks()` into one line: the top threat to ban (ranked modes only), the best first pick with bans and the owned filter applied, and the snapshotted answer to the foes already known. No counter in the snapshot prints `no counter for <foe>`; the line never guesses.
- **CLI**: `python -m vanta draft --mode bounty --brief [--vs bull,edgar] [--banned piper] [--json]` prints `brief · <mode> · <map>` then the line (`ban Piper · pick Piper · answer Shelly to Bull`); without a snapshot it adds `local fit only`.
- **History card**: the draft co-pilot card shows the same `brief:` line under the status, rewritten on every map cycle, reload and mode change; it wraps at 390 px.
- **Copy**: new strings in English, Spanish and Portuguese; README runbook and feature table updated.
- Tests: `tests/test_draft.py` (2 brief cases), `tests/test_draft_cli.py` (1 `--brief` case with `--vs` and `--json`), `tests/test_ui_app.py` (card brief line).

# VANTA 0.5.76

Ban advice: the draft co-pilot now names the threats to ban.

- **`draft.ban_advice()`**: ranks the strongest threats to ban for the mode and map from the local snapshot, over the full pool (the owned filter is lifted: a ban target is the enemy's pick, not ours); `banned` and `picked` drop what is already off the board. Without a snapshot the list is the local fit only and says so.
- **CLI**: `python -m vanta draft --mode bounty --ban [--banned bull,piper] [--json]` prints `ban these · <mode> · <map>`, then three rows with draft score and the top reasons (`meta S`, `map pick #1`, ...).
- **Live draft read**: `--read` with fewer than six bans read answers the ban phase with `ban <name>` targets (the header reads `turn: bans`) instead of a pick that cannot be taken yet; the `--shot` and `--grab` paths follow.
- **History card**: the draft co-pilot card gets a **ban** button; it swaps the three rows for the ban targets, tags each row `ban` and shows the meta tier, map rank and reasons. Pressing **plan** or **ban** again returns to the picks.
- **Copy**: new strings in English, Spanish and Portuguese; README runbook and feature table updated.
- Tests: `tests/test_draft.py` (4 ban cases), `tests/test_draft_reader.py` (ban turn), `tests/test_draft_cli.py` (2 `--ban` cases), `tests/test_ui_app.py` (card **ban** button).

# VANTA 0.5.75

Draft screen grab and a real-size draft fixture; simple/advanced workspace; update chip only when newer.

- **`vanta draft --grab [X,Y,W,H]`**: grabs the screen rectangle (or the primary monitor with no value) into a temporary PNG with Pillow's `ImageGrab` and reads it like `--shot`; `--layout` and `--templates` point at the bank when it is not next to the screenshot. A bad rectangle is a usage error (exit 2) and a failed grab prints the reason (exit 1).
- **`vanta/core/screencap.py`**: `parse_rect("x,y,w,h")` and `grab_region(rect, path=None)`; Pillow is imported lazily and a missing Pillow or a locked display is an explicit error, never an empty screen.
- **Real-size fixture**: `tests/fixtures/draft/` holds a 1920x1080 draft screen with twelve named slots (six bans, three allies, three foes), its layout and a template bank cropped from the screenshot itself; `tools/make_draft_fixture.py` rebuilds it. `tests/test_draft_shot.py` reads all twelve names, checks whose turn and the advice, and proves a shifted layout matches nothing and a 390-wide rescale never names the wrong brawler.
- **Simple / advanced workspace**: the header `simple`/`advanced` pill switches the rail; simple (default) keeps the play pages, settings and updates, advanced opens every page. The choice is saved as `ui_mode` in settings.
- **Update chip rule**: the header and Home update chips only show when a newer release exists; up to date, checking and a failed check keep them hidden.
- Tests: `tests/test_draft_shot.py` (14 cases), `tests/test_ui_mode.py` (3 cases), the headless render suite covers the hidden update chip.

# VANTA 0.5.74

Draft screen read: the first pixel step for the live draft.

- **`draft_ocr.read_draft(shot, layout, templates)`**: opens a screenshot of the draft screen, cuts every slot named in `draft-layout.json` (normalized `rect` for each `bans` / `allies` / `foes` slot) and compares it with a bank of `draft-templates/<id>.png` thumbnails (24x24 grayscale, mean squared error, a slot over the threshold is "not matched"). The matched names go through `draft_reader`, so the reply is the same `live draft` answer as `--read`.
- **Nothing is guessed**: with no layout the reply is `no-layout`; with an empty bank `no-templates` and a pointer to `tools/make_draft_templates.py`; without Pillow or numpy `unavailable`. No ids and no picks are returned in those cases.
- **Template bank ships empty**: `python tools/make_draft_templates.py SHOT.png --out draft-templates --crop bull=0.05,0.10,0.08,0.06` crops a bank from a screenshot the player supplies. The layout file is the player's too (`draft-layout.json` next to the screenshot, or `--layout`).
- **CLI**: `python -m vanta draft --mode gem_grab --shot shot.png [--layout PATH] [--templates DIR]` prints the read (`draft read · ok` and one line per slot) then the live answer; `--json` prints the live object with the read attached.
- Tests: `tests/test_draft_ocr.py` (7 reader cases on a synthetic screenshot, 2 CLI cases).

# VANTA 0.5.73

Live draft read: `vanta draft --read` turns the names seen on the draft screen into the next pick.

- **`draft_reader.draft_state(text)`**: reads lines like `bans: bull` / `allies: shelly` / `foes: edgar` (or a plain list of names, taken as foes) and returns roster ids per side. Names match the id or the display name, case insensitive; unknown names are kept in `unknown`, a name on both sides stays on the first side and is named in `conflicts`.
- **`draft_reader.live_advice()`**: with the six bans read and a side making a pick, it calls `vs_picks` when the foes are known and `recommend` otherwise, so the answer follows the board as it changes. With `--first foe` the other side picks first.
- **CLI**: `python -m vanta draft --mode gem_grab --read "bans: piper, colt, edgar, crow, leon, emz` (newline) `foes: bull"` prints `live draft · gem_grab · turn: you`, the sides read, the three picks and how many foes are answered. `--json` prints the same object.
- **No pixels**: the reader takes text; a capture/OCR step is not part of this release.
- Tests: `tests/test_draft_reader.py` (7 reader cases and 2 CLI cases).

# VANTA 0.5.72

Draft answers: `vanta draft --vs` now says how many enemy picks are covered and which ones stay open.

- **Coverage**: `draft.vs_picks()` adds `covered_foes`, `uncovered_foes` and `answers_every_foe`. The names come from the same `counters_foes` rows the answer list already showed; nothing is guessed.
- **CLI**: `python -m vanta draft --mode gem_grab --vs bull,edgar` prints one more line under the answers: `answers 1 of 2 foes; open: Edgar`, or `answers 2 of 2 foes` when every pick is covered. `--json` carries the three new fields.
- **Same rules**: foes themselves and map bans stay out; no snapshot means the reply still says so and lists the best local fits.
- Tests: `tests/test_draft.py` adds `test_vs_picks_names_the_covered_and_open_foes`; `tests/test_draft_cli.py` adds `test_vs_flag_prints_how_many_foes_are_answered`.

# VANTA 0.5.71

Draft answers: `vanta draft --vs` ranks the local counters to the picks the other side already took.

- **`draft.vs_picks()`**: takes the enemy ids, runs the same `recommend()` with them as `foes`, and splits the ranking into `answers` (brawlers whose snapshot `counters` list names at least one foe, ordered by draft score) and `rest` (the best local fits). The foes themselves and the map bans stay out; every score and name comes from the picker and the local snapshot.
- **CLI**: `python -m vanta draft --mode gem_grab --vs bull,piper` prints `vs picks` with one line per answer (`name N% · answers ...`); with no snapshotted counter it says so and lists the best local fits instead. `--json` prints the same object.
- **Nothing invented**: with no local meta snapshot the answer list is empty and the reply says `no snapshotted counter for those picks`; an unknown foe name is left out.
- Tests: `tests/test_draft.py` adds `DraftVsPicksTest` (answers first, foes excluded, no snapshot) and `tests/test_draft_cli.py` adds 2 CLI checks (text and JSON, empty answer path).

# VANTA 0.5.70

Draft plan: pick order, fallbacks and the full team plan in one call.

- **Draft plan**: `draft.recommend()` now returns `plan` from `draft_plan()`: three steps with the reason each one is there (own record, meta tier, map pick, synergy, counter), three fallback fills when a top row is taken, and the first three map picks.
- **Nothing invented**: every name and score comes from the rows the picker and the local snapshot already produced; with no snapshot the reasons fall back to "best local fit" or "fallback".
- **Respects the draft**: `limit` trims only the shown rows, the plan still holds three steps; `banned`, `picked` and `foes` stay out of it.
- Tests: `tests/test_draft.py` adds `DraftPlanTests` (three steps with reasons, unique ids, fills outside the steps, limit and bans, empty pool).
- No UI change in this release; release assets are `VANTA.exe` and `SHA256SUMS.txt` from the Windows workflow.

# VANTA 0.5.69

Draft turn: a six-slot Ranked plan, a CLI print of it, map bans and counter picks.

- **Updater**: the Windows release now ships only `VANTA.exe` and `SHA256SUMS.txt`; the updater accepts `VANTA.exe` (and the zip if one exists), checks the SHA-256 digest, swaps the exe and restarts. The "no zip asset" error is gone.
- **Draft plan**: `vanta/core/draft.py` adds `team_plan()`: six slots for Ranked modes (allies first, then enemies, two brawlers each), each slot from `recommend()` with the earlier picks taken, plus a same-role partner when a teammate has the same family. Synergy and counter lifts come from the local snapshot (`SYNERGY_BONUS`, `COUNTER_BONUS`).
- **Map bans**: `bans` per map in `draft-meta.json` removes those brawlers from the pool and is reported as `banned_count`.
- **CLI**: `python -m vanta draft [--mode] [--map] [--json]` prints the same six-slot plan as the History card and writes nothing.
- **History card**: the Draft card shows the six slots with the reason on every row; dark by default, short hover motion, RGB accent follows the theme.
- Tests: `tests/test_draft.py` adds the turn cases (bans, picked/banned exclusions, counters, same-role partner, own record plus snapshot); `tests/test_draft_cli.py` covers text, JSON, unknown mode and map errors. No network calls.

# VANTA 0.5.68

A local draft co-pilot on the History page: own matches, map picks and an optional meta snapshot, with the reason on every row.

- **Draft co-pilot card**: `vanta/core/draft.py` ranks the roster for the current mode and map from the picker's fit, the coach's edge, a local meta score (at most +0.12) and the map's pick order (+0.10, +0.07, +0.04). Every pick keeps the components: base fit, own W-L (two decided matches minimum), meta tier/score, map pick rank, counters and synergy. History adds the card at the top of its scroll stack with flat dark rows, lowercase labels and three 1920/1440/390 renders.
- **Local meta snapshot**: `draft-meta.json` in the logs folder is a version 1 JSON object with `source`, `updated`, optional `owned` filter, `brawlers` (tier S-D, score 0-1, counters, synergy) and `maps` (picks). **meta** writes the loaded snapshot or a starter template for the current map, **load** reads it and reports missing or invalid files in the card and the log; unknown brawler ids and maps are ignored, scores clamp to 0..1 and duplicate ids collapse.
- **Fits the shell**: dark by default, short hover motion from the shared buttons, RGB accent follows the theme, labels stay lowercase, the panel re-fits when narrow rows wrap, and the map button cycles only the maps of the current mode. Renders: `docs/renders/draft-1920x1080.png`, `draft-1440x900.png`, `draft-390x844.png`.
- Tests: 8 new `tests/test_draft.py` cases (snapshot cleaning, template round trip, missing/broken files, sample rules, meta lift and reasons, owned filter, map resolution) plus 1 hidden Tk test in `tests/test_ui_app.py` (load, template export, meta rows, reasoning line, map cycle). The headless slice is 2818 tests; the full tree is 3050 tests (232 Tk-window checks). Sources: Draft Lookout (draft board with picks, counters and reasons), BrawlVision (per-map/per-mode battle history), Brawlify (brawler stats and streaks), PylaAI (local dashboard). See `docs/ROUND72.md`.
- Sample rules and limits: local files and saved matches only; no external API, no telemetry, no screen OCR. A snapshot is the player's own notes, not live game data; the picker's base fit stays shown beside the draft score.

# VANTA 0.5.67

A tilt guard, best time to play and brawler win streaks, all from the matches this app recorded.

- **Tilt guard**: `coach.tilt_guard()` counts consecutive losses at the newest end of the decided history and warns at three in a row; open sessions do not extend or break the run. Profile adds a `break:` line only when it fires; the Markdown and HTML reports add `tilt:`.
- **Best time to play**: `coach.best_time_report()` splits dated decided matches into four local six-hour bands (night 00-06, morning 06-12, afternoon 12-18, evening 18-24). It names the best band only with six dated decided matches in total and three in that band; otherwise it says how many more games it needs. Profile shows `best time:` when the sample is enough; both reports include it.
- **Brawler streaks**: `coach.brawler_streaks()` tracks current and best win runs per brawler from oldest to newest; a top streak needs three decided matches on that brawler and a three-win run. Profile shows `streak:`, and the reports include it.
- Tests: 3 new `tests/test_coach.py` cases and 1 hidden Tk test in `tests/test_ui_app.py`; the HTML report test also checks the new lines. Sources: Brawl Planet, Brawlify, BrawlIQ (hour-of-day win rate and tilt detection), Brawl Vision and Brawl Insights. See `docs/ROUND71.md`.
- Sample rules and limits: only saved local matches with a timestamp count for time bands; undated rows stay out; no external API, no telemetry, no invented rates.

# VANTA 0.5.66

A weekly recap, a per-mode breakdown and a self-contained HTML coach report, on top of the per-mode pick and coach CLI from 0.5.65.

- **Weekly recap**: `coach.weekly_recap()` compares this week with the week before from dated saved matches (last 25 kept rows). A week with no decided match has no win rate, and the delta only appears when both weeks have a decided sample; rows without a timestamp stay out. Profile shows a `week:` line; the coach report adds `week:` and the HTML report includes it.
- **Mode breakdown**: `coach.mode_breakdown()` adds sessions, W-L, win rate, goals and time per mode and the report adds a `## by mode` table; Profile shows a `modes:` line once two modes have decided matches.
- **HTML coach report**: `coach.coach_report_html()` renders one self-contained dark HTML page (flat styling, no scripts, every cell escaped); `export_coach_html()` writes `coach-YYYYMMDD-HHMMSS.html` and the Markdown export now writes the HTML beside it. Profile has a small **html** button that exports it and logs the path.
- Tests: 3 new `tests/test_coach.py` cases (weekly split and undated rows, mode breakdown, dark/escaped HTML export) and 1 hidden Tk test in `tests/test_ui_app.py` for the `week:`/`modes:` lines and the **html** button. Headless slice 2807 tests, full suite 3037 tests (230 Tk-window checks).
- Sources: Brawlify player progress (battle log, brawler stats, win rate, active days, streak), BrawlPlanet (battle history and win rates per brawler), BrawlUp BrawlScore (recent trend and performance by mode), Brawl Insights (filters and long-term stats). See `docs/ROUND70.md`.

# VANTA 0.5.65

A per-mode pick from your own matches and the coach report on the command line.

- **Mode pick**: `Learning.mode_rows(mode_id)` returns one row per brawler for one mode (or every mode), and `coach.mode_brawler_report(learning, mode_id)` picks the brawler with the best decided record in that mode: two finished matches in that mode minimum, larger sample and brawler id break ties, a brawler played only in open sessions stays listed without a rate, and an empty mode says how many decided matches it still needs. Profile adds `best in <mode>: <brawler> W-L (rate)` to the coach note only when the pick exists, and the coach Markdown report adds a `## mode pick` section.
- **Coach CLI**: `python -m vanta coach [--mode ID]` prints the same report on stdout, reads `learning.json` and writes nothing; `--mode all` (default) pools every mode and an unknown mode id exits 2 with the mode list.
- Tests: `tests/test_coach.py` adds a mode-pick case (sample minimum, open-only rows, per-mode separation, confident flag); new `tests/test_coach_cli.py` (default, `--mode` filter and writes-nothing check, unknown mode exit 2); `tests/test_ui_app.py` checks the Profile `best in Bounty` line. Headless slice 2804 tests, full suite 3033 tests (229 Tk-window).
- Sources: BrawlIQ (win rate by brawler and mode, sample visible), BrawlUp BrawlScore (brawlers picked against live tiers, sample size), Brawl Tools (best brawlers and results by game mode); see `docs/ROUND69.md`.

# VANTA 0.5.64

An own-data training focus, recent-form comparison and a matches CSV beside the coach report.

- **Training focus**: `coach.training_plan()` picks the brawler that needs practice from decided matches only (at least two finished matches and at least one loss, lowest win rate first, larger sample breaks ties) and suggests the own-data playstyle pick when one has enough finished matches. Profile shows a `focus:` line in the coach note; a brawler that only wins is never flagged and the line stays hidden until the sample exists.
- **Recent form**: `coach.form_comparison()` compares the newest five decided matches with the previous five (win rate, record and goals per match for each window) and adds a `form:` line only when both windows are full. The coach Markdown report adds a `## focus` section with both lines.
- **Matches CSV**: the coach export now also writes `matches-YYYYMMDD-HHMMSS.csv` with when, mode, brawler, brawler name, playstyle, result, goals and seconds (plus `export_matches_csv()` for callers that only want the CSV). Local only, no telemetry.
- Tests: `tests/test_coach.py` adds three cases (focus sample rules and playstyle suggestion, form window comparison, report/export CSV); `tests/test_ui_app.py` checks the Profile focus/form lines and the exported CSV. Headless slice 2800 tests, full suite 3029 tests (229 Tk-window).
- Sources: BrawlStarsAICoach player-stats (find the pattern, choose one thing to work on, check the sample behind a win rate), BrawlUp BrawlScore (coach action plan and recent trend from real battles), Brawl Vision (unlimited per-brawler history) and Brawl Tools (battle insights: recent form, best brawlers). See `docs/ROUND68.md`.

# VANTA 0.5.63

A hold-line playstyle parameter and a one-file diagnostics bundle.

- **Hold line**: `parameters.engage` (0.25..1.0) is the share of the brawler's
  own attack range the universal brain holds while it fights. 1.0 stands at
  the edge of the range, 0.5 half way in; omitted keeps the 0.85 line and the
  per-pressure share the brain always used, and a garbage or out-of-range
  value falls back to it. `universal.pyla` is v1.9, the parameter validates
  beside the health fractions and `strafe`, reaches `options["engage"]`, is
  editable with `vanta pyla edit engage=0.6`, survives `export`, and shows on
  the Debug playstyle card.
- **Diagnostics bundle**: Debug **bundle** writes one
  `bundle-YYYYMMDD-HHMMSS.zip` under the logs folder with `diagnostics.txt`
  (the same report **save** writes), `console.txt` (the last 12,000
  characters of the console) and `settings.json` (version, active playstyle
  and saved settings). A failed write is a sentence in the header's receipt,
  never an uncaught exception.
- Tests: `tests/test_engage_param.py` (16: validation, editor, export, the
  brain's hold line at default / 0.5 / 1.0 and the fallback on garbage or an
  out-of-range option) and two bundle cases in `tests/test_debug_brain.py`.
  Headless slice 2797 tests, full suite 3025 tests (228 Tk-window).
- Sources: PylaAI's playstyle options on the dashboard and its one-button
  timing report, Alyp's Debug report beside the engine view, and brawlfarm's
  settings panel; see `docs/ROUND67.md`.

# VANTA 0.5.62

A closing session summary, a win-rate trend sparkline on Profile and a clear
notice when the coach changes its playstyle pick.

- **Session summary at close**: every match recorded during this run is kept
  in `SessionController.run_rows`; closing the window writes
  `session-YYYYMMDD-HHMMSS.md` and `.json` under the logs folder with matches,
  W-L, win rate, goals, total time and time per brawler, logs the path, and
  saves `last_session_summary` in settings. Profile shows the last session
  line (matches, rate, goals, brawlers with time) above the coach note.
- **Coach playstyle change notice**: after each learned match the app compares
  the own-data recommendation with the last seen pick per mode
  (`coach_seen` in settings). When it changes and differs from the active
  file, the Playstyles coach shows `coach changed to <new> (was <old>)` with
  its record and rate, logs the change, and offers `ok` to dismiss it. Using
  the new pick clears it.
- **Profile trend**: `coach.win_trend` groups decided matches into windows of
  four (up to six windows, oldest to newest) and reports the delta between
  the last two. Profile draws a flat sparkline beside the form note and
  prints `trend 50% -> 75%`; with fewer than eight decided matches it says
  how many are still needed instead of calling a trend.
- Tests: `tests/test_coach.py` adds session summary and win-trend cases;
  `tests/test_ui_app.py` adds the closing summary, coach notice and trend
  sparkline checks. Headless slice 2779 tests, full suite 3007 tests
  (228 Tk-window).
- Sources: Brawl Planet player tracker (long-term win rates per brawler),
  Brawl Stats Analyzer (battle history and per-brawler rates), BrawlIQ
  (win-rate trend and tilt detection) and Brawlest methodology (sample
  behind every rate); see `docs/ROUND66.md`.

# VANTA 0.5.61

Each recent session keeps its playstyle, and the coach report prints the match
table.

- `Learning` now stores the cleaned playstyle basename with every recent
  session (`recent` rows in `learning.json`), and exposes
  `recent_rows(mode_id=None, limit=None, decided_only=False)` with cleaned
  lowercase names, safe types, newest first and a hard cap of 25.
- The coach Markdown report (`export` on the Profile coach card) adds a
  **recent matches** table for the ten newest sessions: local time, mode,
  brawler name, playstyle, result (`win`/`loss`/`open`), goals and match time.
  Older learning files without playstyle load as empty names; the report says
  `no recent matches recorded yet` when there is nothing to show.
- Tests: `tests/test_learning.py` checks playstyle cleaning, reload
  persistence, mode filter, decided-only filter and limit; `tests/test_coach.py`
  checks both playstyle rows in the exported Markdown. Same test counts as
  0.5.60 (headless slice 2777, total 3002).
- Sources: the open-source trackers that keep a per-match history beside the
  aggregate rate; see `docs/ROUND65.md` for the coach gap notes.

# VANTA 0.5.60

A fourth playstyle parameter for the fighting walk's weave, and the Debug
report as a file.

- Playstyle parameter `parameters.strafe` (0.0 to 1.0 rad): the angle the
  bundled `universal.pyla` (v1.8) weaves off the straight line while it
  fights. 0 walks the line straight, 1.0 is the widest weave; omitted keeps
  the 0.45 rad the brain always used, so existing files and bench numbers
  are unchanged. `vanta pyla edit mine --set strafe=0.2` sets it and
  `export` keeps a declared value. The Debug `playstyle` card shows the
  declared `strafe` beside the health fractions, with `default` where the
  brain's own value is in effect.
- Debug **save**: the report the page shows is written as
  `diagnostics-YYYYMMDD-HHMMSS.txt` under the logs folder; **copy** and
  **save** share one builder, so both carry the same grouped text. A failed
  write shows its own error line in the header instead of raising.
- Regression tests: `tests/test_strafe_param.py` (16), two debug-save cases
  in `tests/test_debug_brain.py`, the `strafe` row case there, and
  `tests/test_playstyle_combat.py` pinned to v1.8. Headless slice 2777
  tests, full suite 3002 tests (225 Tk-window).
- Sources: the open screen-only bots ship scriptable playstyle files and a
  dashboard that states what is in effect; Apple HIG on feedback; see
  `docs/ROUND65.md`.

# VANTA 0.5.59

The coach now reads the playstyle a session really ran and turns the app's own
finished matches into two decisions: which playstyle is working in this mode,
and which brawler is paying off.

- Playstyle coach: `Learning` version 3 stores sessions, finished matches, wins,
  losses and goals per mode and playstyle file (version 1/2 files still load).
  The Playstyles page shows the suggestion with its sample, lists the top
  playstyles of the mode, and offers `use best` to switch the active file. A
  file with fewer than two finished matches is never recommended; missing files
  are excluded; the label says `small sample` until four finished matches and a
  rate of at least 55%.
- Brawler progress on the Profile page: every coach row carries its five-match
  block progress (`3/5`), the best brawler keeps its own-data record, and the
  coach card gains `pin best` (pins the brawler with the best decided win rate,
  at least two finished matches) and `export` (writes `coach-YYYYMMDD-HHMMSS.md`
  with the overall record, brawler table and playstyle table for the mode).
- Regression tests: `tests/test_coach.py` (10), two coach cases in
  `tests/test_ui_playstyles_state.py`, one windowed coach case in
  `tests/test_ui_app.py`, and `tests/test_learning.py` updated to version 3.
  Headless slice 2759 tests, full suite 2984 tests (225 Tk-window).
- Sources: the paid client's coach is a black box; Apple HIG on feedback that
  shows the sample behind a number, and the repo's own honesty rule for
  `Learning` (open stops are not losses).

# VANTA 0.5.58

A third playstyle health threshold for the super, and the active playstyle's
declared parameters on the Debug page.

- Playstyle parameter `parameters.super_hp` (0.05 to 0.95): the health
  fraction below which the bundled `universal.pyla` (v1.7) spends its super.
  Declared, the super is held above that line as a panic button and spent at
  or below it, on both the engine-gated path and the fallback super path;
  without it the engine's hit-chance gate decides alone, as before. A frame
  with no health reading never vetoes the super. The header validates it
  beside `withdraw_hp` and `gadget_hp`; `vanta pyla edit mine --set
  super_hp=0.4` sets it and `export` keeps a declared value.
- Debug page: a `playstyle` card names the active `.pyla` file and the
  parameters its header declares (`aggression`, `withdraw_hp`, `gadget_hp`,
  `super_hp`, dodge overrides), with `default` where the engine's own value is
  in effect. The header is validated without running the body; a file that
  does not validate shows its own error line under the card and prints the
  same lines in the copy report.
- Sources: the HUD reports `player_hp` as a 0..1 bar, so every threshold is
  the same unit; Apple HIG on state feedback (say the value that is in
  effect, not a blank); see `docs/ROUND64.md`.

# VANTA 0.5.57

The auto next row in Settings becomes a three-way flow: off, next match or rematch.

- Settings → auto next is a cycling ghost button with three saved modes:
  `off` (one match, nothing queues after the result), `next match` (the
  default: the lobby route with `PROCEED` and `PLAY`), and `rematch` (the
  result panel's `PLAY AGAIN`, with the new match owned by the same cycle).
  The hint under the row follows the mode. Old settings files with only the
  boolean keep working: `false` reads as off, `true` as next match.
- `FarmCycle` gains `rematch=False`. With the flag off it never taps
  `PLAY AGAIN` (the 08:41/08:44 idle-kick signature stays closed); with the
  flag on it taps `PLAY AGAIN` once after the result, retries if the panel
  stays, falls back to `PROCEED` if the tap is refused, and keeps combat
  ownership across the next match frame.
- Live route: `--rematch` selects the rematch flow and `--no-fullauto` plays
  one match; `live_command` maps the saved mode to those flags. The queue
  countdown log says `rematch in N s` or `next in N s`.
- Shadow proof: `RematchFlowTest` drives a `ShadowDevice` through lobby,
  match, victory panel and the next match; two captured taps reach the
  shadow command log and nothing is sent to a real device. Settings tests
  cover the round-trip of all three modes and the cycle order
  off → next → rematch → off. The Home renders are refreshed at 1920x1080
  and 1366x768 (dark and rgb).
- Sources: Apple HIG Toggles (radio buttons for more than two exclusive
  options) and USWDS segmented button guidance (make the current state
  unambiguous); see `docs/ROUND63.md`.

# VANTA 0.5.56

A second health threshold in the playstyle header and the engine's combat
answer on the Debug page.

- New validated playstyle parameter `parameters.gadget_hp` (0.05 to 0.95, a
  health fraction in `player_hp` units): the engine passes it to the
  playstyle's `options` as `gadget_hp` unless the caller set its own value.
  `universal.pyla` v1.6 spends its one gadget charge below that fraction and
  re-arms it above (a heal or a new life); omitted, the gadget fires below the
  withdraw threshold as before. The editor accepts `--set gadget_hp=0.45`,
  `export` keeps a declared value, and a legacy file with no `parameters`
  changes nothing.
- Debug page: the `last frame` card gains three readings from the engine's own
  combat answer: `target` (distance in tiles and health), `super` (`fire` or
  `hold` with the hit chance) and `shells` (in the air and the bodies
  reloading). The copy report keeps the engine's reason whole. The frame
  message carries the block as `decision`, read back from
  `PlaystyleAPI.last_view`; a frame without one prints dashes, never zeros.
- New tests: `tests/test_gadget_param.py` (15) and
  `tests/test_debug_decision.py` (8). The headless slice is 2715 tests and the
  tree counts 2938.
- README, `playstyles/README.md`, `playstyles/index.json`,
  `docs/PLAYSTYLE_FORMAT.md`, `docs/ARCHITECTURE.md`, `docs/UI.md` and
  `docs/ROUND62.md` follow the two features.

# VANTA 0.5.55

A playstyle health threshold and an all-time records card land in the playstyle
header and the History page.

- New validated playstyle parameter `parameters.withdraw_hp` (0.05 to 0.95, a
  health fraction in `player_hp` units): the engine passes it to the
  playstyle's `options` as `withdraw_hp` unless the caller set its own value.
  `universal.pyla` v1.5 disengages below it when declared; omitted, the brain
  keeps the computed mode, solo and pressure thresholds. The editor accepts
  `--set withdraw_hp=0.6`, `export` keeps the value when the template declares
  one, and a legacy file with no `parameters` changes nothing.
- History gains an all-time `records` card: longest session, fastest win, most
  matches in a day, best win-rate day, most kills and most damage, each with
  the date (and mode) it happened. A day needs three decided matches for the
  win-rate record; a draw, a failed run, a zero-second clock and a damaged row
  are skipped, and an empty history prints dashes instead of zeros.
- New tests: `tests/test_withdraw_param.py` (12) and `tests/test_records.py`
  (10): parameter range, type checks, options flow, the universal retreat and
  the records rules plus the card rendering. The headless slice is 2692 tests
  and the tree counts 2915.
- README, `playstyles/README.md`, `playstyles/index.json`,
  `docs/PLAYSTYLE_FORMAT.md`, `docs/UI.md` and `docs/ROUND61.md` follow the
  two features.

# VANTA 0.5.54

Tilt guard, streaks and shareable session recaps land in the History and Home pages.

- Tilt guard: Settings row cycles off, 2, 3 or 5 losses in one sitting and saves the choice (`tilt_guard`). Home shows `N losses in a row · break at N` and, at the cap, `break suggested · 10 min`. A win or a gap over 30 minutes resets the run; unreadable rows are skipped.
- History streaks card: best win run, worst loss run and the current run (`W3` / `L2`) from the same indexed logs.
- History actions: `copy recap` copies a seven-day plain-text card (record, win rate, net trophies, best brawler and mode, goal days, best streak) and saves it; `md summary` writes a markdown and JSON summary of the scanned sessions, capped at 5,000 rows and counting unreadable rows.
- Settings and History fit checks cover the new row and the four header buttons at 1366x768; labels stay lowercase and motion stays 160 ms with reduced-motion honored.
- README no longer claims Heist and Hot Zone play without an objective: the zoned playstyles use objective geometry, still no screen read of the zone.

# VANTA 0.5.53

The harness now fuzzes any playstyle, the bundled files survive it, and Gem Grab plus Hot Zone / Heist brains ship with the app.

- New bundled `showdown_survivor.pyla` for Solo Showdown: escapes the poison gas first, collects power cubes while safe, keeps a shooting band, finishes weak enemies in reach and backs off to cover against two nearby bodies. All ten bundled files pass `fuzz --all` at 200 seeds.
- Stronger `zone_holder.pyla` v1.1 (shoots the enemy safe in Heist, shell dodge, cover retreat, stays on the zone), `gem_grabber.pyla` v1.2 (shell dodge, cover retreat) and `bounty_hunter.pyla` v1.1 (shell dodge, cover retreat). Sandbox bench: Heist 0% -> 100%, Hot Zone deaths 0.3 -> 0.0 and damage taken 1.70 -> 0.51, Gem Grab damage taken 0.62 -> 0.17.
- `vanta harness fuzz --playstyle PATH` fuzzes one playstyle and `--all` fuzzes
  every bundled file with a per-file report and an exit code.
- `universal.pyla`, `trio_hybrid_p11_community.pyla` and `trio_showdown_v4.pyla`
  no longer lose the frame on a missing helper, a dead range read or an
  out-of-range stick vector. All bundled files pass fuzz --all.
- New bundled `bounty_hunter.pyla` for Bounty and Knockout: keeps a shooting
  band of `keep_distance` tiles from the nearest enemy, fires inside attack
  range, supers in reach and backs off below `retreat_at` health (slides
  sideways when the map edge blocks the retreat). All nine bundled files pass
  `fuzz --all` at 200 seeds.
- The capture-choice test now keeps the window source mocked for both calls,
  so the headless suite passes on a desktop with real windows.
- New bundled `gem_grabber.pyla` for Gem Grab: chases a loose gem from
  `find_gem()` inside `gem_radius`, walks back to the centre or
  `objective_point`, shoots and supers in reach, and backs off below
  `retreat_at` health. A missing or raising gem helper costs the gem read,
  not the frame.
- New bundled `zone_holder.pyla` for Hot Zone and Heist: holds the objective,
  fights in reach, supers when ready and retreats below 34% health.
- New `rgb` option in the settings theme row (next to dark and light): the
  dark ramp with an accent that walks the hue wheel every 9 s (title rule
  redrawn on each tick, frozen for hidden windows and systems with animations
  off). Contrast floors hold at every hue; `theme: "rgb"` survives a restart.
- New renders at 1920x1080 and 1366x768 in `docs/renders/`; the 1366x768 rail
  switches to compact spacing at 800 px so both footer links stay visible.

# VANTA 0.5.53

The Updates page now answers from a six-hour cache, so a launch does not wait
on GitHub:

- A background check reuses the saved release answer for six hours. Only a
  click on **check now** skips the cache and asks GitHub again.
- A failed background check never replaces a good answer with an error. A click
  that fails names the failure in its own line and keeps the last release it
  saw under it.
- The cache lives beside the app's other data, is written atomically and is
  bounded: a corrupt or missing file is a cache miss, not a crash.
- The page still shows installed, latest and published versions, the changelog,
  the release link, the download and the restart action. Download size and
  SHA-256 are verified before a file is staged.
- Updates remain opt-in: with the policy set to **notify only**, nothing is
  downloaded until the button is pressed.

The 0.5.52 window check, the Home goal strip and the 1120x700 floor stay as
they were. The headless suite, the installer dry-run and the documentation
checks pass.

`VANTA.exe` is an unsigned Windows preview. Windows SmartScreen may warn.
