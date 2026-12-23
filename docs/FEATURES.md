# Feature audit

What the paid client ships, what VANTA has today, and what the difference is
worth. "Today" means this commit, not the roadmap.

| Capability | Paid client | VANTA today | Notes |
|---|---|---|---|
| **Game modes** | Brawl Ball + Showdown only (its `playstyles/` folder: `shinys_ball_mode`, three `showdown_*`, a follower, two universals) | **20 modes as data**: Gem Grab, Brawl Ball, Heist, Bounty, Knockout, Hot Zone, Wipeout, Showdown (solo/duo/trio), Duels, Basket, Volley, Hold the Trophy, Spirit Wars, Robo Rumble, Boss Fight, Big Game, Takedown, 5v5 variant | Same brain, per-mode weights: data for all 20, **brains for the 4 playstyles** (`ball_hawk`, `trio_showdown_v4`, `universal`, `bush_camper`) and **4 bench modes** (Brawl Ball, Gem Grab, Heist, Hot Zone) |
| Mode layer | none | `mode`, `mode_objective`, `mode_weights`, `objective_point`, `objective_urgency` | A playstyle can read what mode it is in |
| Universal playstyle | `universal_smart_v5` (community) | `playstyles/universal.pyla` | Reads the mode layer, falls back to Brawl Ball without it |
| Loop state | one instance per session | one instance per session | Same rule now: the API was rebuilt per frame and every playstyle cooldown reset (fixed) |
| Action pacing | 0.5 s attack / 1.2 s ability | `ActionQueue`, same values, testable clock | A playstyle cannot spam the device |
| Match logs | JSONL | JSONL (`logger.py`), replayable | Frame, HP, ammo, ball, enemies, movement, stage |
| Home queue | brawler carousel at the foot of its Home | the five modes after the one now, as cards (map, name, the objective's bar); a press switches the mode | The band counts the queue and the rail says which modes |
| Home greeting | none | the part of the day, with no account name | The same words greet every user; the app never addresses the machine's owner |
| Debug page | detection overlay during a live match | the sandbox's own Debug page (runtime, engine, folders, the active playstyle's declared thresholds, the last frame, a copyable report) | No overlay and no client: it reads only what the app already knows, and needs no credentials |
| Lobby / result | menu automation | `stage.py` state machine + commands | Playstyle is gated to MATCH only |
| Playstyle format | `.pyla`, JSON header + Python | same | Existing playstyles run unchanged |
| Playstyle sandbox | exec with `__builtins__ = {}` | same, audited whitelist, source check in the harness, per-frame line/time budget | `bool` is missing there too; we match it on purpose |
| Brawl Ball API | `find_ball`, `ball_kick_point`, `is_in_brawlball_goal` | implemented | Kick point only exists while you actually hold the ball |
| Pathfinding | `move_towards`, `find_path` | A* over walls, body-radius inflation | No corner cutting |
| Screen capture | scrcpy / bettercam | `ScrcpySource` / `WindowSource` / `AdbSource` / `AdbParallelSource` | Headless scrcpy, then the window, then `screencap`; two parallel raw ADB grabs measure 10.8 fps at 720p and are the fresh-frame route |
| Touch input | ADB | one persistent shell; newest joystick direction wins, taps queue | Never spawns ADB per frame; latency measured; a silent shell is stopped and reopened with a budget |
| Detection models | ONNX entity + wall models | `OnnxDetector` + NMS + YOLO decoder | **Model files not included** |
| **Typed vision boundary** | detector classes leak pixel boxes | `VisionPipeline`: seven live classes, confidence, normalized box and centre, `model_status` when weights are absent | No model means an empty list and a stated reason, never an invented body |
| **Projectile fallback** | none before weights | provisional HSV projectiles and ball, TOML radius/colour/speed gates | Deliberately worse than the model; cannot name brawlers, walls or bushes |
| **Projectile tracker** | two-frame velocity only | distance + heading association, duplicate-frame hold, `max_track_ms` expiry, N-ms prediction with wall reflection | Thresholds live in `assets/projectiles.toml`; a prediction is not a physics engine |
| **Normalized dodge** | pixel helper only | pure `dodge_direction` over predicted shells, body radius and walls | `None` for no threat, `(0, 0)` when every sampled exit is blocked |
| Lobby automation | yes | partial | `stage.py` gates the playstyle to MATCH; no menu navigation |
| Match logging | yes | yes | `logger.py` writes JSONL per session, replayable |
| Web UI | yes | no | Roadmap |
| Auto update | yes | yes | Public GitHub release check, semver compare, SHA-256-verified zip, explicit notify/download policy, and application at the next start; a stable launcher owns the swap after the app closes, with retries and rollback, and repairs a half-applied install from the verified payload at startup; only program files are replaced |
| **Health in the API** | **no** | **yes** (`player_hp`) | The paid client detects bars but never passes them |
| **Ammo in the API** | **no** | **yes** (`ammo`) | Same |
| **Ball velocity** | inferred from frames only | exposed | Interception gets a better input |
| **Crossfire dodge** | perpendicular to the nearest shell | the worst shell decides; `dodge_vector` samples 16 directions at one body step, checks the whole step against walls, and keeps the legacy pixel helper as a fallback | Two crossing lines have no single perpendicular |
| **Measured dodge** | none | per-threat events with source frame, decision latency, direction, execution and HP outcome; success rate, p95 and classified failures; local `--dodge-report`; model-free `--dodge-replay` trace | `impact` is its own reason; a late dodge that got lucky still counts as failed |
| **Gadget** | never exposed to a playstyle | spent once below the withdraw threshold, re-armed by a heal | One charge, remembered per life |
| **Super threshold** | never exposed to a playstyle | `parameters.super_hp` holds the super above a declared health fraction and spends it at or below it | Omitted, the engine's hit-chance gate alone decides |
| **Weave angle** | never exposed to a playstyle | `parameters.strafe` (0.0..1.0 rad) sets the angle the fighting walk weaves off the straight line | 0 walks the line straight, omitted keeps the 0.45 rad the brain always used, and a garbage value falls back to 0.45 |
| **Hold line** | never exposed to a playstyle | `parameters.engage` (0.25..1.0) sets the share of the brawler's attack range the universal brain holds while it fights | 1.0 stands at the edge of the range, 0.5 half way in; omitted keeps the 0.85 line and the per-pressure share the brain always used, and a garbage or out-of-range value falls back to it |
| **Live bar identity** | — | `Bar.id`/`frames`, 3-frame hold, never across colours | A cyan teammate and a red enemy are separate bodies |
| **HUD hold** | — | 12 frames (~0.4 s) marked `Hud.stale`, then `None` | An effect over a bar is not a reload |
| **Live preflight** | — | every check carries a next step; input round-trip measured | `--check` names the knob, not just the failure |
| **Real match pixels** | — | two live Duo Showdown frames pinned in the tests | Green player, cyan teammate, pink band rejected, wounded bar at 77% |
| **Unattended loop** | none | named lobby, pick, match, result and requeue chain with one log line per change; shadow replay over saved frames (`docs/FARM_LOOP.md`) | Every stall has its own exit and retry limit; a spent limit stops with its case. Auto next has three saved flows: off, next match through the lobby (default), or rematch via `PLAY AGAIN` |
| **Combat brain** | dodge by a fixed vector | target ranked by range, health and threat; super gated on sampled hit chance; dodge keeps the target direction (`docs/COMBAT.md`) | Measured on 240 real match frames: 37 dodge decisions, 18 clear, 18 late, 1 blocked |
| **Coach confidence** | — | edge shrunk by sample, decayed by age, with its evidence on the card | Two lucky wins are not knowledge |
| **Field detail** | — | green player ring, red enemy numbers, blue super halo, ammo pips under the body | The rings are the HUD's numbers, drawn where the eye already is, in shades derived from the palette; the numbers stay legible and move clear of the bar at the arena's edge, unknown health or super draws no gauge (zero draws an empty one), a held reading is dashed, dimmed and named by the card beside it even at zero, and an enemy never wears the player's green; the mark key takes whichever side (below or beside) leaves the bigger arena for the card's shape |
| **Playstyle per match** | none | every stored session keeps the playstyle basename (cleaned, lowercase, saved across reloads and corrupt rows fall back safely); `recent_rows(mode, limit, decided_only)` returns the newest sessions and the coach Markdown report adds a **recent matches** table with when, mode, brawler, playstyle, result, goals and time | only sessions that the app actually recorded; ten newest rows, no invented values |
| **Mode pick and coach CLI** | none | `Learning.mode_rows()` and `coach.mode_brawler_report()` pick the best own brawler in one mode (two decided matches there, sample shown, `best in <mode>` line in the Profile coach note and a `## mode pick` section in the report); `python -m vanta coach [--mode ID]` prints the report on stdout and writes nothing | Only sessions this app recorded; the overall table pools every mode, this one reads one mode's own rows and an empty mode names the matches it still needs |
| **Coach focus and recent form** | none | `training_plan()` flags the lowest win-rate brawler with at least two decided matches and one loss, suggests the own-data playstyle pick, and shows `focus:` in Profile; `form_comparison()` compares the newest five decided matches against the previous five (`form:` line); the coach export writes `matches-*.csv` next to the Markdown report with when, mode, brawler, playstyle, result, goals and seconds | real recorded matches only; a brawler that only wins is never flagged and both blocks stay hidden below their sample minimum |
| **Weekly recap, mode breakdown and HTML coach report** | none | `weekly_recap()` splits dated saved matches into this week and the week before with an honest prior-sample guard; `mode_breakdown()` gives W-L, win rate, goals and time per mode; Profile shows `week:` and `modes:` lines; `coach_report_html()` and `export_coach_html()` write a self-contained dark HTML page beside the Markdown and CSV, and the Profile **html** button calls it | last 25 saved rows only; rows without a timestamp stay out; prior week needs a decided match; every cell is HTML-escaped and no script is included |
| **Tilt guard, best time and streaks** | none | `tilt_guard()` warns after three losses in a row at the newest end of decided matches; `best_time_report()` ranks four six-hour local bands (needs six dated decided matches and three in the band); `brawler_streaks()` tracks current/best win runs per brawler (top needs three decided and a three-win run); Profile shows `break:`, `best time:` and `streak:` lines and both reports add them | recorded matches only; undated rows stay out of time bands; open sessions never break a run; no band or streak is named below its sample minimum |
| **Draft co-pilot** | none | `vanta/core/draft.py` ranks the roster for the current mode and map from the picker fit, the coach edge, a local meta score and map picks; History adds a **draft co-pilot** card with three rows showing draft score, base fit, own W-L (two decided matches minimum), meta tier/score, map pick rank, counters, synergy and why; `draft-meta.json` in the logs folder is loaded with **load** and written as the current snapshot or an editable template with **meta**, and **map** cycles the mode maps | Local files and saved matches only; no network, no OCR; unknown ids/maps ignored, scores clamp 0..1, and without a snapshot the card says `local fit only` |
| **Diagnostics report file** | none | Debug **save** writes the same grouped report as `diagnostics-YYYYMMDD-HHMMSS.txt` under the logs folder; a failed write is a receipt, never a crash | The copy report and the file share one `report_lines()` builder, so the two can never drift |
| **Diagnostics bundle** | none | Debug **bundle** writes one `bundle-YYYYMMDD-HHMMSS.zip` under the logs folder holding `diagnostics.txt`, the console tail (`console.txt`) and `settings.json` (version, active playstyle, saved settings); a failed write is a receipt, never a crash | One archive to attach to a bug report instead of three pasted blocks; the console tail is bounded |
| **Close reason** | — | the live strip reads the child's own `reason` after victory, defeat, draw, ended or stopped | Known codes are translated (`tiempo agotado`, `salida manual`, `pantalla de resultado`); an unknown code is shown lowercased and short, never replaced by a guess |
| **Playstyle options** | options on the dashboard, saved per playstyle | `vanta/core/playstyle_options.py` keeps the values of the controls a `.pyla` header declares (toggle, number, select, text) in `playstyle-options.json` under the app data folder; the Playstyles page draws one row per control and saves each change; values are cleaned and clamped against the header, only changes from the default are stored, and live, sandbox and replay runs apply them | The header already declared the controls; a bench and a plain build stay on the declared defaults |
| **Per-brawler playstyle** | each brawler in the queue keeps its own playstyle | `brawler_playstyles` in settings maps a known brawler id to one plain `.pyla` file; the Brawlers page `playstyle:` button cycles `use global` and every file; full auto swaps the brain with `Bot.use_playstyle` when it picks a brawler and a single-brawler run starts with its own file | A missing or broken file falls back to the global playstyle; a wrong id or path is dropped on load |
| **Panic key** | none | `vanta/core/panic.py` registers one global hotkey (`Ctrl+Alt+S`) with Windows `RegisterHotKey` on a small message-loop thread; the callback writes `%TEMP%\vanta.stop` (the file the live engine already watches) and flags the window, whose tick stops the session on Tk's thread. Home's goal line shows the keycap beside the session limit | A key another app owns is logged and never stops the app from starting; the listener only runs on Windows and is started by a real launch, never by a test |
| **Session time limit** | none | `vanta/core/limit.py` holds the steps (off, 30, 60, 120, 240 minutes); Home's goal line has a `limit` button that cycles and saves `session_limit`; the session controller sets the deadline when a sitting starts, keeps it across auto-next matches and stops the sitting at the limit (`session limit reached · 60 min · session stopped`) | Off by default; a limit of zero, a damaged value or a sitting with nothing running never stops anything |
| **Playstyle import** | download and copy files by hand | `vanta/core/playstyle_import.py` checks a `.pyla` file with the engine's parser and copies it into the user playstyles folder under a free name (`demo-2.pyla` when taken, `universal-2.pyla` when it would shadow a bundled file); the Playstyles page header has an `import` button that opens the file dialog | A broken file or a used id is refused with the parser's own sentence; an import never overwrites a file |
| **Workspace modes** | none | the header `simple` | `advanced` switch (`T.Segmented`) saves `ui_mode` in settings; simple (default) keeps Home, Dashboard, Queue, Settings and Updates and hides the fine settings (record toggle, tilt guard, engine card, data folders, setup check on Updates); advanced opens every page and every row; a `more settings` card in simple names what advanced holds and switches in one click | The choice is saved and restored on the next start; switching to simple leaves an advanced-only page for Home |
| **Session breaks** | brawlfarm: sessions with breaks, on by default | `vanta/core/breaks.py` holds the steps (off, 30, 45, 60, 90 minutes) and a ten-minute rest; Settings (advanced) has a `session breaks` row that cycles and saves `break_every`; the session controller rests the chain at the interval, paints `on break` on the pill, rail, card and Home, keeps the sitting's limit deadline and starts again by itself when auto next is on | Off by default; a break with nothing running and no next match waiting never starts; Stop cancels a break |
| **Session limit deadline** | none | `_limit_stop` compares the sitting's deadline with the clock and keeps it while it is in the future; the limit check waits while a break is running | Before 0.9.4 the first poll after Start stopped the sitting at once |
| **Never-tap words** | brawlfarm: never taps ACCEPT, GET or Upgrade, EQUIP NOW, a shop buy, the pass VAULT or a gem price | `purchaseguard.NEVER_TAP` matches ACCEPT, EQUIP NOW, UPGRADE, BUY, VAULT, GET and a gem price on a suspect frame; a never-tap word cancels the touch, and a vault or a gem price also stops the app like a pay sheet | Only on frames that already look like a modal, a pass sheet or a green control; a plain lobby frame pays no OCR |
| **Farm plan queue** | PylaAI and borabrawl: farm plan queue with a trophy target per brawler | `vanta/core/farmplan.py` holds the targets (off, 100, 250, 500, 750, 1000) and the plan; the Brawlers page `plan` button cycles the picked brawler's target and saves `farm_plan`; `live_command` passes `--brawlers` and `--brawler-targets`; `FarmCycle` skips a brawler whose known grid trophies reached its target and stops without a retry when every target is done | A brawler with no known trophy count is never skipped; the picked brawler now reaches full auto |
| **Rare MuMu 12 viewports** | MuMu 12 adds window chrome and scrcpy scales the stream | `profiles.resolution_problem` accepts a known measured frame or any game frame at least 640x360 with an aspect between 1.5 and 2.4; the table gains 1297x780, 1920x1120, 1600x928, 1280x748, 960x540, 960x536, 720x404 and 720x408 | A tiny frame, a 4:3 desktop or a strip is still refused with the rule in the message |
| **Stale profile self-heal** | none: a resolution change refused until `vanta setup` | `screen_check` moves a stale saved profile to a plausible live size (with the live DPI and rotation), saves it when the profile file exists and says `profile updated from AxB to WxH`; a rotation is not drift | An implausible live size is still a failure; a profile with no file is moved in memory only |
| **Scaled taps** | none: a scaled capture tapped frame pixels on the device | `AdbDevice` takes the frame size and the live device size and scales every adb tap, swipe and hold from frame pixels to device pixels; the scrcpy control server keeps frame coordinates and maps them itself | The device size is read from `wm size` once and turned to the frame's orientation |
| **Full-auto game launch** | PylaAI and borabrawl relaunch a closed game | `Adb.launch_game` starts Brawl Stars with the hidden `monkey` intent and waits for its pid; an armed full-auto run passes `launch_game=True` to `preflight`, while `--check` stays read-only | A note every five seconds keeps the window's stall watchdog calm during a slow boot |
| **Connection dialogs** | borabrawl and PylaAI read Connection lost / Try again and session conflict / Reload | `ScreenVision` names a dark panel with a wide bright bottom button as `disconnect` with `dialog_kind: connection` and returns the measured button centre; `FarmCycle` retries it with a 2-15 s backoff before one restart and keeps a separate budget (8 taps, 3 restarts) so a wireless drop does not spend the Idle Disconnect budget | A thin progress bar or a blank dark menu is not a button; the Idle Disconnect keeps its RELOAD label |
| **Night farm plan** | PylaAI and brawlfarm run the saved queue | `scripts/farm_daemon.py` reads the saved settings and passes the farm plan as `--brawlers` and `--brawler-targets`, and the saved playstyle; with no plan it keeps `bull,brock` and `universal` | A damaged or empty plan falls back to the default pair |
| **Stuck-loop watchdog** | brawlindustry: heartbeat watchdog exits after 120 s | the daemon passes `--ui-status` and watches that file; when it stops changing for 180 s (`VANTA_FARM_STALL`), the child is stopped (terminate, then kill) and restarted | A live match still writes one status line a second, so a quiet match is not a stall |
| **Foreground recovery** | PylaAI relaunches Brawl Stars when another app is in front | `ensure_game` reads the resumed activity and brings Brawl Stars back to the front when it is alive behind another app | A game already in front is left alone |
| **Offline test suite** | none public | 3505 tests: 3265 headless checks, the touched modules green in this pass; the 240 Tk-window checks were not opened for the zero-window rule; runs a real playstyle and three real captures | The point of this repo |
| **Lint gate** | — | `ruff` (`E4,E7,E9,F,I,B`) inside the suite | Imports, unused names, exception chaining and bugbear, in `pyproject.toml` |
| **Simulation harness** | no | yes (`--selftest`, `--bench-aim`) | Develop without the game; shots have real flight time, so the lead can be scored |

## The audit finding

The paid client does not play every mode. Its `playstyles/` folder ships one
Brawl Ball brain (`shinys_ball_mode`), three Showdown brains, a follower and two
universals; there is no Gem Grab, Heist, Bounty, Hot Zone or Knockout specialist.
That is the gap the mode layer closes: the mode is data, not a new file per map
rotation.

## What "twice as good" needs

1. Model files. Detection is the whole game: without boxes there is no world.
   YOLO weights for entities, walls, bushes and the ball, trained on frames
   captured from the same emulator resolution.
2. HP and ammo wired end to end (interface exists, model classes do not).
3. A Brawl Ball simulator so a playstyle can play thousands of matches a minute
   instead of one every three minutes.

Items 1 and 2 turn the two blind spots of the paid client into decisions. Item 3
is what actually makes a playstyle good: iteration speed.

## HUD reading

`hud.py` reads the numbers the paid client never gives a playstyle:

- **Health** from the bar above the player. No calibration: the bar's own dark
  track is the ruler, so a wounded bar's short fill is measured against the
  bar and not against itself, and a red (critical) bar reads as low instead
  of unknown. On a real frame a wounded player's 86 px fill on a 111 px track
  is 77%; the trophy counter printed over the bar is not read as health.
- **Ammo**, **super charge** and the **clock** from a HUD layout, one profile
  per resolution. The ammo pips under the bar share its width, so they are
  read next to the bar, not from a corner zone.
- Every reader returns `None` instead of guessing, so a playstyle never
  retreats at full health because a bar was misread.

The simulator renders its own HUD and the real reader parses it, so the app
exercises the same path a live frame takes.
