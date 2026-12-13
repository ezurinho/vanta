# Troubleshooting

Run `python -m vanta.live --check` first. Each failed line prints a hint. The
same report is available as JSON with `--check --json`.

## The window does not open

**Symptom:** `VANTA.exe` starts and no window appears.

**Cause:** a startup import failed, or the packaged build cannot create a Tk
window on this display.

**What to do:**

1. Read `startup-error.log` in the app data folder. A native message box also
   shows the last line and the log path.
2. Run `VANTA.exe --ui-smoke` from a terminal. An exit code of 1 means Tk did
   not map the window.
3. Run `VANTA.exe --selftest --out ui-selftest.txt`; the report names the page
   that failed.
4. Send the log and the selftest report.

## ADB does not answer

**Symptom:** `--check` says `adb` or `device` failed; the device is offline or
no serial is found.

**Cause:** adb is not on `PATH`, the phone is not authorised, the emulator port
changed, or another adb server owns the connection.

**What to do:**

1. Run `adb devices`. If the phone shows `unauthorized`, unlock it and accept
   the USB debugging prompt.
2. Run `adb kill-server`, then `adb start-server`.
3. If adb is not installed, install Google Platform Tools. Point VANTA at it
   with `VANTA_ADB` when it is not on `PATH`.
4. For MuMu, check the instance's adb port in MuMuManager and pass
   `--serial` or set `VANTA_ADB_SERIAL`.
5. Run `--check` again. Do not arm while the device line is `FAIL`.

## MuMu does not appear

**Symptom:** `--check` cannot find the emulator, or `vanta setup` finds no
MuMu instance.

**Cause:** MuMuManager is installed elsewhere, the instance is not running, or
the manager answers on a different path or port.

**What to do:**

1. Start the MuMu instance and wait for Android to finish booting.
2. Confirm the manager path. The default is
   `C:\Program Files\Netease\MuMuPlayer\nx_main\MuMuManager.exe`; set
   `VANTA_MUMU_MANAGER` if it is different.
3. Run `MuMuManager info` and check the instance's `adb_host_ip` and
   `adb_port`.
4. Pass `--serial 127.0.0.1:<port>` or set `VANTA_ADB_SERIAL`.
5. If only window capture is needed, set `VANTA_WINDOW` to the window title
   VANTA should accept. The window must be visible and not covered.

## Capture is black

**Symptom:** `--shot` saves a black or empty frame; `--check` fails `capture`
or reports an implausible frame rate.

**Cause:** The emulator is drawing through a GPU surface that `mss` or the
window path cannot read, often with Vulkan. A covered or minimised window has
the same symptom.

**What to do:**

1. Bring the emulator window to the front and keep it uncovered.
2. In MuMu's graphics settings, switch the rendering mode from Vulkan to
   OpenGL if that option is available, then restart the emulator.
3. Test the capture with `python -m vanta.live --shot test-frame.png`.
4. Try `--source adb` as the slow fallback. A raw `adb exec-out screencap`
   bypasses the window compositor but usually runs below normal live frame
   rates.
5. If scrcpy is installed, try `--source scrcpy`; it captures a video stream
   without a visible window.

## Model is not found

**Symptom:** `--check` says `model` is a warning or failure; the live run
falls back to rule-based vision.

**Cause:** There is no `.onnx` in `models/`, `--model` points at a missing
file, or the model has no explicit class order.

**What to do:**

1. This is not fatal: the default route uses bars and scene rules and needs no
   model.
2. To use one, put a `.onnx` in `models/` or pass `--model PATH`. You can also
   set `VANTA_MODEL`.
3. Pass the export order with `--model-classes`, a `classes.json` beside the
   model, or `VANTA_MODEL_CLASSES`. The order is required because public
   exports disagree.
4. VANTA ships no weights and does not grant a licence for a third-party
   model. Use only weights you have the right to use.

## Game is not detected

**Symptom:** `--check` passes the device but fails `game`; the live run waits
for a player bar that never appears.

**Cause:** Brawl Stars is not open, is on a different Android profile, or the
ADB shell cannot see its process.

**What to do:**

1. Open Brawl Stars on the captured device and wait for the lobby.
2. Run `adb shell pidof com.supercell.brawlstars`. If it prints nothing, the
   game is not running in that instance.
3. Run `--check` again. Start a match only after the device and capture lines
   pass.
4. A lobby has no player health bar, so a normal live preflight still says
   `NOT READY` until a match starts. `--live --arm` with full auto can start
   from the lobby, but the screen calibration is still your responsibility.

## The bot gets stuck

**Symptom:** The brawler stops moving, the state stays in one place, or the
full-auto log repeats an action without a result.

**Cause:** A menu animation, an unexpected dialog, an uncalibrated button or a
lost capture can leave the state without a transition.

**What to do:**

1. Stop cleanly with Ctrl+C or
   `echo stop > %TEMP%\vanta.stop`. The session writes its stop reason and
   exits after the current frame.
2. Read `logs/fullauto.jsonl`. The last `screen` event shows what the detector
   saw; the last `action` event shows whether the tap was accepted.
3. Capture the screen with `python -m vanta.live --shot stuck.png` and check
   the detected screen and menu points. Do not widen thresholds blindly.
4. Rehearse with `python -m vanta.live --shadow --full-auto` before arming.
5. If a second live session is refused, check the `session.lock` in the app
   data folder. Wait for the other process to stop; do not delete the lock
   while a session is running.
6. The cycle stops after its recovery budget instead of looping forever. The
   stop reason names the state and the limit.

The state table, recovery limits and calibration steps are in
[`FULLAUTO.md`](FULLAUTO.md).
