# Live setup against MuMu

This is the operator's path for the real route: MuMu Player, Brawl Stars on
the emulator, a stream capture, the detector and the brain. Nothing here opens
a VANTA window. `--shadow` is the default way to watch the route; real input
requires `--live --arm` and is not part of this setup.

The route never reads or writes game files and never touches game memory. It
reads screen pixels and, only when armed, sends ADB touches.

## 0. One command for the device

After the source install (`install.ps1` or `pip install -e ".[live]"`), run:

```bat
vanta setup
```

From a checkout without activating the environment:

```bat
.\.venv\Scripts\python.exe -m vanta setup
```

It tries MuMu, BlueStacks, LDPlayer and then an Android over USB, in that
order. For each emulator it looks for the `adb.exe` in the usual install
folder, reads the live port from MuMuManager or the BlueStacks/LDPlayer
config when that file exists, and probes the documented port list only when
the file cannot provide one. It keeps the first serial whose `get-state` is
`device`. It starts no emulator, opens no window and asks for no click.

The result is one JSON profile per serial:

```json
{
  "schema": 1,
  "serial": "127.0.0.1:16416",
  "source": "mumu",
  "adb": "C:\\Program Files\\Netease\\MuMuPlayer\\nx_main\\adb.exe",
  "resolution": {"width": 1280, "height": 720},
  "dpi": 240,
  "rotation": 1,
  "scale": {"x": 0.00078125, "y": 0.0013938888888888888}
}
```

The source table is [`config/emulators.toml`](../config/emulators.toml); it owns the
Windows paths, process/window names, ADB port candidates and the generic USB
fallback. `setup` always tries `adb devices` before a port guess, and the
profile is selected by the serial/port that is actually online.

Profiles live in `%LOCALAPPDATA%\Vanta\profiles`, or in `VANTA_PROFILE_DIR`
when it is set. The scale is exactly `1 / width` and `1 / height`; it maps a
captured pixel to the 0..1 coordinates the live route uses. `--check` reads
the matching profile, or the newest one when no serial is named, and prints
one `profile` line. If no adb exists in the emulators or on the system,
`setup` says so and prints:

```bat
winget install --id Google.PlatformTools -e
```

For the compact report instead of a capture, run:

```bat
vanta doctor
```

It prints the detected emulator, serial, live resolution, DPI, rotation,
adb, scrcpy, onnxruntime, model, playstyle, HUD layout and every missing
prerequisite.
It does not open a window, start the emulator or start the game. The full
profile-reference and troubleshooting tables are in
[`EMULATORS.md`](EMULATORS.md).

## 1. MuMu Player

1. Install MuMu Player 12 and start the instance that has Brawl Stars.
2. Open the instance's top-right menu and choose **Problem Diagnostics**.
   The **ADB debugging port** is listed there. With several instances, open
   MuMu Multi-instance and click the **ADB** icon on the running instance.
3. Connect once from a terminal:

   ```bat
   adb connect 127.0.0.1:<port>
   adb devices
   ```

   The device line must say `device`, not `offline` or `unauthorized`.

MuMu's documented port rules:

| Build | Port |
|---|---|
| MuMu Player 12, instance 0 | normally `16384` |
| MuMu Player 12, instance N | `16384 + 32 * N` (16416, 16448, ...) |
| port already taken | the same base `+1` (16385, 16417, ...) |
| old builds | `7555` |

VANTA never assumes one of those numbers. It asks `MuMuManager info` for
`adb_host_ip` and `adb_port`; when the manager has no answer it probes the
documented list (`16384 + 32*N`, each `+1`, and `7555`), then checks the
already connected loopback devices. A candidate must answer
`get-state` with `device` before it is used. Set `VANTA_ADB_SERIAL` to override
the result.

Example:

```bat
set VANTA_ADB_SERIAL=127.0.0.1:16416
python -m vanta.live --check
```

## 2. Resolution and layout

Use a supported landscape resolution, for example 1920x1080 or 1280x720.
The default layout is normalized, so a resize or a rotation is safe: on the
next frame VANTA recomputes the joystick, attack/super/gadget targets and the
input classifier from the new width and height. An unsupported new size stops
the run before any old pixel is reused. If you want a fixed calibration for a
test, keep the window at one size.

The default layout is measured on a 1297x752 MuMu viewport:

| Target | x | y |
|---|---|---|
| Joystick | 0.085 | 0.780 |
| Attack | 0.889 | 0.747 |
| Super | 0.848 | 0.894 |

If the controls are elsewhere, write a JSON file and pass `--layout`:

```json
{
  "joystick": [0.085, 0.780],
  "attack": [0.889, 0.747],
  "super": [0.848, 0.894],
  "gadget": [0.930, 0.830]
}
```

`--shot` prints the detected player bar and its top-left corner. Use that to
confirm the capture is the viewport the layout was measured on. A viewport
outside the supported table is refused by `--check` and by an armed run; a
rotation or an emulator resize during a session recalculates the pixel zones
instead of reusing the old ones.

## 3. Touch order

`adb shell input` can report success while the game drops the event with
`NO_INPUT_CHANNEL`. Armed runs use these paths in order:

1. **scrcpy control socket.** VANTA pushes the matching `scrcpy-server` to
   `/data/local/tmp`, starts it with `video=false audio=false control=true`,
   forwards a local port to its `scrcpy_<scid>` socket, and sends 32-byte touch
   messages. The server runs as `app_process`, so it injects through the same
   InputManager path as the old batches. No scrcpy window starts.
2. **ADB `input touchscreen`.** If the control server cannot start, one
   long-lived shell sends `input touchscreen tap` and `input touchscreen swipe`.
   This is a fallback, not proof: the game may still ignore it.

The selected path prints one line at startup: `input: scrcpy control socket`
or `input: scrcpy control unavailable (...)`. The live report and logcat are
the evidence; a tap is not counted as working until the captured screen changes.

## 4. Capture order

`--source auto` tries the paths in this order. None of them opens a VANTA
window or focuses an application.

1. **scrcpy, headless.** If `scrcpy` is on `PATH` or `VANTA_SCRCPY` names it,
   VANTA starts `scrcpy --no-window --no-playback --no-control --record
   <temp>.mkv` and reads the growing file with OpenCV's FFmpeg decoder. This is the stream path
   Pyla-style setups use. It needs `opencv-python`; `mss` is not involved.
   The console is hidden with `CREATE_NO_WINDOW` and `SW_HIDE`. The flags are
   the 2.x/3.x names: a 1.x build that only knows `--no-display` cannot start
   this path, so put a current scrcpy on `PATH` instead of relying on an old
   one.
2. **MuMu window, `mss`.** This grabs the emulator client area directly. It
   needs the window visible and in front: `mss` reads the composited desktop,
   not a window's backing store. If another window covers MuMu, the source
   refuses instead of reading the wrong pixels.
3. **ADB `screencap`.** Last resort. The raw form skips the device PNG encoder;
   the PNG form measured about 1.5 fps on this machine. `--check` fails a
   capture below 5 fps. A `screencap` route is for diagnosis, not for play.

Install the live extras once:

```bat
pip install -e .[live]
```

That installs numpy, mss, onnxruntime and OpenCV. OpenCV provides the FFmpeg
backend used to decode the scrcpy recording.

Force one path with `--source scrcpy`, `--source window` or `--source adb`.
`VANTA_WINDOW` overrides the window title when a build does not use
`Android Device` or `MuMu`.

## 5. `--check`

```bat
python -m vanta.live --check
python -m vanta.live --check --lang es
python -m vanta.live --check --json
```

English is the default (`OK`, `WARN`, `FAIL`). `--lang es` prints the same
lines in clear Spanish (`OK`, `FALTA`, `FALLA`) and `LISTO` / `NO LISTO`;
`install.ps1` uses that mode. Each failed line has a `->` next step. The
check order with a device is:

- `adb` and the discovered `device`;
- the Brawl Stars process (`pidof` or `ps -A`); an armed full-auto run
  launches the game with the hidden `monkey` intent when it is closed and
  waits for its pid, while `--check` stays read-only;
- `wm size`;
- one harmless `adb shell echo` (no touch);
- a capture burst with its measured fps and frame size;
- the layout against the captured frame, and the geometry warning when the
  capture and `wm size` disagree (a scaled stream is fine: taps are scaled
  to the device);
- the player's health bar and magazine;
- `scrcpy` (WARN under `--source auto`, FAIL under `--source scrcpy`);
- `onnxruntime` (WARN when it cannot be imported);
- the optional model (WARN when absent; the absolute `models` path is printed);
- the saved `profile`: serial, resolution, dpi, rotation and scale. When the
  live size is plausible but more than 15 % away from the saved profile, the
  profile is moved to the live size (with the live DPI and rotation) and the
  `screen` line says `profile updated from AxB to WxH`; a rotation is not
  drift.

Without a device it stops after `adb`, `device` and `game`, then adds the
`scrcpy`, `onnxruntime`, model, `profile` and `hud_layout` lines that do not
need a frame.

A lobby is a `WARN`/`FALTA`; it is not ready to arm. A capture under 5 fps is
a `FAIL`/`FALLA`. `--json` prints the same checks as an array with `name`,
`state`, `detail`, `hint`, plus the optional `detail_es` and `hint_es`.

Typical good lines:

```
OK    adb         C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe
OK    device      device · 127.0.0.1:16416
OK    screen      1920x1080
OK    game        pid 12345
WARN  scrcpy      not installed (not needed for --source window)
OK    onnxruntime installed
WARN  model       none in <checkout>\models: bars + scene only
OK    profile     127.0.0.1:16416 · 1920x1080 · 240 dpi · rotation 1 · scale 0.000521, 0.000926
OK    capture     window (mss) · 1920x1080 · 30 fps
OK    hud         ally#1 111x12 100% +3pips · hp 100% · ammo 3/3 · ...
READY: device, game, capture and HUD are live
```

The exact fps and bar sizes are machine-dependent. `READY` means the device,
game, capture and a readable player bar are present. It does not mean an armed
run has been tested.

## 6. `--shadow`

```bat
python -m vanta.live --shadow 20
```

This captures the chosen source, runs the real detector, scene reader, HUD and
playstyle, and records what it *would* send. It holds no ADB input channel and
sends no touch. The report shows frames, fps, stage, hp, how many commands were
requested and the first distinct commands.

Use `--shadow` before `--live`. The safe flags are:

```bat
python -m vanta.live --shadow 20 --source window
python -m vanta.live --shadow 20 --source scrcpy
python -m vanta.live --shadow 20 --source adb
python -m vanta.live --shot frame.png
```

`--replay <image|directory>` runs the same route on one saved frame, a sorted
frame directory or an animated WebP with no device and no capture. `--replay`
and `--live` together are refused.

## 7. `--bench`

```bat
python -m vanta.live --bench 10s
python -m vanta.live --bench 10s --bench-out bench-live.json
```

The bench is offscreen, has no brain and sends no touch. It opens the selected
capture path, grabs and detects frames for the duration, and measures one
harmless `echo` through one long-lived ADB shell. It prints one JSON object and
optionally writes the same object to `--bench-out`.

```json
{
  "schema": 1,
  "seconds": 10.003,
  "frames": 301,
  "pipeline_fps": 30.1,
  "capture": {
    "source": "scrcpy (headless)",
    "frame_size": [1920, 1080],
    "samples": 301,
    "ms_p50": 33.2,
    "ms_p95": 38.7,
    "fps": 30.1
  },
  "inference": {
    "detector": "CompositeDetector",
    "samples": 301,
    "ms_p50": 18.4,
    "ms_p95": 24.1,
    "fps": 54.3
  },
  "input": {
    "method": "one adb shell, echo round trip (no touch)",
    "samples": 5,
    "ms_p50": 8.7,
    "ms_p95": 11.2,
    "end_to_end_p50_ms": 10.1,
    "end_to_end_p95_ms": 13.0,
    "serial": "127.0.0.1:16416"
  }
}
```

Those numbers are the shape of the report, not a measurement from this
machine. `capture.fps` is the isolated rate from one `grab`,
`pipeline_fps` is frames divided by the whole loop's wall time,
`inference.ms_p50` is one `detect`, and `input.ms_p50` is the ADB shell
write-to-echo time. A missing device or capture produces `null` in that field
and an `error` string, never a zero. Exit code is `0` only when frames were
measured without an error, `4` otherwise.

## 8. ONNX model contract

There are no weights in this repository. To use a model, put it in `models/`
(`models/*.onnx` is gitignored), pass `--model`, or set `VANTA_MODEL`. The
model is optional: without it the rule-based bars and scene still run.

A model must be a YOLOv8-style detector exported to ONNX:

| Item | Contract |
|---|---|
| input | one tensor, `[1, 3, 640, 640]`, float32 RGB in `0..1` |
| preprocessing | whole frame resized with letterbox, not cropped; BGR capture is flipped to RGB |
| output | `[1, 4 + nc, N]` or `[1, N, 4 + nc]`; one-box outputs are accepted |
| box | `cx, cy, width, height` in the 640x640 input pixels |
| scores | one score per class after the four box values |
| classes | export order is explicit, never guessed |

The loader checks these shapes when the ONNX metadata exposes them. A fixed
input other than `[1, 3, 640, 640]`, or an output without `4 + classes`
channels, is refused before the first frame instead of failing in `detect`.

The class order can come from `--model-classes player,enemy,...`, a
`classes.json` beside the `.onnx`, or `VANTA_MODEL_CLASSES`. The seven names
the live route depends on are:

```
player, enemy, teammate, wall, bush, ball, gem
```

A model may add classes such as `projectile`, `super_area`, `pet`, `safe` or
`zone`; the world assembler reads those when present. The model contract is
tested with a fake ONNX session in `tests/test_model_contract.py`; a real
`.onnx` and `onnxruntime` are still needed for a real inference run.

All seven names above are required. `load_model` refuses a model that lacks
one; `--check` fails an explicit `--model` and warns for an auto-discovered
file, which the run skips. A model that only knows `player,enemy,teammate`
is not the live contract.

Missing model is expected:

```
WARN  scrcpy       not installed
     -> install it with: winget install --exact Genymobile.scrcpy; open a new terminal, or set VANTA_SCRCPY to the extracted scrcpy.exe
OK    onnxruntime  installed
WARN  model        none in <checkout>\models: bars + scene only
     -> put a seven-class .onnx in <checkout>\models, pass --model PATH, or set VANTA_MODEL; train one with training/README.md
```

`scrcpy` is a warning under `--source auto` and a failure under `--source
scrcpy`. `onnxruntime` and a missing model are warnings because the bars and
scene still run. The full path is printed so there is no question where the
weight goes. `training/README.md` has the capture, label, train and export
flow; `scripts/fetch_model.py` downloads a model you have the right to use
into the same ignored folder.

## 9. Input gate

The live route already has two gates:

- `ShadowDevice` records commands and sends nothing.
- `InputPolicy` classifies every tap by the layout, checks the `--allow` list
  and the `--max-actions` cap, and only then calls `AdbDevice`.

Normalized taps are available as `tap_normalized(x, y)` and
`ability_normalized(center)`, where both coordinates are `0..1` of the captured
frame. Out-of-frame and non-finite points are refused and counted as blocked;
they are not clamped onto a button. The live `Bot` sends those fractions when
the device exposes them; the pixel API remains for the shadow recorder and
older test fakes.

An armed run is the only path that constructs an `AdbDevice`:

```bat
python -m vanta.live --live 20 --arm --allow attack
```

Do not use `--arm` until `--check` says `READY` and `--shadow` shows the
commands you expect. This setup does not send input.

## 10. What this machine could not verify

- No live MuMu session was opened while writing this document.
- `scrcpy` is not installed here, so its headless recording path has unit
  coverage and command construction, not a measured real capture.
- Real capture fps, inference ms and input ms were not measured; the bench
  produces them when run against a running instance.
- A window capture needs MuMu visible and uncovered. No window or screenshot
  was inspected here.
- `--check` and `--shadow` were not run against the emulator in this turn; the
  tests use stubs and saved frames. `vanta setup` was run without a device:
  it found the installed emulator adb copies, opened no window and saved no
  profile. The profile parser and path table are covered with a temporary
  filesystem and fake adb output.

Run `--check`, then `--shadow`, with the instance open. If `--check` fails,
the `hint` on the failed line is the next action.
