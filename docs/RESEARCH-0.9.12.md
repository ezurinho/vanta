# Research for round 0.9.12

Date: 2026-12-23. Scope: what the installed exe and the farm still miss after
0.9.11.

Sources read: PylaAI's premium page and README (Early Access v1.2.2: projectile
detection and dodging, HP/team/ammo, brawler identity, HUD reader, mode
counters, gas zone, DirectML and CPU, MuMu input, session stats, game mode
recovery, win-streak targets, Discord queue control, AFK-teammate avoidance;
Free v0.8.23: new v16 models, frozen screen restart, restart after five
minutes without seeing the player, Bo queue warning, Brawlidays presents and
Buffies claw machine, emulator delay test, five languages; Stable v1.1:
pathfinding, predictive aim, API trophy autofill and Push All 1k,
multi-instance, bush camper, boxes/cubes/ball, per-brawler playstyle),
PylaAi-XXZ's README (Showdown trio, analog joystick, teammate follow and
spacing, passive roam, poison fog avoidance, wall-based unstuck and semicircle
escape, place-based trophy tracking), Pyla-RL's README (aimbot, dodgebot,
analog joystick, teammate follow and spacing, fog escape, wall unstuck,
trophy tracking, farm plan queue, Push All 1k, API autofill, multi-instance,
performance profiles, update pill, English and Russian, Discord and Telegram,
crash and feed recovery, idle dialog, F8 pause), brawlfarm's README (Trio
Showdown, ladder and prestige modes, session scheduler, many instances, local
panel, alerts, never-spend rails, shadow mode, showdown maps, play training),
Alyp's README (Trophies, Matches and Wins targets, per-brawler styles, API
key, `.pyla` import up to 1 MiB, profile 4 MiB, power saver, Debug benchmark,
portable install), Pyla-RL's Portuguese Android section (YouTube live through RTMPS, a
validation campaign of three wins in a row per brawler and mode, and a combat
catalog), brawlstars-freegift (daily free gift through store cookies) and
BrawlZone (stats site). VANTA's own code was read for the farm cycle, the
resources module, the OCR reader, the overlay, the cup watch helper, the
build script, the farm plan, the farm stats file and the Brawlers page. The
0.9.11 release exe was listed with `pyi-archive_viewer` to see what the
installed build really carries.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Installed exe data folder | PylaAI and Pyla-RL ship an installed build that keeps its data between runs. | A frozen exe unpacked its files into a temp folder and wrote the match ledger, live stats, overlay file and OCR crops there; the folder is deleted on exit, so History and the overlay lost the run. `history_week` already looked in the app data logs first. |
| Installed exe OCR | Both bots read the screen in their installed build. | The 0.9.11 exe archive had no `ocr_windows.ps1`, no RapidOCR, no Tesseract and no Pillow: the build excluded PIL and never bundled the script. `_crop` returned None without PIL, so every number read came back empty. |
| Installed exe helpers | The overlay card and the cup watch helper run beside the farm. | `spawn_overlay` and `_launch_cup_watcher` started `sys.executable -m ...`. A frozen one-file exe ignores `-m` and runs its GUI entry, so the installed exe opened a second app window instead of the overlay card or the helper. |
| Push all | Pyla-RL has Push All 1k; PylaAI has Push All below target. | The farm plan could hold 12 rows and the farm already wrote the collection grid's trophy counts to `farm-stats.json`, but there was no button to fill the plan from them. |

## What we implemented

1. **Farm data root** (`vanta/core/resources.py`, `vanta/core/farm.py`,
   `vanta/core/live.py`, `vanta/core/overlay.py`): `resources.farm_root()`
   returns the app data folder when the exe is frozen and the checkout root
   in development. `FarmCycle` takes `data_root`; with no explicit root it
   uses `farm_root()`, and an explicit `root` keeps its data beside it. The
   match ledger, the live stats file, the overlay root, the OCR crops and the
   debug captures all use `data_root`; `root` still holds the bundled OCR
   script. The live route hands the overlay the data root.
2. **Installed exe OCR** (`scripts/build_exe.py`): the build bundles
   `scripts/ocr_windows.ps1` under `scripts` and stops excluding Pillow, so
   the Windows OCR reader works in the installed exe.
3. **Installed exe helpers** (`run_gui.py`, `vanta/core/overlay.py`,
   `vanta/core/cupwatch.py`, `vanta/core/farm.py`, `scripts/build_exe.py`):
   `run_gui.py` gains `--overlay-run` and `--cupwatch-run`, which run the
   overlay and cup watch mains in this process and never hand off to the
   launcher. `overlay.overlay_command` and `cupwatch.watch_command` pick the
   frozen or checkout form; the cup watch helper takes `--data-root` for its
   logs and captures and imports OpenCV lazily. The build adds a hidden
   import for `vanta.core.cupwatch`.
4. **Push all** (`vanta/core/farmplan.py`, `vanta/core/farmstats.py`,
   `vanta/ui/pages/brawlers.py`, `vanta/ui/i18n.py`): `PUSH_TARGET` is 1000
   and `push_all_plan(trophies, target, limit)` returns the rows for every
   known brawler under the target, lowest trophies first, plus how many did
   not fit. `farmstats.stats_paths()` names the app data stats file and the
   checkout one; `read_grid_trophies(paths)` reads `brawler_trophies_map`
   from the newest readable file and skips broken or empty ones. The Brawlers
   page gains a `push all` button in the targets row; it fills the farm plan,
   refreshes the card and logs `plan built · N brawlers` (with the left-out
   count when the queue is full), or leaves the plan alone with `no trophies
   read yet` or `every brawler is at 1000 or more`.
5. **Tests** (`tests/test_round213.py`, 29 checks): the frozen farm root and
   data root, explicit root and data root, the live overlay root, the overlay
   and cup watch commands, the cup watch data root and mismatch exit, the
   `run_gui` helper entries and handoff skip, the build script contract,
   `push_all_plan` sort, unknown names, bad values, limit, skipped count,
   custom target and empty input, `read_grid_trophies` newest file, broken
   and empty files, cleaned values, `stats_paths`, and the windowed push
   button, its log lines and the targets row fitting the hero at 1120x700 in
   English and Spanish.

## What we did not do

- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **Discord / Telegram remote and webhooks**: network features outside the
  local-only rule.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **AFK-teammate avoidance**: needs teammate state reads VANTA does not have.
- **Emulator recycle by memory**: MuMu stays closed on the owner's PC while
  the crew works, and the daemon already restarts MuMu after two failures.
- **Daily wins presents and Buffies**: needs a reward calendar and OCR on
  daily screens; not enough evidence in the captures.
- **Battery stop and YouTube live**: phone-only and streaming features
  outside the desktop farm.

## Sources

- https://github.com/PylaAI/PylaAI
- https://github.com/xxz-888/PylaAi-XXZ
- https://github.com/CodeBanana69/Pyla-RL
- https://github.com/as9p/brawlfarm
- https://github.com/sonREvenge/Alyp
- https://github.com/Scooper54/brawlstars-freegift
- https://brawlzone.net
