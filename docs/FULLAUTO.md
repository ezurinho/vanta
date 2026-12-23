# Full auto

Full auto is the cycle around the match brain:

```
lobby -> brawler select -> match -> result -> lobby -> requeue
```

It never starts on its own. An armed `--live` run enables it; `--full-auto` is
the explicit switch for a shadow rehearsal and does not change the old
one-match `--shadow` behaviour. The first armed run is still a `--shadow` run.

```
python -m vanta.live --live 1800 --arm
python -m vanta.live --shadow 20 --full-auto          # records taps, sends nothing
```

`--live` without `--arm` still exits `6`. A bare `--shadow` still plays one
match and sends nothing; it does not tap a menu. `--step --arm` runs the same
cycle for exactly one menu step: it captures one frame, decides, sends at most
one tap, and reads new frames until the action is confirmed or its timeout
expires. It writes one timestamped `step` line and one `step_result` line, then
exits; it never runs a match loop. Use `--source adb` for this one-shot mode:
one fresh screencap is worth more than a stale scrcpy frame, and the 5 fps
preflight floor does not apply to a single step.

Full auto uses the existing
`session.lock`, the `%TEMP%\vanta.stop` file, Ctrl+C and the `--live` time
limit. A full-auto run can start in the lobby, so the arming check skips the
HUD verdict that only exists during a match; device, game and capture checks
still have to pass.

## The state machine

`vanta/core/fullauto.py` has `CycleState`. The cycle starts in `idle`; the
first lobby, select or match screen moves it to that state. A result before a
match is not trusted as a shortcut, and a disconnect always goes through
`stuck`.

| State | Enters when | Normal exit | Deadline | If it does not advance |
|---|---|---|---|---|
| `idle` | process start | a known screen | 20 s | recover, then `stuck` |
| `lobby` | lobby screen | select or match | 15 s | retry Play twice, then recover |
| `brawler_select` | portrait grid | match | 12 s | retry choose/confirm twice, next candidate, then recover |
| `in_match` | player bar at the camera anchor | result | 900 s | leave the match, return to the lobby, then requeue |
| `result` | centre panel after a match | lobby | 12 s | retry Continue twice, then recover |
| `requeue` | result returned to the lobby | select or match | 15 s | retry Requeue twice, then recover |
| `stuck` | a deadline, disconnect or failed action | lobby/select/match | 8 s | close the dialog, press Back with bounded retries, then `error` |
| `error` | recovery budget spent | terminal | none | clean stop with the reason |

Three recoveries are allowed per session. The fourth failure writes
`full auto: ...; recovery limit reached (3)` and stops. The counter is in the
session summary and in the log.

## Screen detection

`ScreenVision` reads a frame and the bars the existing `BarDetector` already
produced. It does not use one pixel and it does not use a timer to decide a
screen.

- `match`: `pick_player()` found the measured green bar at the camera anchor.
- `brawler_select`: a large yellow/green SELECT control at the bottom left,
  measured by its colour and shape in the 85-100% height band, or at least 6
  bright, saturated cells and at least 2 separate portrait blocks in the
  central grid. One connected block is a card, not a grid: the real MuMu
  launcher's store panel reads 10 cells as one block and used to be called a
  select screen. The measured card centre was `(0.135, 0.911)` on 1920x1080;
  the coordinate is saved as `pick_button` in the device profile. The button
  is tapped at its centre; if no new screen follows, the cycle retries 6%
  above and 6% below before one Back. The point is saved in the profile only
  after MATCH confirms, never after a LOADING or LOBBY frame. A pixel-static
  menu is not a frozen frame for 20 repeats (10 s at 2 fps), and a black match
  load gets a 5 s grace before the three-reload budget starts.
- `result`: a large bright centre panel (textured, not a flat fill) plus one
  wide bottom action button, with no portrait grid.
- `lobby`: one wide bottom action button without the centre panel or grid.
- `disconnect`: dark border strips, a centre panel and a red/orange warning
  area. It outranks a player bar because the bar can remain visible behind the
  overlay. The signal `dialog_kind` names the panel: `idle` for the Idle
  Disconnect card with its white RELOAD label, `connection` for the connection
  lost, login failed or session conflict dialog (a dark panel with a wide
  bright Try again / Reload button at the bottom centre; the reader returns
  that button's measured centre), and `other` for any other dialog. A thin
  progress bar is not a button, and a blank dark menu keeps its own screen.
- `connecting`: a dark screen with a thin bright progress bar near the bottom
  reads as `loading` with `connecting: 1` and no action. The bar is at least
  18% of the band wide and at most 35% of its rows are lit, so a tall button
  or a dock never passes; the centre is dark and the border is dark. The farm
  waits 90 seconds on it and starts that clock when the bar appears.
- `result` with gray buttons: a Showdown 4th-place panel paints PLAY AGAIN
  gray, so the yellow-button test alone named the panel `matchmaking`. A gray
  row with a bright PROCEED side, a bright coloured rank corner and the defeat
  title strip is a result too (`gray_buttons: 1`); a live arena has no title
  strip and never matches.
- `result` with no title: a Showdown rank panel prints a trophy change under
  the rank. `_result_trophy_sign` reads the white plus or minus glyph in the
  `RESULT_DELTA` band and the digit beside it with no OCR: a plus sets
  `outcome: victory`, a minus sets `outcome: defeat`, with
  `outcome_reason: trophy_sign` and `trophy_sign: 1` or `-1`. A title or a
  rank delta read first keeps its own verdict, and an unclear glyph leaves the
  outcome unknown. The ledger reads `signals["outcome"]`, so History and the
  Dashboard get a real result on those panels.
- `unknown`: none of the above. It comes with a `reason`: `below_threshold`
  when there was menu-shaped evidence (a tile block or a lit bottom band)
  that missed a gate, `no_evidence` when there was none. It is not treated as
  a menu, so the cycle sends no tap.

The same gate covers the optional model and the HSV fallback: with no player
bar the rule route stops, and `CompositeDetector`/`VisionPipeline` drop what
the model saw too, so a launcher cannot come back with a wall, a ball or a
body through another detector.

The bottom button is one wide control, not a row of icons: the widest lit run
in the bottom band must reach 12% of the band's own width (the band is 0.44 of
the frame, so about 5% of the frame). On the real launcher the dock measured
0.0% (no column stays lit for most of the band's height), against 45% for the
drawn lobby/result button and 4-20% on the real match frames, where the player
bar has already named the screen. The `result` centre panel also needs local
texture (laplacian mean / luminance std 0.16 or more), which rejects a flat
fill; the launcher's card measures 0.25.

The bounds live in `ScreenThresholds`: brightness 145, colour spread 55,
centre panel 0.28, bottom button 0.12, dialog border dark 0.50, dialog warning
share 0.020 to 0.30, 6 tile cells and 2 tile blocks. The regions themselves are fractions in
`ScreenVision` (`CENTRE`, `BOTTOM`, `GRID`, `BORDER`). These are structural
rules, not a calibration.

Only the match rule has real captures behind it (`docs/calibration/`). The
lobby, selection, result and disconnect frames in the tests are drawn, not
captured. A real viewport can put its panels somewhere else, so check one
screen per state with `--shot frame.png` before arming; it prints a `screen`
line from the same reader.

## Actions

`MenuActions` sends normalized taps. For a live run it uses the raw device,
not `InputPolicy`, because the combat allow-list is not a menu allow-list. It
counts what it sent and records a failed write. `FullAuto` treats a tap as
accepted only when that call succeeds; the next screen is the real effect
check. A brawler tap also gets a frame-change check: if the portrait grid is
identical after the delay, the tap is retried; after the limited retries,
Confirm is the stronger check and its failure skips the candidate. That is a
visual change check, not brawler OCR.

- play: lobby Play/queue button.
- choose brawler: the configured candidate, in order. A successful choice
  updates the playstyle's brawler kit and range for that match.
- confirm: the selection screen's confirm button.
- continue: the result screen's continue/claim button.
- requeue: the button that starts the next queue.
- dismiss/back: the disconnect dialog's close button, then back.

`--brawlers bull,shelly` sets the order; the first is preferred. There is no
brawler-name OCR: a tile that produces no portrait-grid change is retried,
then Confirm decides; a tile that cannot be selected is inferred when the
match does not start after the confirm retries. The next candidate is tried.
`--menu-layout` moves the points without code changes:

```json
{
  "play": [0.50, 0.84],
  "confirm": [0.82, 0.88],
  "result_continue": [0.50, 0.84],
  "requeue": [0.50, 0.84],
  "dialog_ok": [0.50, 0.64],
  "back": [0.50, 0.78],
  "brawler_tiles": [[0.30, 0.40], [0.47, 0.40], [0.64, 0.40]]
}
```

The defaults are not measured on a real Brawl Stars lobby. They are starting
points for the calibration file.

## Recovery and logs

A disconnect dialog or any state deadline goes through `stuck`: close the
dialog, press Back, return to the known lobby, then requeue. A connection
dialog (`dialog_kind: connection`) has its own retry path: it taps the
measured Try again / Reload button, waits 2, 4, 8, 12 and then 15 seconds
between taps, and after 8 taps restarts the app once; three restarts are
allowed before the run stops with `connection dialog did not clear`. A
connection dialog that comes back after a restart is answered again instead
of waiting out the relaunch timeout. A connecting screen is not a dialog:
it waits up to 90 seconds and then restarts the app with the reason
`connecting screen stuck for Ns`. An unknown screen
is given 12 seconds in a state, which is longer than a Brawl Ball respawn; a
frozen feed is recovered after that. While a match is active, a frame that
looks like a portrait grid but has no player bar is treated as a lost match
screen, not as brawler select; it never sends menu taps. After 12 seconds it
leaves through the match recovery path.

`--auto-log` defaults to `logs/fullauto.jsonl`. It is local JSONL with a 1 MB
cap and three backups. It carries state changes, screen evidence, every action
and its accepted/refused result, recoveries and the final stop reason. Nothing
is sent anywhere.

## What it does not do

- No armed run has been made. The menu detector and the menu taps are tested
  with drawn frames and fake actions only.
- No OCR: it cannot tell which brawler tile is which, read a popup's text or
  inspect an account's ownership.
- It does not choose a game mode, buy anything, open a box, accept a friend
  request or navigate a shop.
- It does not repair a broken adb channel; the existing live device code does
  that and the session stops if it stays broken.
- It does not pretend a real lobby capture exists. The first real run should
  be `--shadow`, with `--shot` on each screen.

## If it stays stuck

1. Stop it with Ctrl+C or `echo stop > %TEMP%\vanta.stop`.
2. Read `logs/fullauto.jsonl`: the last `screen` event says what the detector
   saw, and the last `action` says whether the tap was accepted.
3. Capture the stuck screen with `python -m vanta.live --shot frame.png` and
   check the points for that state. If the screen is not one of the five, do
   not widen the detector blindly; add a capture and a test first.
4. Run `--shadow --full-auto` on the changed viewport before trying `--live`
   again.

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.
