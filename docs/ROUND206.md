# Round 206: MuMu 12 rare resolutions, stale profile self-heal and full-AFK start

## What changed

- `vanta/core/profiles.py`: `resolution_problem` accepts a known measured
  frame or any plausible game frame: at least 640x360 with an aspect between
  1.5 and 2.4. `SUPPORTED_RESOLUTIONS` gains the real MuMu 12 window frames
  (1297x780, 1920x1120, 1600x928, 1280x748), the 540p frames (960x540,
  960x536) and the scaled scrcpy frames (720x404, 720x408). The refusal
  still says `not a supported viewport` and now names the rule.
- `vanta/core/profiles.py`: new `profile_matches` (same or swapped pair),
  `refresh_profile` (same serial, source, adb and pick point; new size, scale
  and optional live DPI/rotation), `profile_folder` and `profile_exists`.
  `profile_path` no longer creates the folder on a read.
- `vanta/core/live.py`: `screen_check` moves a stale saved profile to a
  plausible live size, saves it when the profile file exists, updates
  `tools.profile` and returns a warning `profile updated from AxB to WxH`.
  An implausible size is still a failure. `profile_check` treats a rotation
  as matching. `preflight` reads the live DPI and rotation only when a stale
  profile is about to move.
- `vanta/core/live.py`: `Adb.launch_game` starts Brawl Stars with the hidden
  `monkey` intent and waits for its pid, with a note every five seconds.
  `preflight(launch_game=True)` uses it when the game is closed; the armed
  full-auto route passes `launch_game=True`, `--check` stays read-only.
- `vanta/core/live.py`: `device_frame_size` turns the device size to the
  frame's orientation; `build_session` reads `wm size` once and gives
  `AdbDevice` the frame and device sizes. The geometry warning hint now says
  a scaled stream is fine and taps are scaled to the device.
- `vanta/core/input.py`: `AdbDevice` takes `frame_size` and `device_size`
  and scales every adb tap, swipe and hold from frame pixels to device
  pixels. The scrcpy control path keeps frame coordinates because the
  control server is built with the frame size and maps them itself.
- `vanta/core/doctor.py`: `inspect` passes the live DPI and rotation to
  `screen_check`, so a stale profile is healed with the live density.
- `tests/test_round206.py`: 25 checks. `tests/test_emulators.py` gains a
  rare-frame test and the stale-calibration test now checks the self-heal.
  `tests/test_geometry_gate.py` and `tests/test_round186.py` use a 4:3
  frame for the refusal case.
- Version 0.9.5 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, EMULATORS, CAPTURE, LIVESETUP, RESEARCH-0.9.5 and this file.

## Why

The owner's MuMu Player 12 moved to 1920x1080 while the saved profile was
1280x720, and `farm-c-stdout.log` shows the refusal: `live 1920x1080 differs
from calibration 720x1280 by more than 15%; rerun vanta setup`. The real
MuMu 12 window frames (1920x1120, 1297x780) and the scaled scrcpy stream
(720x404) were also refused as `not a supported viewport`. A full-AFK run
must accept the frame the emulator really draws, move a stale profile by
itself, scale taps from a scaled capture to the device, and open the game
when it is closed.

## Checks

- `python -m ruff check .` clean.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit` green.
- `tests.test_docs_numbers`, `tests.test_release_doc`, `tests.test_i18n`,
  `tests.test_brand` and `tests.test_round198` green.
