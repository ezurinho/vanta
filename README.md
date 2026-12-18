# VANTA

VANTA reads the screen and plays Brawl Stars in a local sandbox, or on an emulator or phone with an explicit command. It sends input only when you arm it.

Release [0.5.79](https://github.com/ezurinho/vanta/releases/tag/v0.5.79) (2026-12-18) adds the live draft state: the History draft co-pilot card takes enemy brawlers one by one in the new enemy box (name or id, then Enter) and shows the snapshotted answer for each (`live: vs Bull: Shelly`); assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`, a `why:` line explaining the ban, the pick and each answer, and a `winrate:` line by mode and map from the own record and the snapshot (`winrate: mode own 75% (3-1) · map 52%`; `map no data` when the snapshot has none). The snapshot accepts optional `winrate` values on brawlers, maps and modes (a fraction or a percent). The updater was verified end to end against the real 0.5.78 release: it checks the API, picks `VANTA.exe` (exe-only release beside `SHA256SUMS.txt`), downloads and matches the SHA-256.

Release [0.5.78](https://github.com/ezurinho/vanta/releases/tag/v0.5.78) (2026-12-18) adds draft history: `vanta draft --mode bounty --history [--result w|l]` saves the draft brief to `draft-history.json` in the logs folder (last 10, newest first) and prints the history line; `--result w` or `--result l` alone marks the newest saved draft; the History draft co-pilot card shows a `history:` line under the brief; assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`.

Release [0.5.77](https://github.com/ezurinho/vanta/releases/tag/v0.5.77) (2026-12-18) adds the draft brief: `vanta draft --mode bounty --brief [--vs bull]` prints one line with the top ban, the first pick and the snapshotted answer to the foes; the History draft co-pilot card shows the same line under the status; assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`.

Release [0.5.76](https://github.com/ezurinho/vanta/releases/tag/v0.5.76) (2026-12-18) adds ban advice: `vanta draft --mode bounty --ban` ranks the strongest threats to ban from the local snapshot over the full pool (owned filter lifted, `--banned` skips names already off the board); the live draft read answers the ban phase with `ban <name>` targets instead of a pick; the History draft co-pilot card gets a **ban** button that swaps the three rows for the ban targets; assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`.

Release [0.5.75](https://github.com/ezurinho/vanta/releases/tag/v0.5.75) (2026-12-18) adds `vanta draft --grab [X,Y,W,H]`: it grabs the screen (or one rectangle) into a temporary PNG and reads it like `--shot`; a full 1920x1080 draft fixture (`tests/fixtures/draft/`, rebuilt by `tools/make_draft_fixture.py`) proves the reader on a real-size screen; the workspace has a simple/advanced toggle (simple by default, saved) and the update chip only shows when a newer release exists; assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`.

Release [0.5.70](https://github.com/ezurinho/vanta/releases/tag/v0.5.70) (2026-12-17) adds the draft plan (three pick steps with reasons and fallback fills) on top of the updater fix; assets are `VANTA.exe`, `LICENSE` and `SHA256SUMS.txt`.

## Install

1. Download `VANTA.exe` from the release page. It needs no installer.
2. From a source checkout, run `install.cmd`. It creates a private Python runtime and leaves `vanta.cmd` in the folder.
3. Run `vanta.cmd setup --lang en` to find the device, then `vanta.cmd doctor --lang en` for the environment report.

## Use

- Sandbox: set `VANTA_SIM=1` before `VANTA.exe` (PowerShell: `$env:VANTA_SIM=1; .\VANTA.exe`). Home starts a match with the bundled maps and styles and does not open Brawl Stars.
- Live: run `vanta.cmd --check --lang en` until it says `READY`, rehearse with `vanta.cmd --shadow 20`, then arm it with `vanta.cmd --live 15 --arm --allow attack`. Auto next has three modes in Settings: off (`--no-fullauto`), next match through the lobby (default), or rematch (`--rematch`, the result panel's PLAY AGAIN).
- Stop with Ctrl+C or create `%TEMP%\vanta.stop`. A second live session is refused while `session.lock` exists.
- Helpers: `python -m vanta setup`, `python -m vanta doctor`, `python -m vanta pyla`, `python -m vanta harness`, `python -m vanta capture`, `python -m vanta bench` and `python -m vanta coach`.
- The **playstyle harness** (`python -m vanta harness check`, `fuzz`, `replay`, `validate`, `doctor`, `update`) runs the checks, the fuzzer and the match-log report of the old `pyla-playstyles` repository. `VANTA_CONFIG=/path/to/config.json` runs the app on a file-based config instead of `settings.json`; every key is the same.
- Engine check without a device: `vanta.cmd --selftest`.

## Features

- Screen-only engine with a headless test suite and an optional ONNX model you provide.
- Flat Home brief: last 7 days, daily match goal, goal streak, tilt guard line and the setup checks.
- Tilt guard: off, 2, 3 or 5 losses in one sitting; Home says how close the next break is and suggests a 10 min pause.
- Coach from own matches: the playstyles page names the playstyle file with the best decided win rate in the current mode (two finished matches minimum, sample shown, one click to use it); the profile shows per-brawler win rate, five-match block progress, a pin-best action and a Markdown coach report export that names the playstyle of the ten newest matches. The profile coach note also names the best own brawler in the current mode (`best in <mode>: <brawler> W-L (rate)`, two finished matches in that mode minimum, so a brawler that only wins elsewhere is never crowned). `python -m vanta coach --mode gem_grab` prints the same report on stdout without writing a file; `--mode all` (the default) pools every mode and an unknown mode id exits 2.
- History: win rate by brawler, weekday, hour and mode; trophy drawdown and underwater runs; a 14-day line; streaks card with best win run, worst loss run and current run; records card with the all-time longest session, fastest win, most matches in a day, best win-rate day, most kills and most damage (a day needs three decided matches for the win-rate record).
- Playstyle parameters: a `.pyla` header may declare `parameters.withdraw_hp` (0.05 to 0.95), the health fraction below which the bundled universal brain disengages, `parameters.gadget_hp` (0.05 to 0.95), the health fraction below which its one gadget charge is spent (it re-arms above that line after a heal or a new life), and `parameters.super_hp` (0.05 to 0.95), the health fraction below which the super is spent: declared, it is held above that line as a panic button and fires at or below it; omitted, the engine's own chance gate decides as before. The header may also declare `parameters.strafe` (0.0 to 1.0 rad), the angle its fighting walk weaves off the straight line: 0 walks the line straight, omitted keeps the 0.45 rad the brain always used. The header may also declare `parameters.engage` (0.25 to 1.0), the share of the brawler's own attack range the brain holds while it fights: 1.0 stands at the edge of the range, 0.5 half way in, and omitted keeps the 0.85 line and the per-pressure share the brain always used. Omitted health thresholds keep the values the brain computes from the mode, the clock and the number of enemies in reach; the `vanta pyla edit` command sets any of the three health fractions, `strafe` and `engage` in the header.
- Coach extras: Profile adds a `week:` line comparing this week with the week before (dated saved matches, no zero baseline without a decided sample), a `modes:` line with W-L per mode once two modes have decided matches, and an **html** button that writes one self-contained dark `coach-YYYYMMDD-HHMMSS.html` report (no scripts, escaped cells) beside the Markdown and CSV exports; the Markdown report adds a week line and a `## by mode` table.
- History actions: **copy recap** copies a seven-day plain-text card and saves it; **md summary** writes a markdown and JSON session summary beside the logs.
- Draft ban advice: `python -m vanta draft --mode bounty --ban` prints the three strongest threats to ban from the local snapshot over the full pool (the owned filter is lifted: a ban target is the enemy's pick), with the same draft score and reasons as the pick rows; `--banned bull,piper` skips names already off the board and `--json` prints the same object (`draft.ban_advice`). Without a snapshot it says `local fit only`. The live read answers the ban phase (fewer than six bans read) with `ban <name>` targets; the History draft co-pilot card has a **ban** button that swaps the three rows for the ban targets and back.
- Draft answers: `python -m vanta draft --mode gem_grab --vs bull,piper` ranks the local counters to the picks the other side already took (`draft.vs_picks`), with `--json` for the same object.
- Draft brief: `python -m vanta draft --mode bounty --brief [--vs bull] [--banned piper]` prints `brief · <mode> · <map>` and one line: the top threat to ban (ranked modes), the best first pick and the snapshotted answer to the foes (`draft.team_brief`); the History draft co-pilot card shows the same `brief:` line under the status. `--json` prints the object.
- Draft history: `python -m vanta draft --mode bounty --history [--result w|l] [--json]` saves the brief to `draft-history.json` in the logs folder (last 10, newest first) and prints `history · N drafts` and `last: <mode> · ban <name> · pick <name> · w`; `--result w` or `--result l` alone marks the newest saved draft. The History draft co-pilot card records each new brief and shows the same `history:` line under the brief.
- Live draft state: the History draft co-pilot card has an enemy box (type a brawler name or id and press Enter, or the `enemy` button; up to five enemies, `clear` empties them). Each enemy added in turn updates `live: vs <foe>: <answer>` (or `vs <foe>: no counter`) and the brief's `answer <name> to <foes>`; the picks skip the enemies. `why:` explains the ban, the pick and each answer (`ban own 3-1 in bounty · meta S · map pick #1 · ...`). `winrate:` reads the own record for the mode (`mode own 75% (3-1)`) and the snapshot map rate (`map 52%` or `map no data`); `draft.normalise_snapshot` accepts optional `winrate` on brawlers, maps and a `modes` object (fraction 0..1, percent or `55%`). `draft.live_draft()` and `draft.winrate_table()` are pure helpers; `draft.team_brief()` now carries `why` for the ban, pick and answer.
- Live draft read: `python -m vanta draft --mode gem_grab --read "bans: piper
- Draft screen read: `python -m vanta draft --mode gem_grab --shot shot.png` matches each slot of `draft-layout.json` (normalized rectangles for `bans`, `allies`, `foes`) against `draft-templates/<id>.png` with a small grayscale thumbnail comparison, then prints the same `live draft` answer as `--read`. With no layout or no templates it says so and names no brawler. `python tools/make_draft_templates.py shot.png --out draft-templates --crop bull=0.05,0.10,0.08,0.06` crops the bank from a screenshot you supply.
allies: shelly
foes: bull"` turns the names seen on the draft screen into the draft state (bans, allies, foes, unknown, conflicts) and answers for the side on turn (`draft_reader`), with `--json` for the same object.
- Draft screen grab: `python -m vanta draft --mode gem_grab --grab 0,0,1920,1080` grabs that screen rectangle (or the primary monitor when no value is given) into a temporary PNG and reads it like `--shot`; `--layout` and `--templates` point at the bank when it is not next to the screenshot. `vanta/core/screencap.py` does the grab with Pillow's `ImageGrab` and reports a clear error when Pillow is missing or the grab fails.
- Workspace modes: the header `simple`/`advanced` pill switches the rail; simple (default) keeps the play pages, settings and updates, advanced opens every page. The choice is saved as `ui_mode` in settings. The update chip only shows when a newer release exists.
- Draft co-pilot: History opens with three local picks for the current mode and map. Each row shows the draft score, the base fit, own W-L once two matches are decided, the local meta tier and score, map pick rank, counters, synergy and why it ranks there. `draft-meta.json` in the logs folder adds a local meta snapshot (tiers S-D, scores, map picks, counters, synergies and an optional owned pool); **meta** writes the loaded snapshot or an editable template, **load** reads it with a visible error on missing or broken files, and **map** cycles the maps of the current mode. Without a snapshot the card says `local fit only`; no network and no invented data.
- Settings: tilt guard row cycles off, 2, 3 and 5 and saves the choice.
- Debug: the last frame carries the engine's combat answer as three more readings: the chosen target (distance in tiles and its health), the super gate (`fire` or `hold` with the hit chance) and the shells in the air with the bodies reloading. The copy report keeps the engine's own reason whole, and **save** writes the same report as `diagnostics-YYYYMMDD-HHMMSS.txt` under the logs folder, so a bug report travels as a file. The `playstyle` card names the active file and the parameters its header declares (`aggression`, `withdraw_hp`, `gadget_hp`, `super_hp`, `strafe`, `engage` and the dodge overrides), with `default` where the engine's own value is in effect; a file that does not validate shows its own error line under the card. **bundle** writes one `bundle-YYYYMMDD-HHMMSS.zip` under the logs folder with the report, the last console lines and the settings snapshot, so a bug report travels as a single file.
- Check my setup: installed and latest version, game link, missing data and last error.
- One-pixel rules, solid fills, no gradient or shadow. Readable at 360 px.

## Command-line options

`python -m vanta` accepts `--version`, `--selftest`, `--ui`, `--input-bench`, `--bench`, `--practice`, `--map`, `--no-record`, `--bench-aim`, `--update`, `--check`, `--repo`, `--lang`, `--matches`, `--mode`, `--seed`, `--playstyle`, `--no-lead`, `--solo`, `--brawler`, `--frames`, `--ban`, `--brief`, `--history`, `--result`, `--banned`, `--vs`, `--read`, `--first`, `--shot`, `--layout`, `--templates` and `--grab`.

`python -m vanta.live` accepts `--version`, `--check`, `--bench`, `--bench-out`, `--shot`, `--step`, `--replay`, `--dodge-replay`, `--dodge-report`, `--crop`, `--shadow`, `--live`, `--arm`, `--allow`, `--max-actions`, `--source`, `--max-size`, `--max-fps`, `--bit-rate`, `--window`, `--serial`, `--layout`, `--hud-layout`, `--playstyle`, `--playstyle-dir`, `--brawler`, `--mode`, `--fps`, `--warmup`, `--slow-capture`, `--keep-playing`, `--full-auto`, `--no-fullauto`, `--rematch`, `--brawlers`, `--auto-pick`, `--touch-limit`, `--menu-layout`, `--auto-log`, `--model`, `--model-classes`, `--device`, `--json` and `--lang`.

`python -m vanta.gui` accepts `--version`, `--selftest`, `--out`, `--mode`, `--background`, `--minimized`, `--silent` and `--ui-smoke`. The live command also accepts `--no-overlay` and `--ui-status PATH`.

`setup` adds `--profile-dir`. `capture` adds `--record`, `--replay`, `--seconds` and `--max-frames`. `bench` adds `--pipeline`, `--seconds`, `--moving`, `--fixture`, `--scenarios`, `--sizes` and `--budget-ms`.

## Updates

The **Updates** page shows the installed, latest and published versions, the changelog, a release link, **check now** and, when the policy allows it, **download update** and **restart VANTA**. The automatic launch check reuses a six-hour cache under the app data folder, so a launch does not wait on GitHub; a click on **check now** always asks. A failed background check keeps the last good answer and names the failure in its own line. A download verifies the published size and SHA-256 before it is staged, and a staged update is applied on restart. With the policy set to **notify only**, nothing downloads until the button is pressed.

## What it does not do

- No armed full-auto session has run against Brawl Stars. The lobby, brawler, result and disconnect rules are tested on drawn frames.
- No OCR for brawler names, popups, the mode, the score or the map.
- No visual safe or zone detector. Heist and Hot Zone use the objective geometry with the bundled `zone_holder` playstyle, not a screen read of the zone.
- No model weights ship with VANTA. No account system, cloud queue or telemetry.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the account banned. Use an account you are willing to lose.

MIT license. See [docs/VERIFY.md](docs/VERIFY.md) for the setup checks.
