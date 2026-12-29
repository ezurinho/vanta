# Session report · VANTA

Generated: **2026-12-08 15:55** · Source: match JSONL

## Previous batch (3/4)

The table below is the evidence from the previous batch. The batch for this request is at the end and closed **0 matches**. They are not mixed.

| Metric | Value |
| --- | ---: |
| Matches | 4 |
| Decided | 4 |
| Wins | 3 |
| Losses | 1 |
| Win rate | 75% |
| Kills | 15 |
| Deaths | 4 |
| K/D | 3.75 |
| Damage | 98 584 |
| Taps | 165 |
| Accepted taps | 165 |
| Net trophies (4 rows) | 20 |
| Streaks | 0 current · 3 best |

## Matches

| Time | Mode | Brawler | Result | K / D | Damage | Taps | Accept. | Trophies | Panel |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 2026-12-08 15:26 | Brawl Ball | Bull | LOSS | 1 / 4 | 11 126 | 35 | 35 | 15 637 → 15 631 | yes |
| 2026-12-08 15:29 | Brawl Ball | Brock | WIN | 7 / 0 | 54 030 | 73 | 73 | 15 631 → 15 641 | yes |
| 2026-12-08 15:32 | Brawl Ball | Brock | WIN | 4 / 0 | 15 636 | 37 | 37 | 15 641 → 15 651 | yes |
| 2026-12-08 15:34 | Brawl Ball | Brock | WIN | 3 / 0 | 17 792 | 20 | 20 | 15 651 → 15 657 | yes |
- Profile at close: **15 657** trophies. The difference from 15,643 (+14) includes the earlier Knockout loss (-6), which is outside these 4 rows; the Brawl Ball batch adds +20.

## Real cycles outside the 3/4

- `live-01-20261208T150843_brawl_ball.jsonl`: result n/d, 48 taps, 82.34 s, no kills/damage (no readable panel). Archived, not deleted; not part of the 3/4.
- `live-01-20261208T152045_brawl_ball.jsonl`: result n/d, 16 taps, 50.37 s, no kills/damage (no readable panel). Archived, not deleted; not part of the 3/4.
- `live-02-20261208T151020_brawl_ball.jsonl`: result loss, 17 taps, 85.76 s, no kills/damage (no readable panel). Archived, not deleted; not part of the 3/4.
- `live-03-20261208T151310_brawl_ball.jsonl`: result n/d, 151 taps, 216.48 s, no kills/damage (no readable panel). Archived, not deleted; not part of the 3/4.

## Recorded deaths

- This batch has no death events in the JSONL: the HUD did not read the player's own bar on the deaths that the panel does count, so no cause is invented for a death.

## Known limits

- Only matches with a final record (`end`) count; an open or interrupted match is not counted as a win or a loss.
- The `—` cell means the field is not in the log, never an invented zero.
- Trophies show only when the log has both the before and the after total; if OCR fails, the frame is saved and the field stays empty.
- K/D and damage come from the result panel; when OCR could not sign them, the row keeps `stats_source` so it shows the value came from a panel transcription and not an automatic read.
- K/D and damage are not derived from another metric.
- Saved panels: 4 of 4 matches. A match with no PNG does not show an invented capture in the detail.
- Incomplete fields in this day: none.

## Real attempt of this batch (2026-12-08 17:00)

- **Closed matches: 0/4.** They are not counted as wins or losses.
- The real lobby was detected and the bot tapped **PLAY**. In the first run the game went through the loading screen and entered a Brawl Ball match; in later runs the Idle Disconnect modal was already open and the RELOAD taps did not close it.
- The match could not be played: the bot did not move the character and the game showed **Idle Disconnect**. The recovery attempt did not close the modal with the configured taps or with Android Back.
- Main cause: the real MuMu modal did not receive the recovery taps; the emulator input channel still needs to be confirmed (the capture does reach 60-90 fps). The 1920x1080 control layout is also not confirmed.
- **There are no kills, damage, trophies or combat taps to report from this batch.** No numbers are invented.

## New captures (2026-12-08)

- UI rendered with `scripts/screenshots.py` on a private desktop, with no visible window: `docs/home.webp`, `docs/dashboard.webp`, `docs/queue.webp`, `docs/brawlers.webp`, `docs/playstyles.webp`, `docs/profile.webp`, `docs/settings.webp`, `docs/updates.webp`.
- Match: `captures/audit/now2.png` is the last real MuMu frame. It shows **Idle Disconnect**, not a played match. There is no combat capture from this batch that can be presented as a win.
- The new per-user installer is at `installer/install-vanta.ps1`; it creates desktop and Start Menu shortcuts and keeps the data. No new release was built: that part is still pending.

## New UI

- Eight screens rendered with no visible window (see docs/*.webp).
- Mode cards without the technical "Objective 0.7" bar; the name, format and win sentence remain.
- 224 px sidebar; no sandbox/simulation words on the main face.
- Combat capture: not available; the real frame ended in Idle Disconnect.

## Process and windows (close)

- Rule applied: after the owner's notice, no window was opened and `VANTA.exe`, `python -m vanta.ui` or any UI script was not launched.
- Final check with `Get-CimInstance Win32_Process`: there are no `VANTA.exe` or project Python processes. Only two `pythonw.exe` processes unrelated to the project remain (`zen_guard.py` and `warp_keeper.py`).
- Captures: the eight `docs/*.webp` images were generated before the notice; the capture script was not run again after it.
- Suite: `scripts/headless_suite.py` ran **1234 tests, 3 skipped, OK**. The full Tk suite was not run after the notice because of the absolute ban on windows.
- Ruff: clean.
- Main limitation: **0/4 real matches**. The bot detects the lobby and presses PLAY, but the game does not accept the recovery taps; there are no wins, trophies or damage to report.

## Input batch (2026-12-09)

- `ScrcpyControl` was added: a standalone `scrcpy-server` in `app_process`, with no video or audio, and a control socket on `127.0.0.1`. Touches use the 32-byte scrcpy 5.0.1 message. New tests check the handshake, the touch message, the key and the fallback.
- The bot tries scrcpy first and uses `input touchscreen tap/swipe` only if the server does not start. `input tap` is no longer the main path.
- **A real touch could not be tested**: the MuMu instance is stopped. Launching it on a private desktop returned `VERR_NEM_VM_CREATE_FAILED` and did not open ADB. There is no device to compare `adb shell input`, `input touchscreen`, scrcpy or sendevent.
- So: **0/4 matches, 0 accepted touches, 0 trophies**. No numbers are invented.
- The first launch on a private desktop showed no window. The second one did open `Android Device` on the normal desktop; it closed at once. See the incident at the end. VANTA and no UI script were launched.

### Window incident (required)

- On a second try to start MuMu on a private desktop, the `Android Device` window appeared on the normal desktop. The parent process did not inherit the private desktop.
- It was detected at once: `hide_window`, `shutdown` and closing the child processes. The window is no longer open. The try was not repeated.
- This breaks the zero-window rule. It is noted; the emulator start is not tried again in this batch.
- Command of the try: `MuMuManager.exe control --vmindex 0 --version 12 launch`. Result: `launch_err_code: -6805`, `VERR_NEM_VM_CREATE_FAILED`, no ADB.

## Batch 2026-12-09: BlueStacks with Hyper-V

- MuMu is still blocked: `VERR_NEM_VM_CREATE_FAILED` with Hyper-V/VBS active. Windows was not touched and no restart was asked for.
- BlueStacks `Pie64` started with Hyper-V and exposed ADB at `emulator-5554` (before, `127.0.0.1:5555`). Brawl Stars was installed.
- The window stayed off-screen with the WinEvent guard. VANTA and no Python UI were opened.
- Touch tested: `input tap` closed the purchase dialog; `input touchscreen tap` went back from the Brawl Pass; scrcpy control tapped after the handshake retry. Tests in `captures/audit/tap-input.png`, `captures/audit/touchscreen-back.png` and `captures/audit/scrcpy-control3.png`.
- Real matches: 4 started. Two panels confirmed:
  - Trio Showdown, Rank 3, +3 trophies: `captures/audit/result-rank3.png`.
  - Trio Showdown, Rank 4, -1 trophy: `captures/audit/result-rank4.png`.
  - Brawl Hockey: two more matches played by the bot; the panel was not captured because the cycle lost the screen and stopped. Logs `logs/live-bluestacks8.jsonl` and `logs/live-bluestacks9.jsonl`.
- The classifier now accepts the match HUD (`Teams left` + joystick) when the player bar is hidden in a bush. The stage stays in MATCH for 30 frames with no bar. A Brawl Pass screen is named before the bar scan so its green progress does not open the input gate.
- 106 focused tests green and ruff clean. The full suite did not complete: its emulator tests try to relaunch MuMu and were cut. The full suite is not claimed green.
- Pending from the owner: close the pending Google Play transaction in BlueStacks (`Please wait. Transaction is pending.`). That layer covers the lobby and makes some taps land on the Brawl Pass.


## MuMu batch (2026-12-09)

MuMu started with ADB `127.0.0.1:16384` and the window stayed off-screen.
The input that worked was `adb shell input touchscreen tap` with frame coordinates 1920x1080. The scrcpy control server of this build mapped a PLAY touch to the top-right menu and opened "Exit Brawl Stars?"; so the farm uses the ADB path.

| Time | Mode | Brawler | Result | Trophies | Panel |
| --- | --- | --- | --- | ---: | --- |
| 2026-12-09 00:00 | Brawl Ball | Hank | WIN | +10 | `captures/audit/panel-01-victory.png` |
| 2026-12-09 00:04 | Brawl Ball | Hank | LOSS | -1 | `captures/audit/panel-02-defeat.png` |
| 2026-12-09 00:20 | Brawl Ball | Hank | WIN (no panel) | +10 (lobby notice) | no |
| 2026-12-09 00:30 | Brawl Ball | Hank | open | n/d | no (Idle Disconnect) |

- Panels confirmed: **2 of 4**. The third win was seen in the lobby `+10` notice, but the panel was not captured; it does not count as a panel.
- The fourth match ended in `Idle Disconnect` because the bot did not move the character in time.
- Kills, damage and before/after trophies are not invented: the field stays `n/d` when the panel does not sign it.
- Auto-learning: the full cycle never closed a match with the panel detected, so this batch did not add a new row to the learning file. Capture and recording are implemented, but were not exercised end to end.

### Later tries (same batch)

- 00:36 Brawl Ball match: the score reached 0-1 and ended in `Idle Disconnect`; there was no result panel.
- 00:39 and 00:41: the cycle fell into `Idle Disconnect` again and the daemon restarted the live loop. The RELOAD tap at `(634,626)` did return to the lobby.
- 00:44: the game stayed at `Cannot Rejoin Battle` at 50%; RELOAD returned to the lobby.
- Real trophies at close: **15757** (the last try lost 1).
- The daemon auto-restart works, but the full-auto cycle still cannot last for hours: it loses the thread between result, respawn and dialogs. The daemon was stopped so it would not keep giving away trophies.


## Automatic farm (new cycle)

| Time | Mode | Brawler | Result | Panel | Trophies | Failure |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-09 01:00:58 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:01:58 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:06:38 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:07:27 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:07:33 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:07:47 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:08:00 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:13:11 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:13:56 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:02 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:06 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:14:13 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:17:34 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:18:29 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:20:18 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:21:04 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 01:23:44 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:27:21 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:31:28 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 01:32:17 | auto | hank | unknown | no | n/d | match_unknown |


## Soak test (60 min, 2026-12-09)

- Live loop start: **01:31:15**. Mode: **Brawl Ball** (Sunny Soccer).
- First lost match: **01:32:08**, at **53 s**, state `lobby_without_panel`. The panel was not confirmed; it closed as `n/d`, not as a loss.
- Second match: **01:33:29**, at **2 min 14 s**, state `MATCH -> unknown`.
- The cycle stayed in **PICK** (`brawler_select` switching with `lobby`). The last live mark is **01:34:47** (3 min 32 s); I stopped it, it did not die on its own. It did not reach 60 minutes.
- Matches recorded in the run: 2; panels confirmed: **0**.
- Lost panels: **100 % (0/20 in the cycle history)**.
- State that fails most: **disconnect (10/20)**, then `lobby_without_panel` (9) and `match_unknown` (1).
- Real trophies before/after: **15757 / 15757**, net **0**. No trophies were invented.
- The daemon auto-restarts, but the cycle cannot last for hours. `VANTA Farm` is still **Disabled**.
| 2026-12-09 02:36:34 | auto | hank | unknown | no | n/d | lobby_without_panel |
| 2026-12-09 02:38:02 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:38:39 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:39:28 | auto | hank | unknown | no | n/d | disconnect |
| 2026-12-09 02:46:37 | auto | hank | unknown | no | n/d | lobby_without_panel |


## PICK / OCR / renderer batch (2026-12-09, 02:20-03:00)

### Short result

- **10 clean minutes: no.** No run completed 10 minutes without a stuck state or a shop screen. The longest run in this batch was **180 s** (test10), but with false `disconnect` reads and no confirmed panel; later runs stopped at **42-60 s** after landing on an offer or the Brawl Pass. The 60-minute test was not launched.
- **PICK: not solved live.** The detector set `pick_ready=True` once on a real capture (`captures/audit/test16-now.png`, action 0.808/0.878), but no run reached a real `pick_confirm`: the cycle reached the screen, did not recognize it in time and `confirm_timeout` pressed BACK. It is still the main blocker.
- **Trophy OCR:** lobby `15757` validated in `back5`, `final-lobby3` and `lobby-now3`; panel `+0` validated in `after-match-wait` and `+10` in `farm-test2-2`. No panel was confirmed live, so the panel read rate of this batch is **0 %**; the lobby trophies were read before each PLAY try.
- **Bad captures:** test11 counted **26+** black frames and entered a reload loop every 3 frames. It was fixed with a 20 s wait and a maximum of 3 reloads; it was not measured again in a clean run.
- **Renderer:** reload by `force-stop` did not recover the black SurfaceView; **HOME + relaunch Brawl Stars** did recover it. The guard now does that, with a cooldown and a limit of 3.
- **Shop / Brawl Pass:** a PLAY tap landed on a Brawl Pass page and opened the purchase sheet. It was closed with BACK/X and `com.android.vending` and `com.google.android.gms` were stopped when Google Play showed "Transaction is pending". **No purchase was confirmed; gems are still at 190.** Incident in `logs/purchase-incidents.jsonl`.
- **`VANTA Farm` task: Disabled** (checked with `schtasks /query`). It was not re-enabled because the 60 minutes did not pass.
- **Suite:** 1269 headless green, 3 skipped; ruff clean. The full Tk suite was not opened because of the zero-window rule.

### What the owner needs

1. A clean, stable PICK screen (capture + button coordinate) to close the only open culprit.
2. Decide if the bot may close automatic offers (Starr Drop, Buffies, UNLOCK A RANDOM BRAWLER) with BACK/X; today it only blocks them and waits.
3. Test 10 minutes in a session with no pending offers and, only if that passes, the 60 minutes.

### Honest note: 3/10

Safety improved: a Brawl Pass page is no longer confused with a match and PLAY uses a point measured inside the button. But the cycle did not complete 10 minutes, PICK was not verified live and the panel was not read in any real match of this batch. It is not an autonomous farm yet.
| 2026-12-09 03:59:28 | auto | hank | unknown | no | n/d | match_unknown |
| 2026-12-09 04:06:58 | auto | hank | unknown | no | +0 | result_timeout |
| 2026-12-09 04:11:02 | auto | hank | defeat | no | -6 | result_timeout |
| 2026-12-09 13:09:52 | brawl_ball | bull | defeat | no | n/d | result_timeout |
| 2026-12-09 13:20:00 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:21:15 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:23:34 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:29:50 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 13:30:32 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 13:31:42 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:39:19 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:45:04 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 14:47:30 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 14:49:15 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:50:27 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 14:51:27 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:52:05 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 14:57:14 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:00:50 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 15:01:17 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:03:55 | brawl_ball | bull | unknown | yes | n/d | - |
| 2026-12-09 15:04:48 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:05:36 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:12:05 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 15:12:38 | brawl_ball | bull | unknown | no | n/d | disconnect |
| 2026-12-09 22:35:26 | auto | bull | unknown | no | n/d | match_unknown |
| 2026-12-09 23:25:44 | auto | bull | unknown | no | n/d | unknown |
| 2026-12-10 00:32:08 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:51:33 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:51:45 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 01:54:02 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 02:38:46 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 02:40:06 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 03:07:52 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 03:45:19 | auto | bull | unknown | no | n/d | panel |
| 2026-12-10 04:44:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 04:46:44 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 04:49:02 | auto | bull | unknown | yes | n/d | - |
| 2026-12-10 04:51:18 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:01:22 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:03:26 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 06:07:26 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:21:00 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:37:25 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:41:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:43:00 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 06:52:31 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:53:39 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:55:02 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 06:56:31 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 06:58:28 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 06:59:38 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:16:56 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 07:17:57 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:20:13 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:23:05 | auto | bull | draw | yes | n/d | - |
| 2026-12-10 07:27:00 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:29:58 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 07:51:00 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 07:52:11 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:54:15 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 07:59:21 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 08:01:36 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 08:02:31 | auto | bull | unknown | no | +0 | lobby_without_panel |
| 2026-12-10 08:08:58 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 08:39:46 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 08:41:40 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 08:44:25 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:11:46 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:14:05 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 09:16:56 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 09:25:18 | auto | bull | victory | yes | n/d | - |
| 2026-12-10 09:26:41 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 09:29:29 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 09:50:05 | auto | bull | victory | yes | +0 | - |
| 2026-12-10 09:53:52 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 10:43:12 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 10:48:39 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 11:11:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 11:24:56 | auto | bull | victory | no | n/d | panel |
| 2026-12-10 11:37:58 | auto | bull | victory | yes | n/d | - |
| 2026-12-10 11:43:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:11:30 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:33:47 | auto | bull | unknown | no | n/d | lobby_without_panel |
| 2026-12-10 12:36:21 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:37:53 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 12:42:26 | auto | bull | victory | yes | n/d | - |
| 2026-12-10 12:56:12 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 14:44:50 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 14:46:38 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 14:58:57 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 16:17:36 | auto | bull | unknown | no | n/d | disconnect |
| 2026-12-10 16:23:11 | auto | bull | victory | yes | n/d | - |
| 2026-12-10 16:28:27 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 16:33:27 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:36:38 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:39:01 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:45:29 | auto | bull | defeat | yes | n/d | - |
| 2026-12-10 16:47:25 | auto | bull | unknown | no | n/d | reward_no_panel |
| 2026-12-10 16:52:28 | auto | bull | defeat | yes | n/d | - |
