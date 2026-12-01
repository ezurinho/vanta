# Architecture

```
screen ──► capture ──► detector ──► build_world ──► PlaystyleAPI ──► playstyle
                                                        │
                                                        ▼
                                              movement (joystick)
                                                        │
                                              humanize ──► ADB
```

## Modules

- `geometry.py` — rects, Liang-Barsky segment/rect tests, line of sight. No game
  knowledge.
- `tracking.py` — enemy identity across frames: `nearest` and `pair` match
  by position with one radius, because NMS reorders detections.
- `world.py` — one frame: player, enemies, teammates, walls, bushes, ball, plus
  the new health/ammo fields. Everything in pixels of the captured frame; the
  tile size scales with height.
- `nav.py` — wall raster with the body radius inflated, A* with no corner
  cutting, walk distance in tiles, collision check for a direction.
- `api.py` — the playstyle contract. Same names and units as the paid client
  (`get_brawler_range` answers tiles, `move_towards` answers joystick units),
  plus `find_path`, `player_hp`, `ammo`.
- `sandbox.py` — compiles and runs a playstyle with a whitelisted builtin set,
  validates `movement` (finite, clamped, two numbers).
- `humanize.py` — reaction delay, tremor, curved swipes.
- `vision.py` — detection dataclass, class-wise NMS, YOLO decoder, world
  assembly.
- `input.py` — ADB channel: one persistent shell, coalesced joystick, ordered taps and aims, latency stats.
- `modes.py` — a mode is data: objective, win condition, weights, and the
  objective tracker the brain reads.
- `hud.py` — pixel readers for health, ammo, super charge, clock and enemy
  bars. `None` over a guess, and enemy bars are tracked by position.
- `actions.py` — attack/super pacing on an injectable clock; a playstyle
  cannot spam the device.
- `stage.py` — lobby / match / result state machine; the playstyle only runs
  in MATCH.
- `logger.py` — JSONL match log: frame, health, ammo, ball, enemies, stage.
- `history.py` — the History index: newest-first session rows and disk totals,
  with a mtime+size cache so a night of logs is parsed once, not on every open.
- `sim.py` — a synthetic match and the HUD it renders, so the app, the bench
  and the selftest exercise the real reader and brain without a device. Shots
  on both sides are bodies in flight: spawned at a brawler, they only damage
  what they reach, so the aim is scored instead of a wide cone. Enemies close
  to a standoff, fire at the nearest friendly body and leash back to their
  base; a friendly brawler holds the point and shoots back, because one player
  against two enemies is a war of attrition and the modes are 3v3.
- `bench.py` — seeded runs per mode on simulated time; a seed plays the same
  on any machine. The match table reports `hit%`, damage dealt and taken;
  `--bench-aim` fires real projectiles at a crossing enemy and scores the
  lead against aiming at the body, per distance. `--solo` removes the ally
  from the same seed, so the row is the bot's own work and not the team's.
- `scripts/pyla_lint.py` — runs a real Pyla `.pyla` file against the installed
  `skeleton.py` API with realistic stubs (boxes to centres, pixels to ground
  tiles, a 1/60 s clock) over fixed scenarios: idle, one enemy near and far,
  two enemies, a clump, teammates, poison gas, a power cube at its feet, a cube
  inside the gas (walking left into it fails, the map centre is to the right),
  a gas cube next to a safe one (the safe one is up, so the nearest-cube pick
  fails), the native finder's own gas cube, and a cube whose mask answers
  `None` (the harvest must go on: fail open). It catches exceptions the game
  would swallow into a silent no-op, counts the attacks and supers each
  scenario fires and names the direction the last frame had to take.
- `scripts/pyla_api.py` — textbook-thin client for Pyla's local UI
  (127.0.0.1:5185): scrapes the `X-Pyla-UI-Token` meta tag, keeps the cookie
  jar, and refreshes the page on a 403 because Pyla mints a new token on every
  start. Only stdlib, so it runs with the interpreter the machine already has.
- `scripts/pyla_queue.py` — the farm queue built from the brawlers the account
  owns (`/api/player-info` lists them; the catalogue in `/api/bootstrap` has all
  109 and Pyla accepts any of them, owned or not, which stalls the run). Owned
  brawlers go closest-to-target first and the snapshot in `.pyla-queue.json` is
  what the guard replays. Rows ship with `automatically_pick: false`: with it on
  Pyla opens the brawler menu before every match, and after the game's menu
  changed that detector never saw it open. `--auto-pick` opts back in.
- `scripts/pyla_guard.py` — the overnight watchdog. It only restarts a run Pyla
  stopped with an error (a manual stop has no `last_error`), replays the queue
  snapshot and the playstyle first, restarts a run that has been alive with no
  frames for minutes, relaunches the app when it is gone, and caps itself at
  eight restarts an hour with a 150 s cooldown. The rules are pure functions and
  live in `tests/test_pyla_guard.py`.
- `runner.py` — the session worker: builds one pipeline, steps it, writes the
  log and emits frames plus one terminal summary. No Tk import, so it can run
  headless. The app discards messages whose session number is old. `_summary()`
  is the one place a terminal record is shaped, and it enforces the invariant
  every consumer relies on: a session that failed is `open`, never `won` and
  never `ended`, even when the detector had already decided the match.
- `ui.py` — the tkinter app: pitch canvas, pages and a selftest that builds the
  widgets in a withdrawn window, plays one session and checks the canvas items.
  `_status(text, tone)` paints the pill, the rail label and the rail dot from a
  single call, so one state cannot show two colours; the live pulse only
  re-tints the chip's own dot (`Pill.set_dot_tone`), in the chip's own colour,
  so a paused session never breathes green. The situation chip is tinted by
  stage (`STAGE_TONE`), so on the dashboard green means a live match and
  nothing else: a lobby or a decided match cannot borrow the colour.
  `_stalled()` is the only place that decides a stall: a live thread that
  stopped sending frames.
- `session.py` — one builder wiring playstyle, HUD reader, stage and bot for
  both the app and the bench.
- `loop.py` — the wiring; everything injectable, so it runs against a screen, a
  video or a simulator.

## Units

- Pixels: everything in `World`.
- Tiles: everything a playstyle asks for. `get_brawler_range` divides the config
  pixels by 60 (the authoring tile), never by the captured tile size.
- Joystick: -75..75, like the paid client.

## Design rules

1. The engine never trusts a playstyle: a broken frame returns `(0, 0)`.
2. The engine never trusts a detector: a missing box is a missing box, not a
   crash.
3. Anything that can be tested without a game is tested without a game.
