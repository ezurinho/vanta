# Session capture and replay

A live pass is the only place the real lobby, select screen, result panel,
super ring, clock and bottom controls exist. By the time there is time to look
at them, the frame is gone. `vanta capture` keeps those frames once and replays
them through the same engine for ever, with a shadow device: it prints what the
run would have read and which command it would have sent, and sends nothing.

```
vanta capture --record --out sesion/
vanta capture --replay sesion/
```

Neither command opens Brawl Stars, logs in or touches the game. Replay uses
`ShadowDevice`; record only reads a window or an ADB screencap.

## Record

```
vanta capture --record --out sesion/ --seconds 15 --fps 4 --source window
```

| Flag | Default | Meaning |
|---|---|---|
| `--out` | required | session folder; frames plus `session.json` |
| `--source` | `auto` | `auto`, `window`, `adb`, `adb-parallel` or `scrcpy` |
| `--window` | `VANTA_WINDOW` | emulator window title for `window` |
| `--seconds` | `10` | recording length; `0` means until `--max-frames` |
| `--fps` | `3` | frames per second to request, not a promise |
| `--max-frames` | `120` | hard stop so a stuck source cannot fill the disk |

The manifest is rewritten after every frame, so a recording interrupted by
Ctrl+C or by a grab that starts failing is still replayable while at least
one frame was written; grab, decode and write failures, and Ctrl+C, go to
`errors` (fallback reasons stay in `notes`). A take that fails before its
first frame keeps `session.json` for the reason but has nothing to replay.
Each entry has the
PNG file, `t` in seconds from the start of the recording, and the frame's
`width`/`height`. Timestamps are measured when the frame was grabbed, so a
slow source writes fewer frames instead of pretending it kept the pace.

A session folder is ordinary files:

```
sesion/
  session.json
  frame-00000.png
  frame-00001.png
  ...
```

## Replay

```
vanta capture --replay sesion/
vanta capture --replay sesion/ --playstyle defensive --brawler shelly --mode gems
```

The replay builds the real `SceneDetector`, `StageManager`, `HudReader` and
`Bot`, and feeds the recorded frames in order. It uses the same shadow wiring
as a live shadow run (humanization with a fixed seed and a `ShadowDevice`),
so `cmd` is the command after that humanization, not the raw pre-humanization
vector; `InputPolicy` is not duplicated because no device is attached.
`--model` opts into the ONNX detector; the default is the rule detector so a
replay is deterministic and does not need the live extras. `--layout` takes
the same JSON as a live run. Frames are decoded on demand, so a long session
is not loaded whole.

One line per frame:

```
#001 t= 1.000  geometry ok 1280x720  stage match  screen match  hp 77%  ammo 2/3  super 42%  clock 2:14  walls 73  cmd swipe 250,600 -> 300,600
```

Every field is always present. A field that was not read says why:
`hp n/a (no_match)`, `clock n/a (unreadable)`, `super n/a (no_ring)`. The
`cmd` is the command this frame would have sent, or `none`.

The summary counts frames, stage changes, geometry changes and commands, then
lists each transition and each `geometry_mismatch` with its detail. `shadow
(no input)` is part of the line because it is the contract, not a decoration.

Exit codes: `0` replay completed, `4` the folder, manifest or a frame could not
be read, `6` a playstyle or frame value is invalid. `--record` returns `5` when
the source failed mid-session: the frames already written are kept and
replayable, but a script can tell the session is partial. Named menu screens
print their own name (`lobby 23%`, `result 61%`, `brawler_select 71%`), not a
match-relative label.

## Geometry changes

`GeometryGate` owns the viewport the run resolved. The first frame sets it.
Every later frame is checked *before* the detector runs:

- the same size is `ok`;
- a different width, height or rotation is `geometry_mismatch` for that frame.
  The detector, HUD and playstyle do not see the frame, no command is built,
  and the line prints the old and new sizes;
- if the new size is a plausible game viewport (a known measured frame or at
  least 640x360 with an aspect between 1.5 and 2.4), the layout (joystick,
  buttons) is rescaled, the detector's viewport is rescaled, and the size is
  adopted for the next frame. If it is not, the gate never adopts it and
  every such frame stays `geometry_mismatch`. A live run
  (`enforce_viewport=True`) stops with the reason instead of tapping at a
  viewport it cannot place.

`GEOMETRY_MISMATCH` lives in `vanta/core/gate.py` with the stage-gate
vocabulary; `vanta/core/geometry_gate.py` is the gate itself. The first frame
of a live run is checked against `profiles.resolution_problem` too when a
layout is present, so a run cannot start on a viewport the layout does not
support. A scaled capture (a scrcpy `--max-size` stream or a resized window)
is accepted; `AdbDevice` scales adb taps from frame pixels to the live device
size, and the scrcpy control server maps frame coordinates itself.

## Window capture

`WindowSource` grabs the emulator's client area with `mss` (DPI-aware, title
bar excluded) and returns a BGR array, the same contract as `AdbSource` and
`ScrcpySource`. `open_capture` tries the paths in order `scrcpy -> window ->
adb`, and returns every rejected path's reason instead of a bare "no
source":

```
capture: window -> C:\...\sesion
  fallback: scrcpy: scrcpy not found: set VANTA_SCRCPY or put it on PATH
```

A window failure says which kind: `mss` not installed, no window found, the
window covered or not in front, or the grab itself failing. The client rect
is re-read on every grab, so a window that is moved or resized is followed
(the new size then reaches the geometry gate). The choice of source is made
when it opens: a window that dies mid-take ends the recording with exit `5`
and the frames up to the failure, rather than silently switching to ADB in
the middle of a session. The real window path cannot be
exercised on a machine with no visible emulator window; the tests use an
injected mss grab for the frame contract and mark the real grab as an
explicit skip. They do not report a green window run.

## The cycle on recorded frames

`FullAuto.observe(frame)` runs `ScreenVision` on real pixels and then the same
state machine as live. The synthetic-frame tests walk match -> result ->
lobby -> requeue, assert the reason on each transition, keep the result state
until its timeout and then stop with `stuck`, and prove that an unexpected
lobby or select frame inside a match sends no menu input during the grace
window. No frame source is needed for those tests.

## What still needs real frames

The harness is ready; the calibration is not. These still need a real session
recorded on the device:

- the lobby, brawler select, result and disconnect screens at the real
  viewport, to confirm the `ScreenVision` thresholds;
- the super ring's real position and colour for `super_charge`;
- the match clock's zone and font for `time_left`;
- the bottom control strip for the match/menu distinction;
- a mid-session rotation, to confirm `geometry_mismatch` and the layout rescale
  on the real window.

Once a session exists, the next pass is: `vanta capture --replay sesion/`,
compare the printed stage/screen/HUD/walls with what was on screen, and change
only the calibration constants that disagree. No new harness is needed.
