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

The engine files live under `vanta/core/`; the window's files, `portraits.py`
included, live under `vanta/ui/`. The names below are basenames.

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
- `sandbox.py` — checks the source before compiling it (`check_source`: no
  imports, no private/dunder attributes, no `while` without a break, no
  oversized constant expression, none of the names that reach them) and runs
  it with a whitelisted builtin set and a per-frame line/time budget
  (`run_with_budget`), validating `movement` (finite, clamped, two numbers).
  The harness (`check_env`, `fuzz_env`, `replay_logs`) and
  `scripts/pyla_lint.py` run the same check before compiling a playstyle.
- `pyla.py` — the strict playstyle document layer: one-line JSON header,
  canonical writer, discovery by id, duplicate detection and the `parameters`
  object that carries `aggression`, the three health fractions (`withdraw_hp`,
  `gadget_hp`, `super_hp`) and the dodge thresholds into `session`.
  `describe_file` returns those declared values, or the validation error, for
  the Debug page without executing the body. Legacy files without a `schema`
  marker still load; a marked file rejects an unknown field or version before
  the bot is built. The console editor in `vanta/pyla.py` uses the same
  functions, so a GUI only has to paint them.
- `humanize.py` — reaction delay, tremor, curved swipes.
- `vision.py` — detection dataclass, class-wise NMS, YOLO decoder, world
  assembly.
- `vision_pipeline.py` — the typed boundary: every class from the seven-name
  live contract in a normalized box, with confidence and centre. A missing
  model is an empty model list plus `VisionResult.model_status = "missing"`,
  never a fabricated body. `PipelineDetector` turns the same result back into
  pixels for the existing world assembler and preserves the bar's measured
  `fill`.
- `classical.py` — a provisional, model-free HSV fallback for projectiles and
  the ball. It is deliberately narrow: a palette in
  `assets/projectiles.toml`, a radius range, a circularity floor and a speed
  gate. It cannot name a brawler, a wall or a bush, and it is worse than the
  model by construction; it only exists so the live route can dodge before
  weights are available.
- `projectiles.py` — current-mode projectile tracks and predictions. It
  associates detections by distance and heading, keeps a duplicate frame from
  creating a second shell, expires a track after `max_track_ms`, and reflects
  predictions off normalized walls. Thresholds come from
  `assets/projectiles.toml`.
- `dodge.py` — the pure dodge decision. It takes the player point, predicted
  shells and known walls, samples directions at one body step, rejects a
  direction on any shell's line, and returns a unit vector. `None` means no
  threat; `(0.0, 0.0)` means every sampled exit is blocked or the shell is
  already inside the reaction window. The default `universal.pyla` uses
  `dodge_vector` first and keeps the old pixel `dodge_point` as its fallback
  for engines that do not expose the normalized name.
- `dodge_report.py` — the measurement around the pure decision: one event per
  predicted shell that can reach the body, its source frame, decision latency,
  chosen direction, whether the joystick carried it, the HP-drop outcome and a
  closed failure reason. It owns the local session summary and the optional
  JSON report; it has no capture, input or network path.
- `dodge_replay.py` — the model-free offline dodge route. A JSON/JSONL frame
  trace feeds the real tracker and decision, prints each new threat's decision
  and closes the same report. The image route stays `--replay`, which runs the
  detector over one frame, a sorted frame directory or an animated WebP
  instead of reading trace coordinates.
- `track.py` — the dark track behind a health bar as one rule: the three
  thresholds, `track_like` and `close_to`, shared by the HUD's pixel walk and
  the scan's numpy rows. It used to be two copies that could drift apart.
- `screenvision.py` — a model-free detector for the live route: the three
  health-bar colours (green player, cyan teammate, red enemy), bar identity
  across frames, and the body under each bar. Runs are found for the whole
  frame at once and the open groups are bucketed by their left edge: an
  interleaved A/B measured the scan 7-28% cheaper than the code before it,
  and it now measures 19.7 ms (~50 fps) for a 1080p frame on this machine.
  The live route tries headless scrcpy, then the window, then raw adb. A
  growing scrcpy recording is replayed from its start by OpenCV at EOF, so
  its decode rate (30-60 fps) is not a fresh-frame rate; `AdbParallelSource`
  runs two raw `screencap` transfers and keeps the newest frame, measured
  10.8 fps at 720x1280 with 1.5% duplicates. That is the measured capture
  ceiling here; the full detection cycle is slower (see `docs/LIVE.md`).
- `live.py` — the real route: headless scrcpy, window, adb image capture,
  MuMu port discovery, preflight with a hint per failure, the touch layout,
  the input allow-list and the session watchdog. Shadow is the default;
  `--live` needs `--arm`.
- `adbports.py` — the documented MuMu, BlueStacks and LDPlayer port lists,
  shared by the live probe and setup. A list is searched, never assumed.
- `profiles.py` — one local JSON per adb serial: resolution, dpi, rotation and
  the pixel-to-0..1 scale. `vanta setup` writes it; `--check` reads it.
- `setup.py` — `vanta setup`: tries MuMu, BlueStacks, LDPlayer and USB, reads
  the emulator's own adb and config port when possible, and saves the first
  serial that answers. No emulator is started and no window is opened.
- `livebench.py` — offscreen `--bench`: capture fps, inference ms and one
  harmless adb echo round trip, as one JSON object. No brain and no touch.
- `report.py` — the words every command prints: one banner (`VANTA <version> ·
  section`), one stage spelling (`MATCH` from `Stage.MATCH`), and a device
  summary rendered as a line instead of a dictionary. Both entry points and
  the live preflight read the same helpers.
- `portraits.py` — the brawler faces as pre-scaled PNGs read by Tk itself, so
  the packaged app never needs Pillow.
- `input.py` — ADB channel: one persistent shell, coalesced joystick, ordered taps and aims, latency stats, a watchdog for a shell that stops echoing and a bounded reopen after it dies.
- `modes.py` — a mode is data: objective, win condition, weights, and the
  objective tracker the brain reads.
- `hud.py` — pixel readers for health, ammo, super charge, clock and enemy
  bars. `None` over a guess, enemy bars are tracked by position, and a field
  that goes unreadable is held for up to 12 frames with `Hud.stale` saying so.
  `HudLayout.from_dict` validates a calibration file (frame, three ammo boxes,
  super box or point+radius, clock box); the super point+radius uses square
  pixels on 16:9 frames and clamps to the frame.
- `threats.py` — shells in the air: velocity from two frames, closest
  approach, a dodge that clears every incoming shell (not only the nearest),
  and the enemy's firing cadence and per-body reload.
- `actions.py` — attack/super pacing on an injectable clock; a playstyle
  cannot spam the device.
- `stage.py` — lobby / match / result state machine; the playstyle only runs
  in MATCH.
- `logger.py` — JSONL match log: frame, health, ammo, ball, enemies, stage.
- `history.py` — the History cache: newest-first session rows and disk totals.
  `history_files.py` lists the log folder and `history_rows.py` builds one row,
  so the scan, the cache and the row shape stay separate. `history_week.py`
  holds the week cards, including `trophy_brawler_rows` for the net trophies
  and matches of each brawler.
- `runner.py` also carries `decision_snapshot(bot)`: the combat answer the
  playstyle saw on the last frame (chosen target with its distance in tiles and
  health, the super gate with its chance and reason, the shells in the air and
  the bodies reloading), read back from `PlaystyleAPI.last_view` instead of
  asking the policy a second time. The frame message carries it as `decision`.
- `records.py` — all-time personal records over the decided matches in
  the indexed logs (longest session, fastest win, most matches in a day, best
  win-rate day with at least three decided matches, most kills and most
  damage). A draw, a failed run, a zero-second clock and a damaged row are
  skipped; an empty history yields `None`, never a zero. `history_week.week_records`
  feeds it the same cached rows the other History cards read.
- `learning.py` — the coach: per-mode, per-brawler sessions and results, an
  edge shrunk by its sample and decayed by age, and the evidence line the
  Brawlers card prints.
- `sim.py` — a synthetic match and the HUD it renders, so the app, the bench
  and the selftest exercise the real reader and brain without a device. Shots
  on both sides are bodies in flight: spawned at a brawler, they only damage
  what they reach, so the aim is scored instead of a wide cone. Enemies close
  to a standoff, fire at the nearest friendly body and leash back to their
  base; a friendly brawler holds the point and shoots back, because one player
  against two enemies is a war of attrition and the modes are 3v3. Enemies
  lead their shots at the body's walk (`LEAD_SHARE` 0.75 of a perfect
  prediction), so a straight line is no longer a free dodge and the bench
  measures survival instead of assuming it.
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
- `launcher.py` / `run_launcher.py` — the stable entry that owns a swap. It
  repairs a half-applied install from the verified payload, starts `VANTA.exe`
  and waits, then applies an approved update with retries and restores the
  previous exe if the new one does not verify. The root `VANTA-Launcher.exe` is
  never replaced by an update; a second copy under `launcher/` only restores it
  when it is missing. A healthy install is not written. One launcher owns an
  install at a time: a second start exits without a window, and a lock left by
  a dead process is taken over on the next start.
- `runner.py` — the session worker: builds one pipeline, steps it, writes the
  log and emits frames plus one terminal summary. No Tk import, so it can run
  headless. The app discards messages whose session number is old. `_summary()`
  is the one place a terminal record is shaped, and it enforces the invariant
  every consumer relies on: a session that failed is `open`, never `won` and
  never `ended`, even when the detector had already decided the match.
- `vanta/ui/app.py` — the tkinter app: the `App` (the window, the state,
  the page tick, `_status` and `_stalled`, and the handles `build_shell`
  returns), the selftest that builds the widgets in a withdrawn window and
  plays one session, and the CLI helpers (`run_ui`, `selftest_ui`).
  `vanta/ui/__init__.py` re-exports those entry points and the page classes,
  so `from vanta import ui` keeps its public surface. The app is the one
  thing that owns a window.
  `_status(text, tone)` paints the pill, the rail label and the rail dot from a
  single call, so one state cannot show two colours; `_stalled()` is the only
  place that decides a stall: a live thread that stopped sending frames. A tab
  press glides the new page in from the side the tab moved towards, so the
  motion agrees with the rail's order instead of ignoring it; re-clicking the
  tab you are on refreshes it without moving it.
- `ui_session.py` — the session loop: `SessionController.start` (a playstyle
  that will not load, a missing capture backend or a thread that will not spawn
  is a named *Failed* state with its log line, not an exception raised into
  the Tk callback with the window still green), stop, the retry timer, the
  watchdog and the auto-next timer. The window keeps the session's number, its
  runner and the frames, so a page still reads `app.runner` and nothing else
  has to know this class exists.
- `ui_selftest.py` — the UI's own smoke test: a `Report` (its lines, its
  claims and its verdict) and one section per area (the pages, the grid, the
  queue, the palette, the session, the field, the view, the stop, the data
  pages and the idle shell). It builds the real shell and runs a real
  session, so it is what runs when nobody can open a window.
- `ui_tokens.py` — the numbers the widgets share: the sizes (the rail gutter,
  the bars, the hero stage), the tones, the timing constants, the neutral
  greeting and the formatters, so a height cannot drift between two widgets.
- `ui_widgets.py` — the cards, the rows (also, compact, the Home rail's five
  mode cards) and the pitch: every reading the app draws. `ReadingRow` is the
  one name-and-reading line the Debug cards and the engine card share, so a
  report is a join over those pairs and not a walk over the widget tree. The live pulse only re-tints the chip's own dot
  (`Pill.set_dot_tone`), in the chip's own colour, so a paused session never
  breathes green. The situation chip is tinted by stage (`STAGE_TONE`), so on
  the dashboard green means a live match and nothing else: a lobby or a
  decided match cannot borrow the colour.
- `ui_shell.py` — the frame around every page: `build_shell` builds the rail,
  the header and the page host once and hands the app its handle on each piece
  (`Shell`); the page header, the empty state, the link row, the command pill,
  the command palette and the rule under the title live here. `PageHeader`
  also owns the body's first line (`BODY_TOP` and `body_grid`);
  `ui_section.card_title` is the one heading every card uses.
- `ui_jobs.py` — one background lane per page (`PageJobs`): a slow folder or
  engine read, one answer at a time, applied on Tk's thread, cancelled when its
  page hides or dies, and a newer submit invalidates an older answer. The page
  keeps painting; History, Playstyles, Settings' engine probe and the Debug
  page's probe use it.
- `ui_engine.py` — the four engine rows one card owns (`EngineCard`):
  the MuMu-manager probe, its five-second guard, the re-cut of each state,
  the paint and the state the card is in, shared by the Settings and Debug
  pages; each page owns the sentence it says about that state (a page that
  hid mid-probe asks again when it returns, instead of staying "asking").
- `ui_hero.py` — the home's lit stage: the backdrop, the mark with its
  glint and the wordmark, which `HeroStage` sizes to fit the stage at
  every display scale.
- `pages/` — the eleven pages, one module each (`home.py`, `dashboard.py`,
  `queue.py`, `playstyles.py`, `history.py`, `logs.py`, `brawlers.py`,
  `profile.py`, `settings.py`, `debug.py`, `updates.py`) plus `errors.py` for the failed-write
  sentence. `pages/__init__.py` owns `PAGE_CLASSES`, the one ordered registry
  the app builds from. A page reads the app's state and never starts a session
  of its own; a page's neighbours cannot reach into its widgets. `ui_pages.py`
  is the generated compatibility facade for callers outside the package, and
  `vanta/ui/app.py` imports `vanta.ui.pages` directly.
- `safefile.py` — crash-safe JSON files: `write_json` writes through a temp
  file and `os.replace` and keeps the previous good file as `.bak`;
  `read_json` returns `(data, status)` with `ok`, `missing`, `recovered` or
  `corrupt`, restores the `.bak` copy when the main file is damaged and keeps
  the broken bytes as `.corrupt`. Settings, learning and playstyle options
  use it and report a repair through `errors.load_notice`.
- `repo_agent.py` — the autonomous repo agent with no LLM: `observe()`,
  `decide()`, `act()`, `learn()`, `run_cycle()` and `status()`. It reads the
  repo's own checks (version files, docs index, README truth and flag
  coverage, commit trailers, agent ignore rules, installer runtime
  dependencies and runtime probe, release notes, README and release workflow assets, memory consistency, offline action pins, workflow hygiene,
  English copy, saved test cache, docs counts, dependencies, errors), reading
  each file once per cycle. It ranks safe actions with
  `base * (0.25 + 0.75 * effective_rate)`, where the rate blends the all-time
  Laplace rate (0.35), the newest eight outcomes (0.2), the exact context
  rate (0.15), a decayed context rate (0.15) and a time-decayed rate (0.15)
  that weigh each outcome `0.5 ** (whole_days / 7)`, minus a small
  `streak_penalty` for a live failure streak (cleared by a success); after four tries `choose_candidate()` scores close lower
  actions with a UCB bonus (`0.06 * base * sqrt(2 * ln(total + 2) / (tries + 1))`)
  and tries the best one, lowers the close ratio from 0.6 to 0.5 when the top
  kind trends down, and a blocked top action falls back to the available
  action with the best UCB score. It applies the best one and saves every
  outcome (per-kind and per-context wins, losses, tries, streaks, history) in
  `.agent/memory.json`. Two failures on the same `(kind, context)` block the
  action for a 7-day cooldown that doubles on failed retries up to 28 days,
  and a success clears it; compaction drops expired blocks. `agent_cli.py`
  wires `vanta agent run [--dry-run] [--json]`, `status [--json]` and
  `reset-memory`; `status` shows per-kind confidence, recent rate, decayed
  rate, trend, streak and UCB bonus, per-context confidence, decayed rate, streak penalty and best streak, and blocks
  ready to retry, and the Settings data card shows `ui_line()` in the theme
  accent color.
- `resources.py` — where bundled files live in development and inside the
  .exe, plus `farm_root()` (the app data folder when frozen, the checkout
  root in development) and `engine_status()` (what the app can actually reach: capture, adb,
  bars, models) and `list_playstyles()` (the `.pyla` files on disk), so the
  pages never own engine probes.
- `session.py` — one builder wiring playstyle, HUD reader, stage and bot for
  both the app and the bench.
- `loop.py` — the wiring; everything injectable, so it runs against a screen, a
  video or a simulator.
- `panic.py`, `limit.py`, `breaks.py`, `trophystop.py`, `schedule.py`,
  `playstyle_import.py`, `farmplan.py`, `plan_cli.py`, `performance.py`,
  `backup.py`, `backup_cli.py` — the session helpers:
  the global panic key (`RegisterHotKey` on a message-loop thread, stop file),
  the sitting time limit (off, 30, 60, 120, 240 minutes), the session breaks
  (off, 30, 45, 60, 90 minutes of play, then a ten-minute rest that starts
  again), the trophy stop (off, 10, 20, 30, 50 trophies lost in one sitting),
  the farm hours (off, 22-06, 23-07, 00-08, 01-09 local-time windows for the
  night daemon), the playstyle import (parse, free name, copy into the user
  folder), the farm plan (a brawler queue with a trophy, win-streak, wins or
  matches target each, plus its plain text form, sort, push all from the last
  grid read, plan progress, the ladder plan and `python -m vanta plan`,
  including `--push-all`, `--ladder` and `--target`), the capture profiles (balanced, low-end, quality and
  high-ips) the live route turns into stream flags, and the backup file
  (`python -m vanta backup`, one JSON file with the settings, the learning
  and the playstyle options).

## Quality gate

`python -m ruff check .` runs the rules declared once in `pyproject.toml`
(`E4`, `E7`, `E9`, `F`, `I`, `B`): import order, unused names, exception
chaining, mutable defaults and the bugbear checks. `tests/test_quality.py` runs
the same command inside the suite, so a change that breaks the gate fails the
tests on any machine with `ruff` installed (it skips otherwise, and the skip is
itself tested). `.github/workflows/quality.yml` runs the same `ruff` gate plus
`scripts/headless_suite.py` and the documentation checks on Windows and
Ubuntu. It does not build Tk windows and does not need an emulator, a phone or
a visible window. The full 3965-test suite remains a local/manual check.

Line coverage of `vanta/` measured with the full suite and `coverage.py` is
86% (the counts move with any edit, so the percentage is the durable number).
The headless CI does not set a coverage floor. The live route is the
largest remaining gap:
its `preflight()` is driven by injected fakes in the tests (offline device,
missing game, a capture that will not open, a burst that dies, no `wm size`,
both geometry warnings, a capture under 5 fps, an `echo` that does not answer,
a layout outside the frame, no bar, a reload, an unreadable bar and the one case
that arms), and `--shot` is run end to end on a saved frame, but the window and
adb sources themselves still need the emulator.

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
