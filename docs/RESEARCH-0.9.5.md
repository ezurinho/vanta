# Research for round 0.9.5

Date: 2026-12-23. Scope: why MuMu Player 12 breaks a full-AFK run with a
"rare" resolution, and what the other Brawl Stars bots do when the emulator
or the game is not ready. Sources read: the MuMu Player help pages (screen
display issues, how to adjust the window size), the MuMuManager command line
docs (`layout_window`, `setting`, resolution presets), the mumu-mcp schema
and the `mumuplayer12newinstances` config dump, a Japanese MuMu window-size
guide, the `mumu-rs` docs (`render_wnd` vs `main_wnd`), the ClickZen emulator
binding guide, scrcpy issue #4629, PylaAI's `lobby_automation.py`, borabrawl's
README and `state_finder.py`, the brawlindustry README and the brawlfarm PyPI
page. Also read on this machine: MuMu's `customer_config.json`, the saved
VANTA profile and `logs/farm-c-stdout.log`.

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| MuMu 12 adds its own chrome to the window | The MuMuManager docs and the Japanese guide: the window height is larger than the chosen resolution because of the UI at the top and bottom (the guide measures 89 px; this machine's config has `window_landscape` 1920x1120 for a 1920x1080 display, 40 px of chrome). The default capture in `docs/calibration/mumu-default.webp` is 1297x780, not 1297x752. A fixed allow-list of viewports will always miss the next window size. |
| The framebuffer is landscape even when `wm size` is portrait | `dsh-mumuemulator-use`: `wm size` reports 900x1600 while screenshots come back 1600x900. `mumu-rs`: `render_wnd` is the pure Android picture (1280x720) while `main_wnd` includes the title bar. A rotation is the same screen, not a new calibration. |
| A scaled stream is still a valid frame | scrcpy `--max-size` scales the video and rounds to a multiple of 8: a 720-wide stream of a 720p display arrives as 720x404 or 720x408, and 960x540 arrives as 960x536. The layout is normalized, so the frame is usable; the taps must be scaled from frame pixels to device pixels. |
| A stale calibration is a self-heal, not a wall | The real log on this machine: `FAIL screen 1920x1080 -> live 1920x1080 differs from calibration 720x1280 by more than 15%; rerun vanta setup`, and the saved profile is still 1280x720 while MuMu is now 1920x1080. A full-AFK run must move the profile to the live size by itself. |
| A full-auto run should open the game | PylaAI and borabrawl: crash recovery relaunches Brawl Stars when it is closed or another app is in front. VANTA's farm daemon already did this, but the app's Start route refused to arm when the game was closed. |
| Idle disconnect needs confirmation | PylaAI waits for three checks in a row before tapping RELOAD and never taps the loading screen. VANTA already has `NodeHysteresis` and the `DISCONNECT` screen; this round keeps that rule. |
| A connection error has a retry button | borabrawl's `state_finder.py` reads the "Connection lost / Try again" panel and the session-conflict panel. VANTA has no fixture for those panels yet, so this round does not guess a tap point. |

## What we implemented

1. **Plausible viewports** (`vanta/core/profiles.py`): `resolution_problem`
   accepts a known measured frame or any game frame at least 640x360 with an
   aspect between 1.5 and 2.4. The table gains the real MuMu 12 window frames
   (1297x780, 1920x1120, 1600x928, 1280x748), the 540p frames (960x540,
   960x536) and the scaled scrcpy frames (720x404, 720x408). A tiny frame, a
   4:3 desktop or a strip is still refused, and the refusal names the rule.
2. **Stale profile self-heal** (`profiles.refresh_profile`,
   `profiles.profile_matches`, `live.screen_check`, `live.profile_check`,
   `doctor.inspect`): when the live `wm size` is plausible and more than 15 %
   away from the saved profile, the profile is moved to the live size (with
   the live DPI and rotation when they were read), saved when the profile
   file exists, and the `screen` line becomes a warning that says
   `profile updated from AxB to WxH`. A rotation (the swapped pair) is not
   drift and no longer warns in `profile_check`.
3. **Scaled taps** (`vanta/core/input.py`, `live.build_session`,
   `live.device_frame_size`): `AdbDevice` takes the frame size and the device
   size and scales every adb tap, swipe and hold from frame pixels to device
   pixels. The scrcpy control server keeps frame coordinates because it is
   built with the frame size and maps them itself. The device size is read
   from `wm size` once and turned to the frame's orientation.
4. **Auto-launch for full auto** (`live.Adb.launch_game`, `live.preflight`):
   an armed full-auto run with the game closed launches Brawl Stars through
   the same hidden `monkey` intent the bad-frame recovery uses and waits for
   its pid. `--check` stays read-only and never launches the game. A note
   line every five seconds keeps the window's stall watchdog calm during a
   slow boot.
5. **Tests** (`tests/test_round206.py`, 25 checks; updated
   `tests/test_emulators.py`, `tests/test_geometry_gate.py`,
   `tests/test_round186.py`): rare frames, refusal of tiny/absurd frames,
   profile refresh and save, rotation, preflight self-heal, auto-launch,
   scaled taps and the doctor path.
