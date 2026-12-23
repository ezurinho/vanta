# The live session: MuMu, off-screen, armed

This page records the session the daemon runs on this machine. It is a map of
the code and the logs, not a results table: match outcomes and rates belong to
`logs/farm-matches.jsonl` and `logs/farm-live.out`.

Nothing here opens a window on the desktop. The emulator is moved off-screen
before it renders its first frame, and the capture is headless.

## 1. The guard comes first

`scripts/mumu_guard.py` runs before the emulator launches. It installs a
WinEvent hook for window create/show, then scans once a second. Every window
whose process image is `MuMuNxDevice.exe` is moved to `-30000,-30000`, marked
`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW` and shown with `SW_SHOWNOACTIVATE`.

It is shown, not hidden: MuMu stops rendering a hidden guest, and a paused
match never ends. The guard writes one line per moved window to
`logs/mumu-guard.log`.

## 2. The emulator and the game

The daemon reads `MuMuManager.exe info -v 0`. If the instance is not started it
runs:

```
MuMuManager.exe control -v 0 launch
```

It waits up to 120 s for `is_android_started`, then connects the documented
serial and requires `get-state` to answer `device`:

```
adb connect 127.0.0.1:16384
adb -s 127.0.0.1:16384 get-state
```

The game check is `adb shell pidof com.supercell.brawlstars`. If the process is
absent, the daemon starts it and waits up to 45 s:

```
adb -s 127.0.0.1:16384 shell am start -n com.supercell.brawlstars/.GameApp
```

The device profile on this machine is 720x1280 at 240 dpi. The game draws
landscape, so the captured frame is 1280x720.

## 3. Screen recovery before the loop

The daemon grabs one frame and reads it with `ScreenVision`. If the screen is
the idle-disconnect dialog, it taps the measured RELOAD point twice. A
connection lost or session conflict dialog gets four taps on its measured
Try again / Reload button with a 2, 4, 8 and 8 s wait. If the dialog survives
its taps, it force-stops the game and starts it again. A lobby or a match is
left alone. Before the loop, `ensure_game` also reads the resumed activity:
when Brawl Stars is alive behind another app, it brings the game back to the
front instead of starting a second copy.

The daemon also counts repeated failures. Two MuMu ready failures run
`MuMuManager control -v 0 restart` and then try the normal launch again. Two
game failures run `am force-stop` and start Brawl Stars again. Two stalled
live loops in a row restart the game as well; a clean exit resets the stall
streak. The first failure only waits 15 seconds.

## 4. The armed command

`scripts/farm_daemon.py` runs exactly this:

```
.venv\Scripts\python.exe -u -m vanta.live --live 7200 --keep-playing --arm
    --source adb --warmup 20 --max-size 1280 --serial 127.0.0.1:16384
    --layout config/mumu-1920.json --playstyle <saved or universal>
    --brawler <first plan brawler> --brawlers <plan or bull,brock>
    --brawler-targets <plan targets, wN for streaks, winsN or matchesN> --trophy-stop <saved stop or 0> --mode auto
    --allow attack --max-actions 5000
    --no-overlay --auto-log logs/farm-auto.jsonl
    --ui-status logs/farm-status.jsonl
```

What each part does:

- `--arm` is the only flag that lets the route touch the device. Without it the
  same flags record commands and send nothing.
- `--source scrcpy` starts `scrcpy --no-window --no-playback --record`; the
  recording is decoded with OpenCV. No scrcpy window exists.
- `--max-size 1280` keeps the capture at 1280x720. The previous 720-wide
  capture came back 720x404, and the layout guard refused it because gadget and
  hypercharge were closer than two button radii. At 1280 the guard passes.
- `--playstyle universal` selects the bundled playstyle that reads
  `best_target` and `super_shot`.
- `--allow attack` permits attacks only. The super and the gadget are not sent
  even when the engine proposes them; the input gate blocks them.
- `--keep-playing` watches for the player bar after a match and plays the next
  one instead of exiting.
- `--no-overlay` keeps the click-through farm card off the desktop. The card
  was visible during the 22:05-22:35 run; the flag was added after that.
- `--auto-log` writes the full-auto event log under `logs/`.
- `--auto-pick` is **not** passed: on this build the collection picker did not
  find a SELECT button and the route entered `brawler_select` repeatedly. The
  session relies on the brawler already selected in the lobby. The picker fix
  is one of the three paths this pass is working on.
- The brawler list, targets, trophy stop and playstyle come from the saved
  settings, so the farm plan built on the Brawlers page reaches the night farm.
  A streak row is passed as `bull=w3`, a wins row as `carl=wins10` and a
  matches row as `shelly=matches25`. With no plan the daemon keeps
  `bull,brock` and `universal`; with no trophy stop it passes no flag.
- Farm hours: when `farm_hours` is set, the daemon waits outside the window in
  one-minute chunks (the stop file still ends it) and inside the window it
  shortens `--live` to the time left, never under 60 seconds. Off is always on.
- Frozen screen: a frozen frame for a full minute restarts Brawl Stars even
  when the game process is alive in front (`am force-stop`, then the hidden
  `monkey` launch, recorded as `reload_restart`). A good frame or any other
  bad-frame reason resets the timer.
- Installed exe: a frozen exe keeps the ledger, stats, overlay and OCR crops
  in the app data folder (`resources.farm_root()`), and the overlay card and
  the cup watch helper start through the exe's own entry flags
  (`--overlay-run`, `--cupwatch-run`) instead of `-m`, so the installed exe
  no longer opens a second app window for them. The build bundles
  `scripts/ocr_windows.ps1` and Pillow, so the Windows OCR reader works in
  the installed exe.
- Capture profile: Settings (advanced) has a `capture profile` row that
  cycles balanced, low-end, quality and high-ips. The live route passes
  `--max-size`, `--max-fps` and `--bit-rate` for the choice; balanced keeps
  the engine defaults, so the stream flags only change when a profile is
  picked.
- `--ui-status` writes one status line a second; the daemon restarts the live
  loop when that file stops changing for 180 seconds (`VANTA_FARM_STALL`).

The environment for the child process is fixed in the daemon: `VANTA_ADB`,
`VANTA_ADB_SERIAL`, `VANTA_SCRCPY`, `VANTA_INPUT=adb` and
`VANTA_INPUT_FLIP_Y=0`.

## 5. Restart and stop

When the live loop exits, the daemon waits 15 s and starts it again, unless
the status file's last result says the farm plan finished or the trophy stop
was spent: that is a clean end and the daemon stops. The same loop repeats the
guard, the emulator check, the game check and the screen recovery first. The
emulator check gets two failures before a MuMu restart, the game check gets
two failures before a game restart, and two stalled live loops in a row
restart the game. A stop file at `%TEMP%\vanta.stop` ends the daemon between
runs; it does not interrupt a running match.

## 6. Where the evidence is

| File | What it holds |
|---|---|
| `logs/mumu-guard.log` | each window the guard moved off-screen |
| `logs/farm-daemon.log` | launch, ready, live-loop start/exit, recovery |
| `logs/farm-live.out` | the live route's frames, stage, HUD and dodge lines |
| `logs/farm-auto.jsonl` | the full-auto cycle events |
| `logs/farm-matches.jsonl` | one row per match: brawler, result, trophies, deaths, panel |

## Session result, 2026-12-09

- The guard held MuMu at `-30000,-30000` for the whole session (28 samples
  over 26 minutes); ADB answered `device` in 26 of 26 checks.
- Capture and OCR worked: 10 of 10 `adb` frames at 1280x720, the lobby trophy
  total read as 15668 in 6 samples, and the stage read as lobby or
  `brawler_select` in 8 of 10.
- **0 completed matches.** One match started at 22:47 (Hot Zone) and the game
  disconnected it for idling about 11 s later: the route read `hp n/a` and its
  auto state stayed `lobby`. The log shows 1 attack and 1 move before the stop,
  not a fight.
- The picker logged `pick_step_timeout` and `pick_no_button` dozens of times
  and the route entered `brawler_select`; the Brawlers collection was open in
  the later samples, where no SELECT button exists. The exact trigger is not
  proven: a probe of the labeled lobby captures reads them as `LOBBY`, so the
  classification alone does not explain the loop.
- Ranked rejected the account's brawlers (level 11 required); the mode was
  switched to Hot Zone by hand once. The route did not switch it.
- The overlay was visible for about 30 minutes of the 22:05-22:35 run until
  the session was stopped; `--no-overlay` is now in the daemon command.
- No super was sent: `--allow attack` blocks it, and the engine's proposal was
  not logged per match.

## Segundo intento, 23:16-23:34

After the fixes landed, the game was force-stopped and started again so it
booted in the lobby instead of the Brawlers collection it had saved. The
lobby showed **HOT ZONE / Open Business** and the PLAY button.

- The soak runner started, but the farm opened the Brawlers collection from
the lobby and entered PICK: a pick tap on the lobby's big brawler opens the
brawler page and then the collection. A guard was added in `_step_pick`: a
LOBBY frame in the pick phase now returns to the lobby phase and never taps a
tile. The picker tests and ruff stayed green.
- PLAY was pressed by hand twice. Both times the game found a match ("Players
found 3/6") and the match went live (2:15 left, both teams scoring). The armed
live loop sent **0 moves and 0 attacks**: it started on scrcpy, the source was
stale, it switched to adb png, the prewarm did not pass and the HUD reported
`bars 0`. The game idle-disconnected both matches. A third run with
`--source adb` stopped the farm after "screen unknown for 25s".
- **0 completed matches again.** No ledger row, no trophy change, no dodge or
super count. The 10-match goal was not met.
- The HP recovery is proven on the 10 stored match frames (HP 1.00, ammo 0.67)
but not in a live match: the live route never delivered a frame with a bar to
the reader.

## Tercer intento, 00:00-03:00

First the input was tested alone, before any match. With MuMu off-screen and
the game in the lobby:

- a tap at (50, 355) opened the Brawlers collection from the lobby, and a tap
  at (61, 65) closed it back to the lobby. Both changes are saved in
  `logs/live-input/` (before/after PNG and the changed-pixel share). The tap
  reaches the game.
- in a live match, a 300 ms swipe from (190, 555) to (330, 500) moved the Bull:
  `locate_player_bar` returned (500, 400)-(576, 408) before and
  (530, 390)-(606, 398) after, so the player moved right and up. The swipe
  moves the brawler.

The first live result: `bars 0`. `pick_player` did find the bar at 0.56 of the
frame height, but `locate_player_bar` rejected anything outside
0.41 +/- 0.12. A player low in the arena is normal. The band is now
0.41 +/- 0.22; the saved live frame is `captures/match/042-live-low-player.png`
and the HUD read HP 96-100% on live frames. The lobby's power strip is still
rejected by the same test.

The arm was the second blocker. The prewarm demanded 8 fps; adb png delivers
3-5, so the route armed in false and sent 0 moves. The warmup threshold is now
per source (3.0 for adb), the run carries an `armed` flag, and a failed warmup
halts with the reason and the gate counts instead of running. The preflight had
the same 5 fps wall; for `--source adb` it now uses 3.0. The daemon runs
`--source adb --warmup 6`: six seconds of match warmup instead of thirty, which
was long enough to idle-disconnect the match before the first input.

What still blocks the session: the stage says MATCH in the collection (a menu
bar passes the HUD read), so the bot never fought there; a controlled 280 s run
in the collection ended with **0 attacks, 0 moves and 2130 actions blocked**.
One real match reached DEFEAT without an idle disconnect, but its run summary
was not captured. No 10-match session and no ledger row: the trophy total stays
at 15668, and the dodge/super counts are not available.

## Cuarto intento, 04:15-07:55

The state gate is now a proof, not a label. `match_signals` in `hud.py` asks
for three independent pictures of a match: the player's own bar, the dark clock
pill with its glyphs at the top, and the lit attack ring. The stage is MATCH
only with that proof. Measured on the curated probe: **11 of 11** match frames
prove; **0 of 226** menu frames do (40 lobby, 40 brawler_select, 40 offer, 26
loading, 40 disconnect, 40 matchmaking). The auditor then measured every frame
in `captures/states`: **184 of 340** match frames prove (54%), and 16 result
plus 9 brawler_select frames prove. Many labels in that 2,214-frame set are
known to be wrong, but the gate is not solved: a match frame that loses the
proof gets no input, and a menu that wins it could. Result and brawler_select
nodes are now rejected before the proof can open the input gate. The exact
seconds are still not decoded (the
real rounded font does not match the 3x5 digit table); the clock pill is
visible, its value is not. The Hot Zone red/blue score did not fire on the 11
real frames, so it stays a diagnostic, not a requirement.

The farm now presses PLAY on the yellow-button proof after a ten-second grace,
not on the trophy OCR; the OCR keeps failing and that is what parked the bot in
`auto lobby` for minutes. A frame the scene reader calls UNKNOWN but with a
yellow PLAY is treated as the lobby: an ad sheet covered the lobby art and the
farm stopped 13 s into a playable lobby. The lobby nudge is off (it opened the
Bull card, then the collection), a brawler card is a pick only within 25 s of
our own PLAY, and anything else in the collection leaves with Android BACK.

Ledger rows now carry `brawler`, `mode`, `result`, `trophies_before`,
`trophies_after`, `deaths`, `avoidable_deaths`, `dodges_good`, `dodges_total`,
`supers_fired` and `actions_sent` (null when the engine cannot read it, never
an invented zero). A row with `panel: false` is a disconnect, not a match; the
soak counts only rows with a result panel.

What happened in the live run: the farm reached the lobby and pressed PLAY on
its own, then the proof said MATCH and the prewarm armed with three proof
frames. The bot still sent **0 moves and 0 attacks** (0 blocked), so the match
idled out. Two rows were written, both `panel: false` disconnect rows (10.7 s
and 41.3 s). **0 completed matches**; no trophy changed (15668). The remaining
blocker is the brain's player detector: the proof and the HUD see the bar, the
playstyle gets no player and proposes no action.

## Quinto intento, 02:20-03:00

The brain now sees the player through the same bar the proof reads. The live
frame's proof bar becomes `live_player_body` in `live.py`, and the loop uses
that body when the incremental `BarDetector` has no player. Measured on every
saved match frame: **11 of 11** find the player; the live low-player frame
reads HP **1.00** and the brain proposes **31 moves** in 0.8 s; the wounded
1080p frame reads HP **0.775**. That is the one source of truth the pass was
missing.

The attack is still conditional. On the saved frames the enemy is outside the
playstyle's range or the scene walls block the shot, so `universal` proposes
moves and **no attack**. In the live match the farm's own idle taps sent **4
attacks**; that run's report shows no playstyle move. The run ended at the
post-match "COINS x200" reward screen, the farm stayed in `in_match`, and its
recovery never reached the lobby. Rows **71 and 72** are disconnects
(`panel: false`). **0 completed matches.**

The prewarm passes now: `--warmup 20`, best streak **12** player+attack+enemy
frames. The proof's clock pill is still not seen on the live frames
(`proof_hits` 0), so the arm comes from the match gate, not the clock. The
live stage now accepts that same gate: own bar, lit attack ring and an enemy
bar, with the named menus rejected, so the playstyle can run when the clock
is unreadable (not yet re-run live). The gate's full set, measured on all
2,214 `captures/states` frames: **184/340**
match frames prove (54.1%), **191** with the 3-frame window (56.2%); **16/108**
result and **9/628** brawler_select frames prove. The 3-frame OR alone pushes
those false positives to 47 and 114, so the live hold also requires the player
bar and rejects the named menus.

## Sexto intento, 03:00-03:30

Two blockers were fixed and tested, and the live attempt failed on a third.

**Reward screens.** `farm.py` has a `REWARD` phase: a started match whose
screen is not MATCH (MATCHMAKING, UNKNOWN, OFFER, EVENT_SELECT) for six
seconds, or a frame whose top banner is white text, enters a close sequence
BACK, centre tap, continue zone, BACK, centre, with 2.5 s windows; after 16 s
it goes to RECOVER with `reward_stuck` and a reason. The ledger row closes
`panel: false` (`reward overlay without a result panel`). Real captures:
`captures/reward/coins-200.png` and `daily-wins.png`; five tests in
`tests/test_farm_reward.py`.

**Range and line of fire.** On `042-live-low-player.png` the enemy is 577 px
away and Bull's range is 204 px (the real tile is 36 px), and nine of the
eleven saved frames have no enemy: no shot there is the correct decision, and
the playstyle moves toward the enemy. The real bug was the line of sight: it
inflated every wall by `body_radius * 0.35` (~12 px), so a wall sliver a few
pixels off the line discarded a visible enemy. It now uses the shot's
projectile radius (Bull 0, default 2 px). A sliver 8 px off the line passes;
a wall across it blocks; `tests/test_attack_range.py` pins both and the real
`universal` fires past the sliver at a close enemy.

**The live attempt.** The prewarm passed (best streak 12) on a solo Showdown
with the Santa Bull. The frame showed the green player bar above the Bull, but
`find_bars` returned only two bottom HUD green buttons (fill 0.26 and 0.53 at
y 0.82-0.85) and not that bar; `locate_player_bar`'s camera anchor rejected the
buttons, so the proof had no bar, the alt gate had no player, and the stage
stayed UNKNOWN. The farm's tap guard also stopped on a "price symbol" on a
lobby offer and relaunched Brawl Stars. The match idled out; **0 playstyle
moves, 0 matches**. The ledger has **74 rows; 11 carry a result panel from
earlier sessions**, none from this attempt. The live gate and
the in-range shot are **not verified**.

## Séptimo intento, 03:40-04:00

The player bar is now found by a geometry-first pass (`find_player_bar`): a
full-resolution green run 4-14 rows tall, at least five times wider than tall,
36-110 px wide, in the camera band (x within 0.09 of the middle, y 0.34-0.60)
and near the anchor (0.5, 0.41). Colour only gates the run. The old half-scale
scan needed three rows and a 4-5 px Showdown bar had two. Measured: **11/11**
saved match frames find the player bar; **10/11** negatives do not (one brawler
card bar in an offer frame passes; the live stage rejects the named menu). The
live Santa-Bull frame itself was not captured, so the live arena proof is still
pending.

The anchor owns the player: on the saved match frames the anchor and the raw
pick agree **11/11**; on the 60-frame state sample 41 agree, 14 raw-only picks
are bottom HUD bars the anchor rejects, and 5 find nothing. A disagreement now
keeps the anchor and is logged with both centres.

The full set (2,307 frames): the raw proof finds **192/359** match frames
(53.5%), **204** with the three-frame window (56.8%); result 28.6%, brawler
select 11.6%, lobby 0.7%. The fine pass also finds menu card bars, so the raw
proof alone is weaker on menus; `live.py` rejects the named menus before the
proof is used.

The live attempt still produced **0 playstyle actions and 0 matches**. The
prewarm ran when the match was ending (best streak 1). The game then showed
"Players found 6/10" (a matchmaking screen with an Exit button), the scene
reader called it RESULT, and the farm's result phase sent result actions at it
for 166 s before the session was stopped. The result and reward paths are still
unproven live.

Two follow-ups from that frame are in this pass. The farm's result branch now
requires result evidence (an outcome, a title or a result button) and waits for
the match instead of tapping the matchmaking screen, recovering after 30 s. The
prewarm starts only after the stage has held MATCH for 3 s, because a three
frame hold at the end of a match also reads MATCH. The ledger now has 75 rows:
the 74 from the earlier sessions plus row 75, `panel:false`, written by the
stuck-result restart.

## Octavo intento, 04:41-05:05

MuMu cold-started into the daily-wins popups (MYTHIC, RARE) and an Idle
Disconnect.  The green RARE popup passed the fine player bar at x 0.485, the
scene reader called it MATCH, and the farm entered a match and ran the prewarm
on the popup: own bar 0, best streak 0.  The daemon's recovery could not close
the disconnect and restarted the game; it came back into the leftover Showdown
queue.

The prewarm now starts only when the stage has held MATCH for 3 s, the screen
reader still names MATCH, and the farm's own PLAY owns the match.  In this
session it passed twice (best streaks 6 and 9 over 20 s, 4.6-5.3 fps) and the
bot armed; it failed once (the player bar read for two samples then vanished,
best streak 2) and the loop halted instead of arming blind.  Both passes were
on the Showdown inherited from the earlier queue, so the ownership rule did not
exist yet: it landed after the session, as `_play_owned`, set only when the farm
presses PLAY and cleared at the result or the lobby.

The 87 s match that ran under the old combat gate sent **0 actions**: the gate
required `last_screen == MATCH`, and that label flickered to brawler_select and
unknown during the match.  The gate now uses the farm's own IN_MATCH plus the
live proof (`live_match`), not the menu label.  This change has not run live
yet.

The result panel reads live now: the 1280 Showdown rank panel prints
`Rank: N`, and rank 1 is the only win, so the panel's rank decides the outcome
when the trophy delta is unreadable.  On the real live panels rank 10 and rank
4 both read `defeat`; on the 140 saved panel captures 72 read as RESULT and 71
carry an outcome (the one without is a statistics screen and stays unknown).
No real DRAW capture exists; DRAW is unit-tested only.

The playstyle moved to v1.4: an enemy outside the engage range is walked
toward instead of waited on.  On the bench (20 seeds) showdown_solo goes from
0/20 wins to 15/20 (kills 0.1 -> 1.7), gem_grab stays 19/20 and brawl_ball
20/20.  It has not run in a live match yet.

The ledger has 79 rows: four new, one `panel:true` (04:49:02) with result
`unknown`, no trophies and 0 actions, two disconnects and one reward overlay.
No row in this session has the result, trophies and playstyle actions the
user asked for.

## Vigésima quinta tanda, 12:50-13:00

The row now carries the panel exit and the attack split: `exit_action`,
`exit_seconds`, `play_attacks`, `idle_attacks`, with the matching CSV columns
and a `result_exit` event.  The 12:42 victory's event says `method: continue_result`,
`screen: match`, at 12:43:53, but that name was shared by the primary and
every retry: the last press before the MATCH screen was the 7.48 s retry,
and the game may also have advanced on its own.  The step is therefore
**still unproven**.  Each press now carries its own name
(`continue_result_1s` .. `_6s`), `exit_seconds` is the tap's own elapsed and
not the wait for the next screen, and the ladder no longer taps on a frame
that has already left the panel.

The anti-idle split is live: the 12:56 row records `idle_attacks: 2`.  The
playstyle's own attacks are still the live summary's counter (`fight 16` in
the 12:42 run) and are not yet written into the row, so `play_attacks` stays
null.  The run's only new row was a 26 s disconnect with no panel; the 10
chained matches were not reached.  The stage fallback now has a unit test
(`MatchStageTest`) and the exit row has one
(`test_the_row_keeps_the_step_that_closed_the_panel`).

## Vigésima cuarta tanda, 12:30-12:45

The armed match happened.  The last link was the stage source: the HUD's
stage reader stayed UNKNOWN for whole matches at ~6 fps while the screen
reader named MATCH.  `stage_now` now also accepts `last_node == MATCH`, and
the prewarm ran and **passed** (`fps: 3.83`, 77 frames, source `adb png`,
twenty seconds, no bad frames).  The row 12:42:26-12:43:53 is a **victory
with the panel read**: 56 moves, 28 attacks, `panel: true`, 26th panel row.
`trophies_before` 15668 was read; `trophies_after` is null.  The 28 ledger
attacks include the anti-idle's taps; the live summary's own fight line says
16 attacks, and that line is the playstyle's, not the row's.  The panel's
exit fired the primary at 12:43:21 and retries at 3.4 s and 7.5 s; the lobby
was reached at 12:43:53, a 24 s gap, so the exact closing step and time are
**not proven** - the phase timeout or an `_act` timeout may have done it.  A
row that splits idle taps from play attacks and records the closing step is
the next measurement.

FPS work: the 720p raw ADB capture runs at 5.96 fps (the prewarm source), and
960x540 reaches 8.4 fps but the live refuses it: the saved profile is 720p
and `screen_check` reports the resolution drift.  The minimum the gate and
taps survive is the 720p 6 fps path; the 540p would need its own calibration
profile.  A density change during debugging left the lobby at 0.29
confidence and the game on an offer page, so the emulator was reset to
`wm size 1280x720` / `wm density 240` and a fresh daemon found the lobby.
The blind probe tap is gone; the farm's own PLAY opened every row.

## Vigésima segunda tanda, 12:05-12:15

The PROCEED-every-second variant ran live on a fresh panel: taps at 0 s and
retries at 2.05 s, 3.14 s and 18.33 s (`result_action`, `ok: true`).  The
panel did not close and the game then raised the Idle Disconnect dialog at
12:13:07.  The row 12:11:30-12:13:07 is `disconnect`, panel false, 67 moves
and **0 attacks**: movement reached the game, the attack path did not.  The
fresh panel still ignores PROCEED; only a panel about 2.5 minutes old closed
on it by hand.  The ladder (PROCEED 0,1,2,3,4,5,6 s, arrow 7.5 s, centre 9 s,
Android BACK 11 s and 13 s, force-stop and relaunch 15 s) is implemented and
unit-tested, but its timer taps do not prove the exit live.  The session run
started its own match from the farm's PLAY (row start 12:11:30), so the blind
probe tap is not needed for the start; the attack path in a live match is the next thing to check.  Trophies stay null; the ledger stays at 25 panels.

Root cause of the dud match: the prewarm gate needed five consecutive
proven frames.  At ~6 fps the spawn animation left the best streak at 3 of
5 (`match gate best streak 3 of 5 frames`), the brain never armed, and the
67 moves were the anti-idle.  The gate now also accepts the match clock over
the window: the clock pill is match-only, all 11 real match frames carry it,
and the lobby, the result panel and the false 09:29 frame carry none
(`tests/test_live_gate.py` ClockWindowTest).  This is the next thing to
prove live: one armed match with real attacks and a panel read.

## Vigésima primera tanda, 11:35-11:50

The result panel has a real exit.  On the victory capture the PROCEED button is
the blue face at (1120, 640), BGR 255,115,35, and the layout point
(0.87, 0.92) lands on it.  A tap on a settled panel closed it at once: RESULT
became a transition frame and the farm reached the lobby.  A fresh panel is
different: the primary at 0 s and a second PROCEED at 3.55 s left it on
screen, and the log shows the screen changed right after the 6.05 s
`back_to_lobby` (11:46:18 below threshold, 11:46:19 UNKNOWN, lobby 11:46:56).
So the arrow/BACK, not the 45 s timeout, is the action that coincides with the
change; the timeout BACK is unproven.  The intro animation swallows the early
buttons.  The exit ladder now is: PROCEED at 0 s, PROCEED again at 3 s, the
arrow BACK at 5.5 s, the panel centre at 8 s, Android BACK at 10 s, Android
BACK again at 12 s, and at 14 s a real force-stop and relaunch through
`restart_app` with the recover phase waiting for the lobby (it fails only
after `relaunch_timeout`).  The old `_enter_recover` on RESULT did not
restart anything and repeated the ladder every 12 s; that loop is gone.

The live match 11:37:58-11:43:18 won with the panel read: victory, 43 moves,
24 attacks, 3 kills, 0 deaths, `panel: true`, the 25th panel row.  The row
before it was a 3 s disconnect.  Trophies are still unread for the new rows
(`trophies_before` null), so no trophy delta and no avoidable count yet.

## Vigésima tanda, 11:20-11:30

The warmup no longer halts the live.  A failed prewarm returns the loop to
the farm, sets a 60 s cooldown and records `warmup_deferred` with the reason;
the farm dismisses the dialog, requeues and plays, and the next clean match
retries.  The sampling also names the real Idle Disconnect image instead of
waiting for a bar+clock+attack pattern the dialog hides: `_run_warmup` reads
the last frame with the screen reader and sets `blocked_by: disconnect`.
`captures/match11/menus/disconnect-0929.png` is the real fixture and
`tests/test_live_gate.py` pins the detection.

The run at 11:24 restarted Brawl Stars, started the live, and then sat in a
result panel the farm could not leave: `result_center`, `back_after_result`
and three `back_to_lobby` actions, 60 s apart, with the reader still in
`result`.  No match, no row.  The game state after hours of restarts is the
next blocker, not the warmup.

The ledger stays at 24 panel rows and 8/34 = 0.235 dodge.

## Decimonovena tanda, 10:40-11:00

Three session attempts, no real match.  The first started in a battle the
app had inherited; the prewarm sampled the **Idle Disconnect** dialog
(`logs/gate-fail-last.png` shows it over the battle) and both retries failed,
so the live halted.  The clock-gated keepalive cannot push while the dialog
covers the HUD.  The second run returned to the lobby, pressed PLAY, got a
reward overlay and no panel; the live ended with 0 playstyle actions.  The
third started from a full MuMu shutdown, pressed PLAY twice and ended with 12
device moves, no fight and no row.  Both late runs stopped on the farm's own
30 s lobby watchdog right after `matchmaking -> lobby`: the queue aborted and
the lobby went quiet before the next PLAY.  The watchdog is now 90 s and the
lobby keeps pressing PLAY inside that window.

The run did add one behaviour: a battle inherited at startup arms the brain
as soon as the clock pill proves a live match for three seconds, without the
farm's own PLAY.  The prewarm now waits only for the farm's matches.  This
path is unit-tested with the gate, not seen in a live match this turn.

A fourth run at 11:11 pressed PLAY and then halted on the prewarm: 125
frames, 6.22 fps, **0 proof hits** and `passed: false` twice.  The prewarm
samples the same Idle Disconnect dialog, and the farm cannot dismiss it while
the warmup owns the loop.  No new panel rows; the ledger stays at 24 panels
and 8/34 = 0.235 dodge.

## Decimoctava tanda, 10:40-11:10

The false match right after the panel is closed.  The 09:29 frame
(`captures/match11/menus/false-match-0929.png`) has no clock pill and a
bright band that the bar finder took for a player bar: `find_bars` returned
an 8 px strip and `locate_player_bar` a 4 px one.  The reader's MATCH signals
now carry `clock`, and the farm's result-to-match branch opens a row only
when that signal is true; otherwise it re-reads the panel.  A caller that
sends an observation without the key keeps the old behaviour.

Tests: the real 09:29 capture pins the missing clock, and a farm test feeds
a result, then a MATCH observation without the clock (no row opens), then one
with the clock (the row opens).  The 11 real match frames, the 08:20 lobby,
the two menus and the two Defeated frames still classify right.

Suite: 1698 tests, 4 skipped, OK.

## Decimoséptima tanda, 09:45-10:10

A disconnect no longer ends the session.  The restart budget is
`max_disconnect_restarts = 3`, each restart resets the dismissal budget, and
the relaunch wait is 90 s: the old 30 s guard stopped the run while a
force-stopped Brawl Stars was still loading (log line `relaunch did not reach
the lobby`, 29 s after the restart).  A new test feeds a second disconnect
after a successful restart and expects a dismiss, not a stop.

The run at 09:49 got a real panel row: **09:50:05 victory, 233 moves and 124
attacks**, dodges 0/2.  The next match played (172/90) and ended in a
disconnect; the farm restarted the app and the old 30 s guard stopped it.
That stop happened before this fix, so the 90 s wait has no live proof yet.
A later run at 10:03 failed for a different reason: the prewarm gate found no
five-frame streak (3.9 fps) and the live halted.  The prewarm now retries
once before it halts, so a slow frame source after a restart does not end the
session by itself.

The ledger has 24 panel rows and **8/34 = 0.235** dodge against the harness's
0.917.  The 09:50 victory row carries 15668, the same as before the match:
that is the old value, not a real read.  Kills and avoidable deaths are null
on these rows.  The panel-less exits and the ten-match session are open.

Suite: 1695 tests, 4 skipped, OK.

## Decimosexta tanda, 09:00-09:20

The result panel no longer presses the rematch button by default.  `_step_result`
leaves through the lobby (`continue_result`) unless the saved flow is the
explicit `rematch` mode (round 63, off by default), and the next match starts
from the farm's own lobby PLAY.  The two idle kicks after the 08:39:46 panel row
(08:41:40 and 08:44:25) match the rematch signature: a battle started outside
the live prewarm, only the anti-idle ran (0 playstyle moves) and the game
kicked the idle player.  The log at the time showed the lobby PLAY, `state
in_match` and `idle_touch`/`idle_attack`; the retained auto log now starts
after those rows, so the cause is inferred, not replayed.

There are no state captures for 08:41 or 08:44 (the farm did not save one at
those times); the auto log shows the lobby PLAY, `state in_match`, then only
`idle_touch` and `idle_attack` with 0 playstyle moves, and that is the
rematch signature.

Seen live at 09:14-09:30.  The result panel at 09:16:56 led to the next
match without a disconnect: the run chained four panel rows in a row
(09:14, 09:16, 09:25, 09:26).  The log shows `continue_result` at the panel,
then `result_exit` and the next `in_match`; a separate lobby `play` event
appears at 09:13:47, before that first match.

| Started | Result | Panel | Moves / attacks | Dodge |
|---|---|---|---|---|
| 09:14:05 | defeat | yes | 372 / 190 | 0/1 |
| 09:16:56 | defeat | yes | 877 / 475 | 2/8 |
| 09:25:18 | victory | yes | 166 / 81 | 0/0 |
| 09:26:41 | defeat | yes | 312 / 185 | 1/7 |

The run closed 4 of 10 panels, then a disconnect ended it at 09:29:29.  The
dodge is 3/16 in this run (0.188); the ledger had 23 panel rows and
**8/32 = 0.250** at that point against the harness's 0.917.  Kills, deaths,
trophies after and avoidable deaths stayed null on these rows.  The panel-less exits, the trophy delta, the bench and
the full ten matches are still open.

## Decimoquinta tanda, 08:30-08:45

The match state now answers to the HUD evidence and nothing else.
`match_signals` keeps `match: clock`, and the 08:20 lobby that armed the
prewarm fails it because the lobby has no clock pill.  The quick path in
`ScreenVision._match_hud` asks `match_signals` first, so the prewarm can no
longer arm on a menu.  The eleven real match frames pass, including the four
death screens: a dead player shows no bar, no ammo and no joystick, so a
control requirement would drop real matches; the clock is the only common
signal.  `tests/test_match11_frames.py` now runs the real 08:20 lobby capture
(`captures/match11/menus/lobby-0820.png`) with the eleven frames and the two
menu captures: 14 frames, all classified right.  The two saved "Defeated"
frames (`logs/act-a.png`, `logs/act-b.png`) have no clock either; the old
quick path called them MATCH and armed the prewarm on an end screen.  They
are no longer read as a live match or as a menu.

The first run under the fix produced a real panel row at **08:39:46**:
defeat, **175 moves and 63 attacks**, kills 2, deaths 6, dodges 0/4,
trophies after unread.  The kill and death columns came from the panel OCR at
1280; trophies after and avoidable deaths stayed null.  Two disconnects
followed (08:41:40 and 08:44:25) and the daemon exited after them.

The dodge count is now 1/9 on the day's valid rows (0.111) against the
harness's 0.917: the new match added 0/4.  The ten-match session was not
reached: three rows this run, one with a panel.

## Decimocuarta tanda, 08:05-08:20

Two changes landed on the live route.

**Warmup keepalive.**  The prewarm sampled frames for twenty seconds with no
touch, and the game kicked an idle player in that window.  `InputPolicy`
now has `keepalive_move`: a small joystick push through the same device,
counted in `keepalives` and never in `moves` or `kinds`.  The warmup calls it
every three seconds, and only on a frame where `match_signals` reports
`proven`: the first build fired on a lobby the gate misread as a match.  Both prewarms of this run passed at 6.1 fps and no row
during a warmup closed as a disconnect; the test
`test_a_warmup_keepalive_pushes_but_is_not_a_playstyle_move` pins the
separation.

**Reward rows stay open.**  A row was written the moment a reward overlay
appeared, and the real result panel often came two minutes later, so the
panel was lost.  `_enter_reward` no longer finishes the row; it closes as
`reward_no_panel` only when the overlay leads to the lobby, starts a new
match, or gets stuck, and a real panel now takes the row with `panel: true`.
The last old-close row is `08:08:58` (33 moves, 21 attacks, reward).

The run after the change was not a match: the state machine read the brawler
lobby as a live match (the capture at 08:20 shows the lobby with PLAY), so
the warmup armed on the menu and the row never opened.  The keepalive and
the reward rule are unit-tested but were not exercised in a real match.

Panel statistics stayed null, the dodge comparison stays at 1/5 = 0.200 on
the day's two valid rows, and the ten-match session was not reached.

Suite: 1694 tests, 4 skipped, OK.

## Decimotercera tanda, 07:45-08:05

The playstyle numbers held: the valid row `07:51:00` (defeat, real panel)
carries **85 moves and 47 attacks**, next to `571/202` and `47/25` from the
previous runs.  The anti-idle stays out of those counts.

The ten-match session did not hold.  Six rows were written and only one
reached the panel.  Three rows closed as a **disconnect** between 3 and 48 s
after PLAY, and the captured dialog names it: **Idle Disconnect** (idling or
bad network).  The exact idle window is not pinned by the logs: two of those
rows had no prewarm at all, and one dialog came before the prewarm started.
The remaining rows closed as `reward_no_panel` or `lobby_without_panel`
before the result panel was read, so the new reward guard was not exercised
live.

Trophies after, kills, deaths and avoidable deaths stayed null: the result
phase was skipped on the rows without a panel, and the panel OCR never ran.
The dodge comparison stays at 1/5 = 0.200 on the two valid rows with dodge
data (0/2 and 1/3) against the harness's 0.917.  The playstyle benchmark was
not touched this turn.

Suite: 1693 tests, 4 skipped, OK.

## Duodécima tanda, 07:10-07:40

The playstyle now plays in the live match and the counters see it.  Row
`07:23:05` (draw, real panel) carries **571 moves and 202 attacks** from the
playstyle, and row `07:16:56` (defeat, real panel) carries 47 and 25.  The
anti-idle touches are a different path and never enter `moves_sent`.

The disconnect has a name: the game shows **Idle Disconnect — you were
disconnected from the battle because of idling or bad network** with a
RELOAD button.  It is the game kicking an inactive player, not the network.
With the playstyle moving and shooting, a match lasted four minutes and
reached its panel (the draw).

One bug closed rows early: the reward-banner share alone fired on a live
frame at 07:28:06 and closed the row while the match clock still read 1:37.
A reward overlay now needs the banner **and no match clock**; a test paints a
white kill effect on a saved match frame and the cycle still says "not a
reward".

Six rows were recorded in the session: two reached the result panel with
numbers, one is a disconnect, three closed as `reward_no_panel` (two of them
with the guard not yet in place).  The dodge comparison is 1/5 = 0.200 on
the two valid rows (0/2 and 1/3) against the harness's 0.917.

## Undécima tanda, 06:30-07:10

The match state now comes from the HUD, not the label.  `match_signals`
returns `match` when the match clock pill is on screen; the eleven saved
match frames in `captures/match11/` all read as a match, and the screen
reader named nine of them `unknown` or `brawler_select` before.  A dead
player has no bar and no ammo for the respawn seconds, but the clock pill
stays: that is the anchor.  `tests/test_match11_frames.py` pins the eleven.

The input gate had a second label rule: `see()` set `combat_enabled` from the
node and `fresh()` demanded `node == "match"` again, so the proof that opened
the gate was overwritten on the same frame.  The route now passes the proof
(`see(..., live=...)`) and `fresh()` checks only the gate and the frame age.
A test sends a tap on a `brawler_select` frame with the proof and the tap
counts; without the proof it stays a menu.

The ledger dropped `moves_sent` and `attacks_sent` in `_fill_counters`, so
every live row wrote null even with a device.  The provider now copies both.
The `0`/`0` row was not a measurement: the cycle read the menu device, and
the playstyle writes through the input policy, whose `move()` never counted
its kind.  The adapter now carries the combat device and `move()` adds
`kinds["move"]`; a test pins the preference and the kind.  No live row has
used that path yet.

Stability: after a disconnect the farm dismisses once and restarts the app
once; a dialog after that restart stops the run with
`disconnect came back after one restart` instead of chaining dismissals on a
frozen match.  The default dismissal limit is three.

The live attempt started from a clean app launch: lobby, PLAY, match, and a
prewarm that passed (125 frames, 20 s, 6.21 fps).  Two matches ended with a
real result panel, both defeats: `06:55:02` and `06:58:28`.  The second row
carries `moves_sent: 0` and `attacks_sent: 0` — numbers now, not nulls — so
the playstyle sent nothing that the counters saw even with the gate open.
Other attempts fell into a disconnect about two minutes in and wrote
`panel:false` rows.  The device summary of one run shows 123 moves and 2
actions, but they came from the anti-idle joystick while no prewarm owned the
match; they are not playstyle numbers.  The ledger is at 92 rows; three rows
of today carry a real panel (`06:03:26`, `06:55:02`, `06:58:28`).

Suite: 1690 tests, 4 skipped, OK.

## Décima tanda, 05:55-06:15

The smoke passed.  The game resumed into a disconnect dialog over a live
match; the farm dismissed the dialog, reached the lobby, and pressed PLAY at
06:01:03, so `_play_owned` was true.  The prewarm passed (125 frames, 20 s,
6.25 fps, 0 bad), the combat gate opened, and the anti-idle touched the
joystick.  The playstyle itself sent **0 device moves and 0 attacks** and the
match ended in a defeat.

The result panel was read: row `06:03:26`, `panel:true`, result defeat,
trophies before 15668 (after unread), dodges 2/4, actions 0, moves/attacks
null.  The farm pressed PLAY AGAIN and the requeued match started, which proves
`_play_owned` survives the requeue.  Two more rows are `panel:false`
(`06:01:22` and `06:07:26`, the MuMu shutdown) and do not count.  The ledger is
at 82 rows; only the one above has a real panel.

The state now follows the live proof, not the flickering label: after the
farm's own PLAY, a held proof enters the match phase even when the reader calls
the frame `brawler_select` (7 of the 11 real match frames did).  The prewarm no
longer demands `last_screen == MATCH`; it needs the 3 s stage MATCH, the live
proof and `_play_owned`.  The dodge rate is 2/4 = 0.500 on one row against the
harness's 0.917; one match is not a comparison.

The gate still treated `brawler_select` as a menu and closed on exactly those
frames, so the playstyle stayed mute with 0 device actions even after the
prewarm passed.  The gate now calls a `brawler_select` frame a menu only when it
lacks the player bar, the lit attack ring and the enemy bar; with all three the
proof wins.  In a second attempt (06:20) the PLAY and the prewarm passed again
(124 frames, 20 s, 6.15 fps), but the game entered a disconnect loop: the farm
dismissed the dialog twice, the match behind it was frozen at 100% health, and
the row `06:21:00` closed `panel:false`.  The gate fix has no live evidence yet;
the game session itself broke after repeated shutdowns.

The old `logs/session-report.csv` had an 18-column header from an earlier
session against 27-column rows and was retired; the code header and the row
both carry 27 columns, and the JSONL is the source.  Suite: 1685 tests, 4
skipped, OK.

## Novena tanda, 05:25-05:45

The daily-wins cards are now named by their top-left ribbon: a white DAILY
WINS band on black, measured at 0.33 black / 0.25 white on the card against
0.10 / 0.10 on a real match and 0.11 / 0.00 on a result panel.  The green RARE
card that used to pass the fine player bar as a false MATCH now reads OFFER
with a `daily_wins` signal, and a real match frame still reads MATCH.  The
farm collects the card with one centre tap instead of bouncing BACK off it.

The combat gate no longer closes on one missing player bar: a proven frame
sets a five-frame hold, only a named menu cancels it, and the gate reads the
live proof instead of the flickering menu label.  The result phase now leaves
a MATCHMAKING/LOADING/COUNTDOWN screen for the lobby, and a PLAY AGAIN marks
the requeued match as the farm's own (`_play_owned`).  The ledger row carries
`moves_sent` and `attacks_sent` next to `actions_sent`, diffed from the device
kinds.

The live attempt still produced **0 playstyle actions and 0 valid match rows**:
the game cold-started into the daily-wins card, and the first tap path named
`Screen.REWARD`, an enum member that does not exist, so the loop died with
`AttributeError` in under a second.  The fix (one `_collect_daily_wins` helper
with the real expected screens) and its unit test landed after the session; the
card tap is exercised by that test, not live.  The gate hold, the result exit
and the separate counters are unit-tested too, not exercised in a real match.
The ledger stays at 79 rows; none of its rows has result, trophies and
playstyle actions together.

## Tanda del 2026-12-10, 14:44-15:00

Tres filas nuevas en `logs/farm-matches.jsonl` (129-131), y ninguna con panel.
El detalle completo está en el JSONL; aquí va lo que cambió el resultado:

| inicio | brawler | resultado | panel | paso de cierre | s | playstyle | anti-idle |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 14:44:50 | bull | desconocido | no | `reward_no_panel` | 73.8 | 0 | 10 |
| 14:46:38 | bull | desconocido | no | `reward_no_panel` | 105.9 | 105 | 31 |
| 14:58:57 | bull | desconocido | no | `disconnect` | 38.2 | 2 | 4 |

La fila de 14:46:38 es una partida real jugada: 181 movimientos, 105 ataques
del playstyle y 31 del anti-idle. El cerebro se armó y jugó; el panel no se
detectó.

La fila de 14:58:57 cortó a los 38 s por el aviso de desconexión. El ciclo
entró en `recover`, hizo `dismiss_dialog` y `disconnect_reload`, y volvió a
`match`; el aviso se cerró, pero la fila ya estaba cerrada como fallo.

### Lo que se corrigió en esta tanda

- `scripts/farm_daemon.py` tocaba `(634, 626)` fijo para cerrar el aviso. En
  1280x720 el texto RELOAD está en `(0.301, 0.606)`: 250 px a la derecha y
  190 px abajo. Ahora usa `observation.action` medido del frame, dos toques y
  reinicio limpio si no cierra.
- El primer frame vivo del lobby se leyó como MATCH (barra del retrato y chip
  "Player", reloj ausente) y el anti-idle tocó el punto de ataque, que es
  PLAY, cada 3 s. Un PLAY amarillo fuerte sin reloj gana sobre ese MATCH antes
  del PLAY propio (`farm.py`). El frame real queda en
  `assets/ui/screen_lobby_720.png` y lo cubre `test_farm_cycle`.
- El emulador tenía `pointer_location=1`: la barra blanca de punteros tapaba
  el reloj y viajaba en cada captura. Se apagó (`settings put system
  pointer_location 0`); el HUD pasó a leer HP 59-100 % y la etapa del match.
- `FrameGuard(repeats=40)` recargaba la app mientras cargaba al 93 % (dos
  veces). El origen adb entrega un frame nuevo en cada captura; 300 repeticiones
  dejan cargar y siguen cazando un frame negro.

### Lo que sigue abierto

- El panel de resultado se lee como OFFER/reward, así que `exit_action`,
  `exit_seconds` y `trophies_after` siguen nulos y la fila se cierra como
  `reward_no_panel`.
- La sesión encadenada de 10 partidas no se completó. La última partida viva
  seguía jugando cuando se detuvo el daemon.

## Tanda del panel, 2026-12-10 16:16-16:35

La partida de 16:23:11 terminó con **victoria**, el panel se detectó como RESULT
y se cerró:

| inicio | resultado | panel | paso de cierre | s de cierre | s de partida | ataques playstyle/anti-idle | movs | esquivas | trofeos |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 16:23:11 | victoria | sí | `continue_result_2s` | 11.27 | 315.4 | — | — | — | 15668 → — |
| 16:28:27 | derrota | sí | `continue_result_2s` | 7.8 | 300.8 | 320/85 | 603 | 1/1 | 15668 → — |
| 16:45:29 | derrota | sí | `continue_result_2s` | 8.86 | 115.8 | 12/25 | 18 | 0/0 | — → — |

Los dos primeros toques del panel (0 s y 1 s) caen en la entrada animada y no
cuentan; el de 2 s sí. El panel real de esta sesión quedó en
`assets/ui/panel_720.png` y el lector lo nombra RESULT con título 0.906 y los
dos botones.

El cierre anterior fallaba por dos motivos medidos con capturas reales:

- El panel de resultado también tiene banda blanca (0.037) y no tiene reloj,
así que `_reward_overlay_proven` lo tomaba por recompensa. Ahora la prueba
de recompensa devuelve falso si el frame es RESULT; el panel nunca entra en la
escalera de recompensas.
- Una tarjeta de recompensa real (`COINS x200`) se leía MATCHMAKING por su
banda superior; la escalera de recompensas ya acepta las dos etiquetas, y el
test de capturas fija que no sea RESULT.

También se cerró una fuga de procesos: al parar el daemon podía sobrevivir su
`vanta.live`; a las 16:27 dos loops tocaban el mismo panel. El daemon ahora
mata cualquier loop vivo al arrancar (`stop_stale_live`).

Los contadores de la fila de 16:23 quedaron nulos: la escribió el loop viejo,
que ya no tenía el snapshot del cerebro. La de 16:28 es la primera fila
completa: 320 ataques del playstyle, 85 del anti-idle, 603 movimientos y la
esquiva medida (1/1), con el panel cerrado en 7,8 s por el toque de 2 s.

La fila de 16:39 volvió a cerrarse como `reward_no_panel`, 25 s antes del
panel real: un frame de arena con un efecto blanco de muerte se leyó UNKNOWN,
no tenía reloj y su banda blanca (0,01 en el PNG guardado, 0,04 en el frame
exacto) pasó la prueba de recompensa. La prueba ahora rechaza también el
frame de arena: piso coloreado (`bottom_colour` ≥ 0,90) y textura de rejilla
(`grid_texture` ≥ 0,80) no son una tarjeta. El frame real quedó en
`assets/ui/live_bright_720.png` y un test lo fija.

El 16:47 se repitió con otro frame de arena que el lector dio UNKNOWN: el
guard por color no lo cubrió. La puerta de recompensa ya no se abre desde
UNKNOWN antes del resultado: solo desde una tarjeta nombrada (OFFER o
MATCHMAKING) o después de RESULT. Un UNKNOWN con efecto brillante es un
frame vivo y la fila espera al panel.

La espectación no tiene captura real guardada, así que el lector no la nombra:
separar resultado, oferta y espectación queda en dos de tres hasta que exista
un frame real de espectación.

## What this pass is fixing

Three code paths, none of them proven by a new session yet:

1. the scene classifier (`ScreenVision`): lobby, `brawler_select`, match and
   result must be told apart by more than one template;
2. the player bar: a visible bar must give real HP, and "not visible" must be
   unknown with a retry, never lobby;
3. mode and picker: choose a mode the account can play (not Ranked with
   level-11 brawlers), and leave the collection instead of retrying a SELECT
   button that is not there.

A probe of the labeled captures before the fix: every lobby, match, loading,
`disconnect` and `offer` frame was read correctly; 2 of 3 result frames were
read as `MATCH` and 1 as `UNKNOWN`, and 4 of 9 `brawler_select` frames as
`UNKNOWN`. That is the gap the next run has to close.

## What the next session must prove

- 10 or more completed matches, each with a real result panel row in
  `logs/farm-matches.jsonl`.
- The player bar gives real HP in every match frame where it is visible. A
  frame without a visible bar is `unknown`, not lobby and not a match.
- The classifier is correct on every labeled frame in `captures/states/`
  (lobby, `brawler_select`, match, result) and on the live samples in
  `logs/live-ocr/`.
- No visible window at any sample: MuMu stays at `-30000,-30000`, no overlay,
  no VANTA UI, no console.
- No idle disconnect. One is a failure, not a match row.
- The per-match report comes from `scripts/live_match_report.py`, with brawler,
  mode, result, trophies, deaths, dodges and supers.

## What this page cannot claim

- No match count, trophy delta, dodge rate or super count. Those come from the
  logs above and are measured after the session.
- The 1280 capture is a flag and a guard result, not a promise of a frame
  rate. The live log prints the measured rate for the run.
- The 22:05-22:35 session produced no match. Nothing in this page turns that
  into a success.

Test totals live in `docs/QUALITY.md`, `docs/FEATURES.md` and
`docs/ARCHITECTURE.md`; refresh them from the final suite before shipping this
page.
