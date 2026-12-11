# The live route

The sandbox plays a synthetic match. The live route plays the real one: a
frame from the emulator or the device, detections from that frame, the same
`.pyla` brain, and touches sent back through ADB. It reads the screen and
touches the screen. It does not read the game's memory, patch the client or
open the game's files.

```
capture -> BarDetector + SceneReader -> build_world -> HudReader -> Bot/playstyle -> ADB
```

| Stage | Module | What it does |
|---|---|---|
| Capture | `vanta/core/live.py` `ScrcpySource` | headless `scrcpy --no-window --no-playback --record`, decoded by OpenCV; no window |
| Capture | `vanta/core/live.py` `WindowSource` | `mss` grab of the emulator window's client area, DPI-aware, no title bar |
| Capture | `vanta/core/live.py` `AdbSource` | raw `adb exec-out screencap` decoded to BGR; last resort, measured |
| Capture | `vanta/core/capture.py` `record_session` | frames plus `session.json` with timestamps, sizes and the source; a manifest is rewritten after every frame |
| Replay | `vanta/core/capture.py` `replay_session` | a recorded session through the real detector, HUD, stage gate and `Bot`, with a `ShadowDevice`; one line per frame and no input |
| Replay | `vanta/core/live.py` `ImageSource` | one frame, a sorted frame directory or animated WebP, for rehearsals and calibration |
| Detection | `vanta/core/screenvision.py` `BarDetector` | finds green, cyan and red health bars, answers `player`, `enemy` and `teammate` detections, and keeps each bar's identity across frames |
| Detection | `vanta/core/scene.py` `SceneReader` | the floor (the frame's dominant colour), the walls, the bushes, and the ball or the gems when the mode names one or `auto` reads both, all in the same `Detection` list |
| Detection | `vanta/core/scene.py` `SceneDetector` | `BarDetector` plus `SceneReader`: one `detect()` that keeps the `bars`/`ids`/`hold` contract every report already reads |
| Assembly | `vanta/core/vision.py` `build_world` | the same `World` the sandbox produces |
| HUD | `vanta/core/hud.py` `HudReader` | `hp` and `ammo` from the bar over the player; `super_charge` and `time_left` from fixed zones; a field that goes unreadable is held for a few frames and marked stale |
| Brain | `vanta/core/loop.py` `Bot` | one playstyle, the same API as the sandbox, `StageManager` gating |
| Input | `vanta/core/scrcpy_control.py` `ScrcpyControl` | headless standalone `scrcpy-server` on `app_process`; touch messages over its control socket, the path that worked in the old batches |
| Input | `vanta/core/input.py` `AdbDevice` | fallback one long-lived `adb shell`; `input touchscreen swipe`, `input touchscreen tap`; a silent shell is stopped after 3 s and reopened within a 2 s budget, never one process per frame |
| Gate | `vanta/core/live.py` `InputPolicy` | allow-list, action cap and counters in front of the device |

The viewport gate lives in `vanta/core/geometry_gate.py`: a frame that does
not match the active geometry is `geometry_mismatch` and is not read until the
new size is adopted. `docs/CAPTURE.md` has the record/replay commands, the
manifest, the window fallback reasons and the frames that still need a real
capture.

`vanta/core/live.py` also resolves the tools: `VANTA_MUMU_MANAGER` (default
`C:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe`), `VANTA_ADB`,
`VANTA_SCRCPY`, `VANTA_ADB_SERIAL` and `VANTA_PROFILE_DIR`. There is no
default serial. Without an explicit one it reads `MuMuManager info` for the
running instance's `adb_host_ip` and `adb_port`, then probes the documented
MuMu list (`16384 + 32*N`, each `+1`, and `7555`), then checks an already
connected loopback device, then uses the newest saved profile. `vanta setup`
writes one profile per adb serial under `%LOCALAPPDATA%\Vanta\profiles`; it
also tries BlueStacks and LDPlayer, reading their config ports before probing
the known lists. A candidate must answer `get-state` with `device`. `VANTA_WINDOW`
adds a title to accept, for a build that calls the window something other than
`Android Device` or `MuMu`. `docs/LIVESETUP.md` has the operator steps.

## What the scene reader sees

`BarDetector` has always answered *where the bodies are*. `SceneReader`
answers *what is around them*, from the same pixels, with no model to install.
It runs at most 960 px wide whatever the capture is (a 4K frame costs the same
as a 1080p one) and adds 28 ms to a 1080p frame and 14 ms to the 1297 px MuMu
window on this machine: that fits the ~1.5 fps adb route and costs the 30 fps
window route one frame.

| Thing | Rule | Measured |
|---|---|---|
| floor | the most common quantised colour (5 bits per channel), then its median | mauve 131/59/97 RGB on the 1080p Duo frame, purple 74/53/85 on the MuMu capture |
| bush | a cell (1/72 of the width) with at least 35% green or teal pixels | 83 boxes on the Duo frame; the graveyard coral is teal, not green, and is seen too |
| wall | a cell with at least 55% pixels brighter than the floor's luminance and not foliage; shadows are darker and are not drawn | 63 boxes, 12.7% of the 1080p frame; 38 boxes, 6.1% of the MuMu one |
| ball | a white sphere 2-6.5% of the width across, 78-128% roundness, 2-18% of it black (the pentagons), not touching the frame's edge | found on a drawn pitch; **not invented** on either real frame - the white sushi rice and the bones are rejected by the dark share |
| gems | saturated magenta blobs 0.6-2% of the width across and at least two blob cells wide, on the floor and not against a wall | three of three on a drawn frame; the pink fence of the graveyard map is not a gem |

Three guards keep the map from lying:

- **Bodies are not walls.** The box under every health bar, the bar itself and
  the team ring at the brawler's feet are cleared before the cells are
  classified. Without the ring, the brain would believe it is standing in a
  bush for the whole match: the ring is drawn in the team colour.
- **The controls are not walls.** The joystick, the attack/super cluster,
  "Teams left" and the corner buttons are masked: they are bright and they sit
  over the map.
- **The objective is mode-gated, and auto reads it.** `--mode brawl_ball`
  looks for the ball, `--mode gem_grab` for the gems, and every other mode
  looks for nothing. `--mode auto` looks for both and fixes the mode to Brawl
  Ball, Gem Grab, or the fight-first fallback from the first match frame that
  shows an objective. A white round prop on a Showdown map is sushi, and the
  mode is the only thing that can say a round white thing is a ball. A safe
  and a zone have no detector, so Heist and Hot Zone still say `objective
  none` rather than guessing.

The ball and the gems are **not validated on a real capture of their modes**:
no Brawl Ball or Gem Grab frame ships with the repository, so the rules were
built from the game's design (a white sphere with black pentagons, a small
magenta diamond) and validated to *reject* the lookalikes on the two real
frames. Auto chooses between them from those rules; it does not make their
finding validated. Add a first real capture of either mode to
`docs/calibration/` and pin it with a test before trusting them in a match.

The known hole: a **green pitch** (Brawl Ball) cannot be told from a bush by
colour. When the floor itself is green the foliage rule is switched off and
the scene reports no bushes instead of painting the whole field as cover.
Walls still work there; cover is a job for a model.

## What the route remembers between frames

A still frame is not a match: two frames are. Three small memories are what
make the live route behave like a player instead of a screenshot analyser.

- **Bar identity.** `BarDetector` matches each bar to the previous frame's bar
  by position (`IDENTITY_RADIUS`, 90 px) and never across colours: a green
  ally, a cyan teammate and a red enemy are three separate identities. A bar
  that flashes out for up to `HOLD_FRAMES` (3) frames is held and keeps its id;
  a bar that comes back across the map is a new brawler with a new id. The
  detector reports `ids` handed out and the size of `hold`, so a run can tell a
  stable match from a detector that is inventing a body per frame.
- **The HUD's short hold.** `HudReader` serves an unreadable `hp`, `ammo` or
  `super_charge` from the last good read for up to 12 frames (~0.4 s at 30 fps)
  and marks it in `Hud.stale`; after that the field is `None` again. One effect
  over the bar no longer reads as a reload, and a field that is gone for good
  is still unknown instead of guessed.
- **The enemy bars.** Read once every 6 frames and paired by position, because
  a bar changes on a hit, not on a frame.

The three bar colours are measured, not guessed: on a real 1080p
`screencap` the player's bar is green (BGR 54/219/71), a teammate's is cyan
(253/224/2) and an enemy's is red (58/31/205). The pink "Teams left" band
(161/48/86) is not a bar: its red is only 75 above its blue, while a real bar
is more than 120 above both other channels.

## Measured capture ceiling at 720p

Measured on this machine on 2026-12-09, with MuMu at `720x1280` and
`wm density 240` (Brawl Stars restarted). The bench ran 6 s per row; `bad`
is the frame guard's duplicate/black count. The 8 fps gate is the warmup gate
in `sourcehealth.WARMUP_MIN_FPS`.

| Device | Source | max-size | max-fps | bit-rate | fps | bad |
|---|---|---|---|---|---|---|
| 720x1280 | scrcpy, target 30 | 720 | 60 | 4M | 30.17 | 0 |
| 720x1280 | scrcpy, target 30 | 480 | 60 | 4M | 30.17 | 0 |
| 720x1280 | scrcpy, target 60 | 720 | 60 | 4M | 60.17 | 0 |
| 720x1280 | scrcpy, target 60 | 480 | 60 | 4M | 60.17 | 0 |
| 720x1280 | adb png | — | — | — | 2.7 | 0 |
| 720x1280 | adb raw | — | — | — | 6.5 | 0 |
| **720x1280** | **adb raw x2** | — | — | — | **10.8** | **1.5% same** |
| 540x960 | scrcpy, target 30 | 720 / 480 | 60 | 4M | 30.2 | 0 |
| 540x960 | scrcpy, target 60 | 720 / 480 | 60 | 4M | 60.2 | 0 |
| 540x960 | adb png | — | — | — | 4.03 | 0 |
| 540x960 | adb raw | — | — | — | 7.81 | 0 |
| 540x960 | adb raw x2 | — | — | — | 13.17 | 0 |

The scrcpy rows measure what OpenCV decodes from the growing recording, not
a fresh frame: the file is replayed from its start when it reaches EOF, so a
high number there is not proof of a fresh frame. For a fresh frame every
capture the run uses **adb raw x2** (`AdbParallelSource`, two `screencap`
transfers with one newest-frame cache). It holds **720x1280** at **10.8 fps**
with **1.5% duplicates**, so the highest resolution that clears 8 fps is 720p.
The 30 s match warmup measured **10.36 fps, 0 bad in 312 frames**; the full
live cycle after it measured **5.5 fps** because the model, HUD and scene
consume part of each frame. The gate is a capture gate: it keeps 8 fps and is
the number to quote for capture, not a promise for the whole decision cycle.

## Match-start gate

The first five warmup frames must show the player's own bar, a lit attack
button and at least one enemy bar. The old rule asked for three enemy bars in
five frames. Enemies hide behind walls, bushes and their health numbers, so
that layout is not guaranteed in a normal match; the bot could be ready to
fight and still refuse to start. The new rule is in
`vanta/core/match_gate.py`. A miss keeps the last frame in
`logs/gate-fail-last.png`, records the gate window in the warmup report and
stops the run before any input. The same five-frame proof is shown in
`logs/gate-sample.json`.

## The frame proof

`hud.match_signals` answers a different question: does this one frame show a
live match. It reads two shape anchors, and either one is enough: the dark
clock pill at the top centre, or the player's bar with its three-slot ammo
strip under it. On a hand-checked 96-frame sample of `captures/states` (43
live matches, 53 menus) it finds 40 of the 43 live frames (93.0%) and none of
the 53 menus. The old bar, clock and ring rule found 27 of 43 (62.8%): a
death screen hides the bar, and the mode's own banner can cover the clock.
The names in that folder are not ground truth (a third of the `result` and
`brawler_select` frames are live matches); the sample and its verdicts are in
`tests/fixtures/verified_gate.json`.

The shot bench is `scripts/fire_bench.py`. It passes every saved frame
through the real brain and prints, per frame, whether the universal
playstyle proposes a shot and which condition stopped it: no red bar, a red
bar the world did not turn into a body, out of range, wall, empty magazine,
the file's `ammo < 0.5` reloading rule, or the policy. It needs no device and
no window:

    .venv/Scripts/python.exe scripts/fire_bench.py \
        --folders captures/match,captures/match11,captures/states

## Commands

Run from the repository root. The live extras are `numpy`, `mss`, OpenCV and
`onnxruntime`. `pip install -e .[live]` installs all of them; OpenCV decodes
the headless scrcpy recording and handles PNG for `AdbSource` and `--shot`.
Pillow is an alternative only for the PNG path, not for scrcpy.

### `--check`

    python -m vanta.live --check
    python -m vanta.live --check --lang es
    python -m vanta.live --check --json

Runs `preflight()` in this order: `adb`, `device` (one `adb connect` retry),
the game (`pidof`, then `ps -A`), then when the device is online: `screen`
(`wm size`, override first), `input` (one `shell echo` round-trip, no touch is
sent), a capture burst (0.4 s by default, `FAIL` under 5 fps, with the
measured rate and the frame budget in the detail), `layout` (the `--layout` in
use, or the default, checked against the captured frame), an optional
`geometry` warning when the captured frame and `wm size` disagree by more than
15%, and `hud` (`find_bars` + `HudReader`). A player bar only counts as `OK`
when the magazine shows at least two pips: a green strip without them can be
a teammate. The setup lines come last: `scrcpy` (headless capture is
available, or the exact Windows install command is printed), `onnxruntime`
(importable, or the install command), `model` (a `.onnx` is present, loads
and has the seven live classes; `warn` when there is none, with the absolute
`models` path) and `profile` (the saved serial, resolution, dpi, rotation and
pixel scale; warns when the device reports a different size).
`scrcpy` is a warning unless `--source scrcpy` was requested, where it is a
failure; `onnxruntime` and a missing model are warnings because the
bars and scene still run. Early stops are deliberate: no adb returns
`adb`/`device`/`game` plus the setup lines; a device that is not `device`
returns before capture. A missing `wm size` only skips the geometry line: the
capture still runs and the layout is checked against the frame it actually
returns.

The report opens with `VANTA <version> · preflight`, so a pasted transcript
says which build produced it. English uses `OK`, `WARN` or `FAIL`; `--lang es`
uses the same shape with `OK`, `FALTA` or `FALLA`, a count in Spanish and
`LISTO` / `NO LISTO` at the end. A line that is not `OK` also prints a
`-> hint`, the next step (set `VANTA_ADB`, start MuMu, open the game, play a
match, use `--source window`). A tally closes the list (for example
`9 checks · 7 ok · 1 warn · 1 fail`), then the last line is `READY` or `NOT READY` from
`ready_to_arm()`. `--json` prints the same list as
`[{"name", "state", "detail", "hint", "detail_es", "hint_es"}]`.

Exit codes: `0` only when `ready_to_arm()` passes; `5` when any check failed
or when a warning-only preflight is still `NOT READY` (a lobby hides the HUD).
The exit code and the last line always agree.

### `--shot`

    python -m vanta.live --shot frame.png

Captures one frame from the selected source, saves the PNG, and prints the
same block a person reads after any single frame:

    VANTA 0.5.3 · frame 1920x1080
      stage   match · player bar
      screen  match · player bar
      bars    ally#1 111x12 77% +3pips, enemy#2 94x6 40%
      ids     2 handed out · 0 held
      scene   walls 73 · bushes 137 · objective none
      mode    bounty (auto)
      player  111x12 at 908,428 · hp 77% · ammo 3/3 · fresh
      hud     super 42% · clock n/a (unreadable) · enemies 0 · ok

`stage` is the gate: `match · player bar` or `no_match · no player bar`. On a
frame that is not a match every combat line says `no_match` and no number is
printed at all; `screen` then shows the label it refused (`unknown 0% ·
below_threshold`) instead of a menu. `bars` is `label_bars`: kind, detector
id, size, fill and pips where there are any. `ids` says how many identities
the detector handed out and how many were served from the previous frame's
hold. `scene` is `Scene.describe()`: how many wall and bush boxes that frame
produced, and the ball or the gems when the mode names one. `player` gives the
bar under the player, its hp and magazine (`fresh`, or `held: hp` when the HUD
served a field from its hold), or the reason no player was found. `hud` adds
the fields `player` does not carry, each with its confidence when it is not a
fresh read, and the read's own verdict (`ok`, `unreadable`).

Exit codes: `4` if the source cannot open or grab; `1` if the frame cannot be
encoded; `0` otherwise. `--shot` never sends input.

### `--replay`

    python -m vanta.live --replay docs/calibration/mumu-default.webp --crop 28 --shadow 6

Runs the whole route against one saved frame, a sorted directory of frames, or
an animated WebP (read frame by frame; the last frame is held at the end).
`--crop N` drops N rows from the top, which removes the title bar from a
window screenshot. `--replay` with no
`--shadow`/`--live` defaults to `--shadow 5`. `--replay` with `--live` is
refused (exit `6`): a still frame is not a match.

This is the safe rehearsal: real pixels, real detector, real HUD reader, real
brain, and `ShadowDevice` records what it would have sent. A replay never
touches the device, so it skips the preflight and says so in its first line
instead of printing a capture `FAIL` for a route that never captures. On this
machine, with the real capture:

    python -m vanta.live --replay docs/calibration/mumu-default.webp --crop 28 --shadow 4 --fps 15

    replaying docs/calibration/mumu-default.webp · no device is touched

    VANTA 0.3.1 · SHADOW (no input) · image replay · 4.0 s at up to 15 fps
      frames  60 · 14.9 fps · 4.0 s · time
      match   seen · stage MATCH
      bars    3 in the last frame · 0 held · 3 ids handed out
      scene   walls 38 · bushes 107 · objective none
      device  60 moves · 0 actions · 57 commands (3 shown)
      send    first 3 of 57:
                swipe 110,586 -> 12,595
                swipe 110,586 -> 13,595
                swipe 110,586 -> 13,594

Counts and endpoints depend on the frame and the machine; the shape of the
block is what is fixed. `actions` is 0 there because the one enemy bar in
that frame sits outside Bull's `engage` range (330 px against 174 px): the
brain walks toward it and correctly holds fire. The synthetic frame shows the rest of the path:

    python -m vanta.live --replay docs/calibration/drawn-720p.png --shadow 7

    VANTA 0.3.1 · SHADOW (no input) · image replay · 7.0 s at up to 30 fps
      frames  105 · 14.9 fps · 7.1 s · time
      match   seen · stage MATCH
      bars    3 in the last frame · 0 held · 3 ids handed out
      device  105 moves · 14 actions · 116 commands (31 shown)
      send    first 12 of 116:
                ...
                ability 1138,538 aimed
                ...

The `ability` line is an aimed attack recorded by the device wrapper (the
attack button is at 0.889 x 0.747 of 1280x720 = 1138,538), not a super: the
wrapper classifies the centre, `ShadowDevice` records it here, and a live run
sends it through `InputPolicy`. `docs/calibration/drawn-720p.png` is drawn by
`tests/test_screenvision.py`, not a game capture; the real frame is
`mumu-default.webp`.

`N commands` counts every command the brain asked for; `(M shown)` is the
distinct list kept below it (consecutive duplicates collapsed, at most 40),
of which the block prints 12.

### `--bench`

    python -m vanta.live --bench 10s
    python -m vanta.live --bench 10s --bench-out bench-live.json

Runs the chosen capture and detector for the duration with no brain and no
touch, then prints one JSON object: `capture.fps` (grab only),
`pipeline_fps`, `capture.ms_p50`, `inference.ms_p50`, and `input.ms_p50` from
one persistent `adb shell` echo. With `--model` and `--replay` it measures the
model per available ONNX Runtime provider and writes a `providers` array with
mean, p50, p95 and fps; see [`INFERENCE_GPU.md`](INFERENCE_GPU.md). A missing
model, device or provider is reported instead of crashing. Full schema and the
MuMu setup are in `docs/LIVESETUP.md`.

### `--shadow`

    python -m vanta.live --shadow 20

Captures from the live source (`--source auto` prefers headless scrcpy, then
the window), runs the brain, sends nothing. Prints preflight, then a progress
line every 15 frames (`elapsed · frames · stage · hp`), then the summary and
up to 12 would-be commands. Use it before `--live` on any new window, layout or
brawler.

### `--live`

    python -m vanta.live --live 20 --arm --allow attack

`--live` refuses to run without `--arm` (exit `6`) and refuses to arm unless
`ready_to_arm()` passes on the preflight it just ran (exit `7`). It wraps the
real `AdbDevice` in `InputPolicy`, prints the allowed kinds and the action cap,
and stops on its own via `LiveSession`.

`--allow` is a comma list: `attack` (default), `super`, `gadget`. `--max-actions`
defaults to `5000` total taps and abilities (movement is not counted).
`--fps` defaults to `30`; `--brawler` to `bull`; `--playstyle` to
`playstyles/universal.pyla`. `--mode` defaults to `auto`: the scene reader
can see a ball and the gems, but not a safe or a zone, so it fixes Brawl Ball
or Gem Grab from the first match frame that shows an objective and falls back
to a fight-first mode otherwise. Pass the real mode with `--mode brawl_ball`
or `--mode gem_grab` to skip that read; `heist` and `hot_zone` still play
with `objective none`, because nothing detects a safe or a zone yet. A session
that started in the lobby waits for the first player bar before resolving auto.
A respawn is not a new match: auto keeps the mode through the 7 s a Brawl Ball
respawn can take while the match clock keeps counting. A result either hides
that clock or freezes it for two seconds, and the next player bar then re-arms
auto for the next match; a player bar gone for 8 s is the fallback.

`--keep-playing` keeps watching after a match ends, through the result and the
next lobby, and resumes on the next player bar. It sends nothing outside a
match: the next one starts when you start it, not by a tap from VANTA.

An armed `--live` run adds the explicit menu-driving cycle built on top of
that watch: lobby, brawler selection, match, result, lobby and requeue. It
never starts by itself, uses the same `--arm` gate and `session.lock`, and has
its own recovery budget and local rotating log. `--full-auto` enables the same
cycle in shadow. Its uncalibrated menu rules and its limits are in
[`FULLAUTO.md`](FULLAUTO.md).

Exit codes: `8` if the run produced no frames; `0` otherwise. A run that stops
for a safety reason after at least one frame exits `0` and prints the reason;
ESC before the first frame exits `8`.

### Other flags

| Flag | Effect |
|---|---|
| `--source scrcpy\|window\|adb\|adb-parallel\|auto` | force a capture path; `auto` tries headless scrcpy, then the window, then adb screencap; `adb-parallel` runs two raw ADB captures and keeps the newest frame |
| `--window TITLE` | title substring for window capture (default `Android Device`, then `MuMu`) |
| `--serial SERIAL` | adb serial, overriding the one read from MuMu instance 0 |
| `--layout FILE` | JSON touch layout, see Calibration |
| `--model PATH` | an ONNX detector to read beside the bars and the scene (default: the first `.onnx` in `models`) |
| `--model-classes A,B,C` | the model's export order. Required, from the flag, `classes.json` beside the `.onnx` or `VANTA_MODEL_CLASSES`: V1 and the v0.8 `play.py` disagree, so there is no default to guess |
| `--bench DURATION` | measure capture fps, inference ms and input echo ms; prints JSON, no brain and no touch |
| `--bench-out PATH` | also write the `--bench` JSON to a file |
| `--json` | machine-readable `--check` only |
| `--version` | print `VANTA <version>` and exit `0` |

`--shadow` and `--live` together are refused (`6`): the duration of one and
the arming of the other would send real input for the wrong window.

Exit codes across `main()`: `0` help, a clean `--check`, a successful
`--shot`, or a run with frames; `1` PNG encoding failed; `4` capture or the
session build failed; `5` a `--check` that is not ready (any fail or a
warning-only preflight); `6` `--live` without `--arm`,
`--replay` with `--live`, or `--shadow` with `--live`; `7` arming refused by
preflight; `8` a run with zero frames; `9` a `--layout` file that is not JSON.

## Safety model

Every guard is in the run path, not in a warning.

**Shadow is the default run mode.** `--shadow` builds the bot with no device
and then attaches `ShadowDevice`, which records `swipe`, `tap` and `ability`
strings and holds no process. `--live` is the only path that constructs an
`AdbDevice`, and it needs `--arm`.

**Arming needs evidence.** `ready_to_arm(checks)` returns false if any check is
`FAIL`, or if the `hud` check is not `OK`. A device that is up but sitting in
the lobby fails the second condition: `HudReader` needs the player's bar, which
only exists in a match.

**The combat readers only read in a match.** The gate is closed by default: a
reader that is not told the stage (or is told anything but `MATCH`) is not a
match with a lower confidence. `HudReader.read(...)` then returns `None` for
health, ammo, super and clock, no enemies and `reason = no_match` for each
field, before it touches a zone. Only a bench or a calibration tool, which
has no stage machine, passes `assume_match=True`; `hudprobe` does it only when
the operator gives a player box, and prints each field with its reason. The scene
detector also refuses to read a map without a player bar, so the launcher does
not invent walls. Every reading carries what it is worth: below a gate the
report prints the value *and* its `reason` (`no_ring`, `held`, `no_match`,
`below_threshold`) plus confidence, instead of a bare number. The screen
reader is the first gate: a frame without a player bar, a portrait grid, a
button-like bottom band or a dialog is `unknown`, and `FullAuto` sends no tap
for an unknown screen.

**The brain only acts in a match.** `Bot.step()` calls
`StageManager.observe(world.player is not None)` and returns
`(0.0, 0.0)` before the device when the stage is not `MATCH`. The live build
uses `StageManager(lobby_after=12, leave_after=3)`: a menu sends nothing, and
a bar that disappears mid-match stops dispatch within three frames (~0.1 s at
30 fps) instead of the two seconds a sandbox death is given. The session has
its own `player lost` watchdog on top of that, with an 8 s grace so a Brawl
Ball respawn (7 s) comes back before the run stops; `--keep-playing` removes
that stop and waits through the result into the next match.

**The allow-list and the cap.** Every call into the device is classified by
coordinates, not by what the brain intended. `InputPolicy.tap()` finds the
nearest layout button within `KIND_RADIUS` (24 px); a point that matches no
button is refused, so the engine's legacy hypercharge offset cannot arrive as
an "attack". `InputPolicy.ability()` classifies the button centre the same
way. The resulting kind must be in `--allow` and `self.actions` must be under
`max_actions`; otherwise the call is counted in `blocked` and dropped.
`move()` is never blocked and never counted as an action.

A gadget is only addressable when `--layout` gives it a `gadget` point; with
the default layout a gadget request classifies as `unknown` and is blocked.
Hypercharge is dispatched through `device.tap()`, so it is classified like any
other tap: unconfigured it lands on no known button and is blocked, and
configured it needs `hypercharge` in `--allow`.

**A dead channel gets one frame.** `AdbChannel` records a write/read failure
instead of raising, and a watchdog stops a shell that does not echo within
3 s. `AdbDevice.channel` reopens a channel that had worked with a 2 s
budget, and immediately once per budget when it had already echoed a
command; a shell that never answered waits out the budget, so a broken adb
cannot spawn one process per frame. `Bot.step()`
reports a device error for that frame; `LiveSession` allows one such frame
for the reopen and halts with `device: ...` only if the next step fails too.
A transient drop becomes a ~33 ms gap, not the end of the run.

**A resized frame stops the run.** The buttons were measured on the first
frame; `LiveSession(size=...)` halts with `frame size changed` when the world
dimensions move, rather than tapping where the attack button used to be.

**Stops that do not go through the brain.** `LiveSession.run()` calls
`abort_pressed()` every iteration. It checks for `%TEMP%\vanta.stop` first
(create it from any window when the console is not focused) and then for ESC
in the console queue; Ctrl+C is caught around the frame and the sleep. The
session also halts on `player lost` after the bar has been gone for
`player_grace` (8.0 s by default, enough for a Brawl Ball respawn) *after*
it was first seen, on any
`bot.stats.device_errors`, and on an engine exception. `--seconds` is a hard
deadline regardless.

The returned `reason` is one of `time`, `player lost`, `frame size changed`,
`ESC pressed`, `engine: ...`, `device: ...`, or `stopped` when an external
`stop` event ended the run.

## Calibration

`Layout` holds touch targets as fractions of the captured viewport, measured
on a 1297x752 MuMu viewport:

| Target | x | y |
|---|---|---|
| Joystick | 0.085 | 0.780 |
| Attack | 0.889 | 0.747 |
| Super | 0.848 | 0.894 |

A different in-game control layout, window size or emulator moves them. Pass a
JSON file:

```json
{
  "joystick": [0.085, 0.780],
  "attack": [0.889, 0.747],
  "super": [0.848, 0.894],
  "gadget": [0.930, 0.830],
  "hypercharge": [0.960, 0.760]
}
```

A missing `joystick`, `attack` or `super` keeps its default above; `gadget`
and `hypercharge` stay `None` unless given, and their absence is meaningful
(see above). The JSON key is `super`, not the Python field `super_`.
`Layout.validate()` rejects a frame smaller than 320x240, any fraction outside
`[0, 1]`, and two targets closer than 48 px (a 24 px classifier radius in each
direction) so an overlapping super cannot be read as an attack. `preflight()`
validates the layout the run will actually use: `--layout` is loaded before
`--check` and before arming.

Use `--shot` to check that detection and the HUD line up on the captured
viewport. `describe()` prints one entry per bar with its size and pips
(`ally 72x8 +3pips, enemy 64x6`), and the player line prints the bar's top-left
corner. If the player is not found, the shot prints that instead of guessing.
The touch targets are a separate question: only a shadow or live run shows
whether a swipe moves the brawler and a tap fires.

## What is verified, and what is not

Verified:

- **The scene on both real captures.** `tests/test_scene.py` pins the floor
  colour, 63 wall boxes and 83 bush boxes on the 1080p Duo frame, 38 walls and
  107 bushes on the MuMu one, the sushi hedge as bush and the sushi roll as
  wall, the teal coral as bush, the stone as wall, and the player's centre in
  neither: the team ring under the brawler is cleared before classification,
  so the brain cannot believe it is hidden when it is not.
- **No objective is invented.** Read as Brawl Ball the Duo frame answers
  `None` (the white sushi rice has no pentagons); read as Gem Grab it answers
  no gems (the pink fence is a wall, not a gem). A drawn ball on a drawn pitch
  is found at its centre, and the ball is cleared from the walls so the brain
  does not path around the thing it must carry.
- **Detector and HUD on a real match frame.** `--shot --source adb` ran against
  a live Duo Showdown match on this machine (1920x1080, Brawl Stars running):
  it found the player's bar (112x12, three pips) and the teammate's cyan bar
  (95x8, `mate`), picked the green bar as the player, and read hp 100% and ammo
  3/3. That frame is `docs/calibration/showdown-duo-1080p.webp`, and
  `tests/test_screenvision.py::RealDuoCaptureTest` pins it: the cyan teammate
  is a `TEAMMATE`, the pink "Teams left" band is not an enemy bar, and two
  scans of the same frame keep the same ids.
- **A wounded player on a real frame.** A later `--shot --source adb` in the
  same match caught the player at 77%: the 111 px bar has 86 px lit and the
  trophy counter "4975" is printed in white right over it. That frame is
  `docs/calibration/showdown-duo-damaged-1080p.webp`, pinned by
  `RealDamagedCaptureTest`. It is the frame that broke the old HUD: scanning
  down from 160 px above the body found the counter's bright outline first and
  reported 13%, so a nearly dead player read as a healthy one. Health is now
  read from the bar's dark track, which the counter does not have, and the
  same frame reads 78% and a full magazine.
- **A shadow run on the live device.** `--shadow 12 --source adb` captured the
  match, read hp 61% and ammo 2/3, entered `Stage.MATCH`, and sent nothing
  (the report's command count is what the brain asked for; `ShadowDevice`
  holds no process). The run ended on `player lost` after the bar left the
  screen.
- **Detector and HUD on the calibration capture.**
  `docs/calibration/mumu-default.webp` still finds the player's bar with
  three pips, the teammate's cyan bar cut by the left edge of the screen, and
  one enemy bar, picks the pip bar as the player, and reads hp 99% and ammo
  3/3. That is the frame the HUD was calibrated on.
- **The window capture path on this machine.** `--shot` ran here against the
  MuMu window: the window source returned its 1280x760 client area and wrote a
  PNG. The DPI fix in `dpi_aware()` exists because a scaled desktop otherwise
  addresses the wrong screen region. Capture is MuMu-only (the window's owning
  process must be a `MuMu*` image) and refuses when another window covers it:
  `mss` reads the composited screen, not a window's backing store.
- **The full route on a still frame.** `--replay ... --shadow` reaches
  `StageManager.MATCH`, reads hp, runs the playstyle and records would-be
  commands. `tests/test_live.py` covers the same route with a drawn frame plus
  the policy, watchdog, ESC and arming rules.

Not verified:

- **No armed run has been made.** `--live --arm` has never touched the game:
  this repository has not sent a swipe or a tap to Brawl Stars. The device
  answers adb and the detector reads a live match, but the input path still
  has only unit coverage (`tests/test_input.py`). The first armed run should be
  a shadow first, then `--live --allow attack` for a few seconds.
- **The scrcpy source has not carried a live match here.** scrcpy is not
  installed on this machine. Its headless arguments and process cleanup have
  unit coverage, but the growing Matroska read and its real frame rate have
  not been measured. `docs/LIVESETUP.md` says how to install and use it.
- **The window source has not carried a live match here.** `--check` failed
  `capture` with "the emulator window is covered or not in front" while the
  device itself answered: `mss` reads the composited desktop, so the MuMu
  window has to be visible and in front. `screencap -p` works but measured
  1.5 fps on this machine; the raw `screencap` skips the device's PNG encoder
  and the window source's `mss` frame rate has not been measured here, so a
  session wants the route it has measured.
- **The mode name, the score and the map are not detected.** `--mode` tells
  the brain which win condition to assume, and `auto` infers Brawl Ball or Gem
  Grab from the ball or the gems. Nothing reads the lobby or the scoreboard,
  so a session never knows the mode's name, who is winning or where the
  objective is.
- **The scene reader has not run on an armed session.** Its thresholds come
  from two captures (a mauve-floor Showdown map and a purple-floor graveyard
  one). A new palette is an unknown, and a green pitch reports no cover on
  purpose. The ball and the gems have no real capture at all: their rules
  were built from the game's design and validated to reject the lookalikes on
  the two frames, not to find the real thing in its own mode.
- **Super charge and clock are not calibrated for live.** Both come from fixed
  zones in `hud.DEFAULT_LAYOUT`, measured on a window capture;
  `docs/CALIBRATION.md` records the super zone as uncalibrated and reading 25%
  on that capture. Treat both as unknown until a charged and an empty frame
  (and a mode with a clock) are captured from the same viewport used live.
- **The input layout is measured, not confirmed in a match.** The fractions
  above come from the same screenshot. A first live run should be
  `--shadow`, then `--live --allow attack` for a short window, checking that
  the swipes move the brawler and the taps fire.

## Optional model path

`vanta/core/model.py` is the socket for a trained detector, and the live route
loads one when it finds one:

    python -m vanta.live --replay frame.png --model models/entities.onnx
    python -m vanta.live --shadow 20 --model C:\models\entities.onnx
    set VANTA_MODEL=C:\models\entities.onnx   (Windows; the default lookup)

With no `--model` and no `VANTA_MODEL`, the first `.onnx` in `models/`
is used. With no file at all the run is the rule-based route, unchanged: the
model is optional in every sense. A file the operator did **not** name that
cannot load (a half download, a missing runtime) is skipped, never a run that
cannot start; only `--model` or `VANTA_MODEL` can stop it. `--check` reports
the `model` line: `warn` when there is none, when a stale `VANTA_MODEL` is
ignored, or when an auto-discovered file cannot load, and `fail` when the
path the operator named does not exist or cannot load.

The order has no default: `--model-classes enemy,player,teammate` (or a
`classes.json` beside the model, a per-model `<name>.classes.json`, or
`VANTA_MODEL_CLASSES`) is required whenever a model loads. PylaEntityDetector's
V1 listing and the v0.8 `play.py` disagree on the order, and an index read
with the wrong order would call the player its own enemy, so the socket
refuses instead of guessing. The `*_position` names used by some public
exports are mapped to `player`, `enemy` and `teammate`; no other alias is
guessed.

The model's boxes are merged with the rule-based ones (`merge`): the bar
detector's entity keeps its id and its health fill, a model box on the same
body is dropped, and every other class - `wall`, `bush`, `ball`, `gem`,
`safe`, `zone`, `projectile`, `super_area`, `pet` - goes through class-wise
NMS with it. A model that throws on a frame is counted in `errors`, kept in
`last_error`, and skipped: one optional detector must not end a live run.

**No weights ship with this repository.** VANTA is MIT; the community models
are not. PylaAI's repository is CC BY-NC 4.0 (no selling), but the ONNX
exports inspected for this project declare AGPL-3.0 in their own metadata;
`AngelFireLA/BrawlStarsBotMaking` has no repository licence and VvokAI's
public source has no licence file. That is a conflict, not a permission, so
no public model met both a clear licence and the seven-class contract. The
only export inspected that is shape-compatible is available through
`scripts/fetch_model.py --preset pyla-specific`; it uses `*_position` names
that the socket maps, but its licence is unresolved and it stays local. The
operator may download a model they have the right to use with
`scripts/fetch_model.py`; VANTA reads it and ships none of their code or
weights. Do not commit a model, do not put one in `assets/` in git, and do not
redistribute it with a build. A model trained on your own captures has no such
problem and is the better path: `training/README.md` covers capture, labels,
training and export, and `docs/DATASET.md` points at the same flow.

## Before the first real match

1. `python -m vanta.live --check` until it prints `READY`; every FAIL prints
   the next step it wants.
2. `python -m vanta.live --shadow 20 --source scrcpy` in a match (or
   `--source window`, which has to be visible: `mss` reads the desktop):
   confirm `match seen: yes`, a stable id count, sensible movement and no
   `player lost` in the first seconds. `--source adb` works too, but it is
   the slow route here: the raw `screencap` skips the PNG decode (0.0 ms
   against 33 ms on a 1080p frame), and the 8.3 MB transfer is unmeasured on
   a device.
3. `python -m vanta.live --live 15 --arm --allow attack`, then stop with ESC
   and look at the summary. Add `super` only after that.
4. Keep one hand on ESC. The session also stops after `--seconds`.

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose. The bot only sees what
is on screen: it does not read the mode name, the score or the map, and
`--mode` or the auto objective tells it which win condition to assume.
