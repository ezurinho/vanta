# Emulator and phone profiles

VANTA resolves the device, its viewport and its touch geometry without asking
for a resolution, a DPI or a port. The profiles are data in
[`config/emulators.toml`](../config/emulators.toml), and the same file is used
by `vanta setup`, `vanta doctor`, the live route and the installer copy.

Nothing in this flow starts an emulator, opens a window or sends a click.
`adb devices`, `wm size`, `wm density` and `dumpsys input` are read-only
commands. An armed live session is still the only path that sends a touch.

## Supported sources

| Source | How it is found | ADB | Window / capture |
|---|---|---|---|
| MuMu Player 12 | The adb and `MuMuManager` copies under `Program Files\Netease`, then connected serials, then `MuMuManager info`, then the documented ports | `nx_main\adb.exe`, or `VANTA_MUMU_ADB` | `Android Device` or `MuMu`; scrcpy is headless |
| BlueStacks 5 | `HD-Adb.exe` under `Program Files`, its `bluestacks.conf`, then `adb devices` | `HD-Adb.exe` | `BlueStacks App Player` or `BlueStacks` (window capture needs scrcpy or `--source window`) |
| LDPlayer 9 | `adb.exe` under the install root, its VM config, then the documented TCP/emulator serials | `LDPlayer9\adb.exe` | `LDPlayer` or `LDPlayer 9` (window capture needs scrcpy or `--source window`) |
| Android phone | `adb devices` on the system adb or `VANTA_ADB` | platform-tools | USB debugging; scrcpy |

The configured profiles are tried as one inventory, not as a first-wins loop.
The `generic` Android profile is the fallback for any online serial that does
not match a specific emulator, including a phone or an emulator on a custom
TCP port; it only uses what `adb devices` reports. A profile is a candidate,
never a promise: an online serial, `get-state` answering `device`, and a
readable `wm size` still decide.

## One command for the device

```bat
vanta setup
```

It builds one inventory with a single adb:

1. Chooses one adb: `VANTA_ADB`/the system adb first, then the emulator whose
   declared process is running, then the first installed emulator copy. Two
   adb builds of different versions restart each other's server on every
   query, which is slow and can drop a live session, so the others are reached
   with `adb connect` on their ports instead.
2. Classifies every online serial: an exact `emulator-*` name beats a shared
   TCP port, the adb copy that found it breaks a tie, then a running process,
   then a model hint, and finally an unrecognized serial gets the generic
   Android profile. A TCP phone on a custom port is kept as generic too.
3. For a profile with no matching online serial, reads its live port from
   `MuMuManager`, `bluestacks.conf` or the LDPlayer VM config, then probes its
   documented fallbacks with a TCP pre-check and `get-state`.
4. Saves every complete device, not only the first one. A partial device is
   reported and does not hide a complete one.

For every online device it reads:

- `ro.product.model` (and `ro.product.manufacturer` when model is empty);
- `wm size`, preferring an override over the physical value;
- `wm density`, preferring an override;
- the rotation from `dumpsys input`, then `settings get system user_rotation`;
- the serial and the TCP port when the serial is `host:port`.

The saved JSON profile is per serial under `%LOCALAPPDATA%\Vanta\profiles`, or
under `VANTA_PROFILE_DIR`. `vanta setup --profile-dir PATH` writes elsewhere.
A profile is only saved after resolution, DPI and rotation all answered; a
half-answered device is reported, not guessed.

MuMu's documented rules are only a search list:

| MuMu build | Candidate |
|---|---|
| Player 12, instance 0 | `16384` |
| Player 12, instance N | `16384 + 32 * N` |
| A busy port | the same base `+1` |
| Older builds | `7555` |

VANTA does not assume one of those ports. If a custom port is already listed
by `adb devices`, its serial is used directly.

## `vanta doctor`

```bat
vanta doctor
vanta doctor --lang en
vanta doctor --json
vanta doctor --serial 127.0.0.1:16416
```

The doctor is a report, not a capture or a launcher. It prints:

- the detected emulator or `sin detectar`;
- serial, live resolution, DPI and rotation;
- the adb path, scrcpy, ONNX Runtime, the model path, the loaded playstyle,
  the saved profile and the HUD layout check (`hud_layout`);
- each missing prerequisite and the next action, with exit code `5` when
  something essential is absent.

It never opens the Tk app, a capture window or Brawl Stars. `--json` has the
same facts (`schema`, `emulator`, `serial`, `resolution`, `dpi`, `rotation`,
`adb`, `scrcpy`, `onnxruntime`, `model`, `playstyle`, `ready`, `missing` and
the check list) for a script.

Without `--serial`, the doctor reports the newest saved profile. Use
`--serial` when a phone and an emulator are connected at the same time; it
reports that saved serial and its geometry, without changing the profiles.

`vanta doctor` checks the game process because it answers "what is missing to
play"; `vanta setup` and `vanta doctor` never start it. If only an emulator's
`adb.exe` is found, the label says `(solo adb)`: the installation is present,
not an online device.

The `screen` line is the same verdict as `vanta live --check`: an implausible
size fails in both. A live size that is plausible but more than 15 % away
from the saved profile is not a failure: the profile is moved to the live
size (with the live DPI and rotation when they were read), saved when the
profile file exists, and the line says `profile updated from AxB to WxH`. A
geometry taken from the saved profile because the device did not answer is a
warning marked `(saved profile, not read live)`, never `ok`.

## Supported viewports

A touch coordinate is a fraction of the **captured frame**. The live route
converts it with the frame's current width and height, so DPI only changes the
report and the HUD scale, not the fraction. A frame is accepted when it is a
known measured size or a plausible game frame: at least `640x360` with an
aspect between 1.5 and 2.4. The measured sizes are:

| Orientation | Sizes |
|---|---|
| Landscape / emulator | `1280x720`, `1297x752`, `1297x780`, `1280x748`, `1366x768`, `1600x900`, `1600x928`, `1920x1080`, `1920x1120`, `2560x1440`, `3840x2160`, `1024x768`, `1280x800`, `1920x1200`, `2400x1080`, `2340x1080`, `3200x1440`, `1600x720`, `2160x1080`, `2520x1080`, `3040x1440`, `2532x1170`, `2778x1284`, `960x540`, `960x536`, `720x404`, `720x408` |
| Portrait / phone | the same pairs swapped, plus `720x1600`, `1080x2160`, `1080x2520`, `1170x2532`, `1284x2778`, `1440x3040` |

MuMu Player 12 adds its own chrome to the window: a 1920x1080 display has a
1920x1120 window, a 1600x900 display a 1600x928 window and a 1280x720 display
a 1280x748 window. The default MuMu capture is 1297x780 (title bar included)
and the measured client area is 1297x752. A scaled scrcpy stream rounds to a
multiple of 8: 960x540 arrives as 960x536 and a 720-wide stream of a 720p
display arrives as 720x404 or 720x408. These are all accepted; a tiny
screencap, a 4:3 desktop or a strip is still refused.

`wm size` may report a portrait display while the game draws a landscape
frame; the captured frame is what the layout is checked against. A live frame
outside the rule is a **failure** in `--check`, not a warning: `vanta live`
will not arm against it, and the message lists the measured sizes and the
rule. An offline `--replay` or `--shadow` frame is not a live viewport and is
allowed to use a smaller saved image. A rotation (the swapped pair) is not
drift and does not rewrite the profile.

If the capture is scaled (a scrcpy `--max-size` stream or a resized window),
`AdbDevice` scales every adb tap, swipe and hold from frame pixels to device
pixels using the live `wm size`, turned to the frame's orientation. The
scrcpy control server keeps frame coordinates because it is built with the
frame size and maps them itself.

If the viewport changes during a session (a rotation or a resized emulator
window), the loop checks the frame size before the next decision. The joystick
origin, the attack/super/gadget targets and the `InputPolicy` classifier are
rebuilt for the new frame. An implausible new size stops the run with its
reason instead of tapping the old coordinates. The first frame only records
the size; `build_session` placed the initial targets from the same layout.

## Add a profile

Add a block to `config/emulators.toml`; do not edit `setup.py`.

```toml
[profiles.myemulator]
label = "My Emulator"
# Optional, for diagnostics and the doctor's label.
processes = ["MyPlayer.exe"]
windows = ["My Emulator"]
# Typical Windows install paths. ${ProgramFiles}, ${ProgramFiles(x86)},
# ${ProgramData}, ${SystemDrive} and ${LOCALAPPDATA} are expanded.
adb_paths = ["${ProgramFiles}/MyEmu/adb.exe"]
manager_paths = []
config_paths = []
# Search candidates; adb get-state still decides.
ports = [6000, 6001]
serials = ["emulator-6000"]
```

Keep a `[profiles.generic]` block with `usb = true`; the loader refuses a file
without one. The profile key must be lowercase letters, digits, `_` or `-`.
`ports` may instead use `port_base`, `port_step`, `port_instances` and
`port_offsets` for a rule like MuMu's. `legacy_ports` adds old fallbacks.

For a custom adb path without editing the file, set `VANTA_ADB`. For MuMu's
adb specifically, `VANTA_MUMU_ADB` wins. For a custom profile file, set
`VANTA_EMULATORS` or pass it to `emulators.load_profiles(path, env)` in tests.
The installer copies `config/` next to `vanta/`; the packaged build includes
the same directory. A source checkout already has it.

## What to do when the device is not detected

1. Run `adb devices` with the adb the emulator ships, not a different copy on
   `PATH`. The output must contain a line ending in `device`; `offline` and
   `unauthorized` are not ready.
2. For MuMu, open **Problem Diagnostics** and read the ADB port, or use the
   multi-instance **ADB** button. Then `adb connect 127.0.0.1:<port>`.
3. For BlueStacks, check `bst.instance.<name>.status.adb_port` in
   `%ProgramData%\BlueStacks_nxt\bluestacks.conf`.
4. For LDPlayer, check the VM's `adb_port`, or try its documented TCP port.
5. For a phone, enable USB debugging, accept the RSA prompt on the phone, and
   use a data cable. `adb devices` must say `device`.
6. Run `vanta setup` again, then `vanta doctor`. If `vanta doctor` names a
   missing resolution, DPI or rotation, the device answered only part of the
   ADB protocol; check `adb shell wm size` and `adb shell wm density` manually.
7. If no adb exists at all:

   ```bat
   winget install --id Google.PlatformTools -e
   ```

   Open a new terminal after installing, or set `VANTA_ADB` to the full
   `adb.exe` path.

If the emulator is running but the capture is black, the window is covered, or
Brawl Stars is not in the foreground, see
[`LIVESETUP.md`](LIVESETUP.md) and [`TROUBLESHOOTING.md`](TROUBLESHOOTING.md).
The doctor does not start the emulator or the game for you.

## Verification without a device

`tests/test_emulators.py` loads the real TOML, maps simulated `adb devices`
rows and `wm size`/`wm density`/`dumpsys input` output, checks the profile
selection and the unsupported-viewport refusal, rotates the frame mid-session,
and runs the doctor with no device. It uses no network, emulator, game or
window.
