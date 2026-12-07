# VANTA

![The VANTA home: the greeting, the floating mark, the mode switch, Start and the band](docs/home.webp)

| The 109 brawlers and their photos | The session, its real map, the live field and the queue |
| --- | --- |
| ![Every brawler on the roster with its photo and its edge](docs/brawlers.webp) | ![The dashboard: the session, the live field and the queue](docs/dashboard.webp) |

**The app plays the sandbox; the live route is a separate command.** The
window runs a synthetic match and says **SANDBOX** on its start screen.
`python -m vanta.live` is the real route: emulator or ADB capture, health-bar
detection, the scene reader (the floor, the walls, the bushes and the ball or
the gems the mode names, or `--mode auto` reads both), the same `.pyla`
playstyle, and ADB touch input —
shadow by default, real input only with `--arm`. See
[`docs/LIVE.md`](docs/LIVE.md). No memory reading, no client patching, no game
files touched.

The project is built toward an open Brawl Stars bot. The live route reads the
map from the pixels: 64 wall boxes and 83 bush boxes on the 1080p Duo Showdown
frame below, the player's green bar, the teammate's cyan bar and the HUD, with
no model to install. A safe and a zone are still invisible, and on a green
Brawl Ball pitch the colour rule cannot tell grass from bush, so it reports no
cover there rather than the whole field. No armed input has been sent to the
game yet. The safety model, the calibration and the limits are in
[`docs/LIVE.md`](docs/LIVE.md).

## Install (Windows)

1. Download **`VANTA.exe`** from the latest GitHub Release, or the zip if you
   want the checksum and notes together.
2. Run it. No installer, no Python, nothing to configure first. The binary
   needs Windows 10 or 11 x64.

Windows SmartScreen warns about unsigned programs: choose **More info → Run
anyway**. To build the same binary from source, run
`python scripts/build_exe.py` (PyInstaller); the release workflow does that
and checks the packaged `--version`.

### Upgrade and rollback

`VANTA.exe` is portable, so an upgrade is replacing the executable. Settings,
the learning file and recorded sessions live in `%LOCALAPPDATA%\Vanta` and
survive the replacement; the first run also copies an older app-data folder
there and leaves the original in place. Back up that folder before a large
jump. To roll back, keep the previous `VANTA.exe` or
download the previous release and run it; the data folder is shared. A file
written by a newer build may use a newer schema, so restore the backup if the
older build refuses it. The tag history and naming rule are in
[`docs/RELEASES.md`](docs/RELEASES.md).

### From a checkout, without knowing Python

You do not need to know what a virtual environment is. You do need Python
3.11 or 3.12 once; the installer checks for it and never installs it silently.
If it is missing, install the 64-bit build from
[python.org](https://www.python.org/downloads/windows/), tick **Add python.exe
to PATH**, open a new PowerShell and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The script creates `.venv` inside this folder, installs the `live` extras,
and finishes with the plain-text preflight. It does not open VANTA, MuMu,
Brawl Stars or a browser. A preflight that says `NO LISTO` is not an
installation failure: the `FALTA`/`FALLA` lines and their `->` hints say what
is missing. The install log is `install.log`.

Then let VANTA find the emulator or a USB phone without clicking anything:

```powershell
.\.venv\Scripts\python.exe -m vanta setup
.\.venv\Scripts\python.exe -m vanta.live --check --lang es
```

`vanta setup` tries MuMu, BlueStacks, LDPlayer and then an Android over USB.
It uses the `adb.exe` that the emulator ships, reads the live port from the
manager or config when possible, and probes the documented list only as a
fallback. It saves one profile per serial under
`%LOCALAPPDATA%\Vanta\profiles` (or `VANTA_PROFILE_DIR`). The profile records
the serial, resolution, dpi, rotation and the two scales from pixels to 0..1.
If no adb exists at all, it prints the exact install command:
`winget install --id Google.PlatformTools -e`.

The window opens on **Home** in English: a greeting for the hour and the
account, the mode, the one button, a band that says what it will play and,
under both, the brain's queue: the five modes after the one now, one press
away. Press **Start** and the engine plays a synthetic match; the button
never opens Brawl Stars, and the line under it says **SANDBOX**. **Pause**
holds the clock beside it, the arrows around the mode name switch it, and
**Advanced settings** opens the dashboard for everything else.

Alyp's remaining extras sit outside this sandbox: a live queue built from a
player tag and an API key, Discord and Telegram, and a portable data folder.
VANTA opens no game and no browser; its only network request is the optional
update check against the public GitHub release. Its Debug page is the
sandbox's own report: the runtime, the engine probe, the data folders and the
last frame, with a copyable report and no credentials.

The rail is one menu with one break in it: **Home, Dashboard, Modes, Brawlers,
Playstyles** are the match, and below the rule **History, Profile, Logs,
Settings, Debug, Updates** are what it left behind. The shell opens in **English**, and Settings
has an EN/ES/PT strip that restarts VANTA in the chosen language (Spanish keeps
`Inicio` and the Spanish names; English and Portuguese name every page the same
way). The Debug page's headings and sentences follow the same setting, down
to the copied report.

| Page | What it is |
|---|---|
| Home | A greeting, the mode, the one button, the band and the five modes after it |
| Dashboard | Session, live field, situation and the queue |
| Modes | 20 modes as data; selecting one changes the brain's win condition |
| Brawlers | Auto pick for the mode, why it fits and the 109-brawler roster |
| Playstyles | The `.pyla` files, with one active and sandboxed |
| History | Every recorded session, read back from disk |
| Profile | The coach: sessions, wins, win rate, recent form and what each brawler learned |
| Logs | What the engine says while it runs |
| Settings | Recording, auto next, engine status, data folders |
| Debug | The runtime, the engine probe, the data folders and the last frame, with a copyable report |
| Updates | Installed and latest version, release date, changelog, update policy and the verified download; the repository is `update_repo` in `settings.json` or `VANTA_UPDATE_REPO` |

`Ctrl K` opens the command palette (pages, start/stop, every mode by name;
Up/Down or Page Up/Page Down walks the whole list, Ctrl Home/Ctrl End reaches
either end, Enter to run, Esc to close). `Ctrl 1`–`Ctrl 9`, and `Ctrl 0` for
the tenth page, jump straight to a page in rail order, without the palette.
Every control is reachable with Tab and activated with Space or Enter, with a
visible focus ring. **Pause** holds the world and the match clock without
ending the session; **Stop**
finishes it and lets the coach record the result. An empty page says what
starts it instead of showing a blank panel.

A match ends on its own at the mode's win condition or the clock. With **Auto
next** on (Settings, on by default and saved) the next sandbox match starts
1.6 s after a result; the Stop button becomes Cancel during the wait. A 1-0
clock win is a win, a scoreless timeout is **open**, and an open session is
never counted as a loss.

For an unattended run, an engine exception is not a result: Auto next retries
it after 3 s, up to three consecutive failures, then stops instead of spinning.
A manual Stop never retries, and a completed match resets the failure count.
If the engine stops producing frames for 15 s, the session is marked **Stalled**
instead of pretending it is still running. Python cannot safely join a blocked
capture, so Start and Pause stay disabled and **Close VANTA** becomes the
named action: closing is what releases the source, and it never starts a
second session beside it.

## Auto pick

Every mode ranks the 109-brawler roster against what that win condition asks
for: tanks and mobility for Brawl Ball, range and burst for Bounty, sustain and
front line for Hot Zone. The pick is a dot product, so the card can show the
traits that won; it never scans a screen and every result is one of the 109, so
it cannot stall on a missing card. A brawler outside the roster is never picked.

The percentage is a match, not a rank: it is the share of the mode's weighted
needs the brawler covers. Below 50% the card says **best available** instead of
pretending the roster has a perfect answer.

**Brawlers** shows the pick, its match for the mode and the next two options.
Tap any card to pin it for the current mode; changing mode clears the pin and
returns the choice to the new mode. Tap the same card again to clear it now.
Auto pick can be switched off with the switch on that page (a tap on a card
turns it back on); off plays Bull. The pick really changes the sandbox: the
session uses a kit for the brawler's reach, so a long-range pick engages from
further away.

A mode change also loads the playstyle that mode recommends: Brawl Ball uses
`ball_hawk.pyla`, Trio Showdown uses `trio_showdown_v4.pyla`, and every other mode
uses `universal.pyla`. A custom file outside the bundled folder is kept.

## The live route

`python -m vanta.live` is the separate command that plays the real game:
headless `scrcpy`, `mss` window capture or raw `screencap` as the last resort,
health-bar detection, the scene reader, the same playstyle, and ADB touches
behind a shadow/arm gate. It sees the three bar
colours (green player, cyan teammate, red enemy), keeps each bar's id across
frames, and holds a HUD field for 0.4 s through a flash instead of reading it
as zero. The scene reader turns the frame's dominant colour into the floor, the
greener cells into bushes, the cells brighter than the floor into walls, and
`--mode auto` (the default) resolves Brawl Ball or Gem Grab from the first
match frame, keeps the mode through a respawn, and falls back to fighting
otherwise; a result hides or freezes the match clock, so the next match
resolves its own mode. `--mode brawl_ball` or `--mode gem_grab` also looks
for that mode's objective;
the walls reach the playstyle, so `line_of_sight` and `walk_around` finally have
something to work with. Drop a YOLO `.onnx` in `models/` (or pass `--model`,
with `--model-classes` or a `classes.json` for its export order) and its boxes
are merged with the rules; none ships with the repository. The public
weights have conflicting or missing licences (PylaAI says CC BY-NC while its
exports say AGPL-3.0; AngelFire has no LICENSE), and VANTA is MIT. `--check` names
the failing stage and the next step, `--shadow` sends nothing, and `--live`
needs `--arm`. An armed run also enables the explicit lobby -> brawler ->
match -> result -> requeue cycle; `--full-auto` is the shadow rehearsal flag.
Its menu calibration, recovery limits and known gaps are in
[`docs/FULLAUTO.md`](docs/FULLAUTO.md). Details and the honest limits of
the match route are in [`docs/LIVE.md`](docs/LIVE.md).

## Coach

The sandbox has a real win condition: the match ends when the bot scores twice,
breaks the safe, holds the zone or hits the mode's own condition, or when the
clock runs out. A decided match records a win or a loss; a clock timeout with no
lead is **open**; pressing **Stop** early is open too, never a fake loss.
**Profile** shows sessions, wins, goals, win rate, time played, the last 25
results as a form strip and the brawlers that win most.

The coach nudges the auto pick. Its edge is the gap between a brawler's rate in
the mode and the mode's own rate, shrunk by the sample: two lucky matches earn
a tenth of the +6% cap, twenty earn all of it, and older results fade (half-life
about thirteen sessions). Before two finished matches it uses goals per session
from at least two sessions of 15 seconds or more. The edge can only break a
close call and never changes the match percentage on the card; the Brawlers
card says what it is built on ("3 of 4 recent · coach +4% on 4 finished"). A
pin still wins. Sessions under three seconds of **active** play are ignored, and
a paused session does not add wall-clock time.

The same edge tunes the playstyle's `aggression` by up to ±8%: a brawler that
wins in a mode gets a little more reach, one that loses engages closer. No data
leaves the default alone, and the change is logged at the start of the session.

## Real maps and practice

The sandbox is not one grey field: `vanta/core/mapdata.py` carries **128 real
maps** across 16 modes, their 31x31 grid, spawns, walls, bushes and goals,
with a render under `assets/maps/`. The Dashboard session card shows the map
and its art, and a match named a map plays on that geometry.

`--practice` trains on those maps, not on the generic field:

```bash
python -m vanta --practice --mode showdown_trio --matches 10 --brawler shelly
```

Every match picks a real map from the mode's own pool (or `--map` pins one),
plays the same `.pyla` playstyle with the selected kit, and records the result
in `learning.json`; `--no-record` is a dry run. The printed row names the map
it actually played, so a loss is a map and a brawler, not a blank score.

## What came from other bots

The useful stats from VvokAI are rebuilt locally: the current brawler, session
goals and clock, Pause, wins and win rate, recent form, a per-brawler coach, the
risk it tunes and automatic next matches. VANTA loads the Pyla playstyle
format. It has no account, trophy queue, memory reader or real lobby: the same
ideas run against the sandbox, and the app never claims a real match result.
The measured quality score, the method and the comparison against PylaAI and
the local VvokAI copy are in [`docs/QUALITY.md`](docs/QUALITY.md).

## Data

Everything lives under `%LOCALAPPDATA%\Vanta`:

- `settings.json` — selected mode, playstyle, language, recording, auto next,
  auto pick, pin, the update repository and mode, and the window's size and place.
- `learning.json` — per-mode session, goal and win/loss record used by the
  Profile page and the coach's edge.
- `logs\` — one JSONL file per session, every third frame.
- `profiles\` — one JSON per serial, written by `vanta setup`: resolution,
  dpi, rotation and the pixel-to-0..1 scale.
- `playstyles\` — drop your own `.pyla` here and press **Reload**.
- `updates\` — a verified update waiting for the next start; program files
  are copied outside this folder, and `settings.json`, `learning.json`,
  `logs\`, `profiles\` and `playstyles\` are never replaced by an update.
  A live or shadow session holds a `session.lock`, so the helper leaves the
  pending update staged instead of replacing files during a match.

## From source

The engine lives in `vanta/core/` and the Tk window in `vanta/ui/`.
`python -m vanta.gui`, `python -m vanta.live` and `python -m vanta` keep their
commands; the split is inside the package.

```bash
python -m vanta.gui       # the dashboard
python -m vanta --selftest
python -m vanta --update --check   # public GitHub release check; no download
# 0 up to date, 10 update available, 2 usage, 3 network, 4 release
python -m vanta --bench --brawler shelly   # the same bench on any kit
python -m vanta --practice --mode showdown_trio   # real maps, real kits
pip install -e ".[dev,test]"   # lint + the full suite (numpy, Pillow)
python -m unittest discover -s tests   # includes the lint gate
python -m ruff check .    # the gate on its own
python scripts/build_exe.py      # dist/VANTA.exe
python scripts/screenshots.py    # the three README screens
```

The full `discover` run also builds real Tk windows and lays them out at
1120x700: the last full windowed pass was all green (the headless suite, then
the window checks, every page's fit in both languages included). The current
tree has 1177 tests, including the page alignment contract and the headless
slice (961 tests). CI runs both as the gate, and
`docs/QUALITY.md` names the pages and how they fold. The windows settings test
now also walks the remembered place (including a negative x and a corrupt
file) without opening a Tk root.

Twenty modes are data, not twenty files: one brain reads the mode's win
condition and weights. Playstyles use the Pyla format, so `ball_hawk.pyla` runs
unchanged. Details in `docs/FEATURES.md`.

## Checks

`python scripts/headless_suite.py` is the headless slice; it still needs Tk
(`python3-tk` on Debian/Ubuntu). The full quality gate builds real Tk windows
and runs the whole suite on `windows-latest`, so Windows is the supported
gate platform.

## Limits

- Screen-only. It reads captures and sends ADB taps; it never reads memory,
  patches the client or touches game files.
- Live perception covers health bars, the floor, walls and bushes. Safes and
  zones are invisible, green Brawl Ball grass reads as no cover, and the live
  route has not been run armed against the game: `--arm` is untested here.
- The live calibration is MuMu at 1080p. `vanta setup` can find BlueStacks
  and LDPlayer and save their geometry, but their live capture is not tested.
- Windows 10/11 x64. The gate runs on Python 3.12; 3.10 and 3.11 are not in
  the CI matrix. 100% and 150% display scaling are tested; above 150% the Settings
  column and the live legend can clip at the 1120x700 minimum.
- The executable is unsigned, so SmartScreen may warn.
- No account, queue, lobby, cloud sync or telemetry. Sandbox matches are
  synthetic and are never a real game result.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

## Skills

The design and anti-slop skills this project was built with are a local
`SKILL.md` tree under `.codex/skills/`: `antislop` (the seven anti-slop
filters), `ui-ux-pro-max` and its six design skills, `design-taste-frontend`,
`impeccable` and `unslop`. They are development-time only, not app code, and
they are not tracked in the repository (48.5 MB of vendored text); recreate
them locally or copy them from another checkout when an agent needs them.

## Author

<img src="docs/author.png" width="96" height="96" alt="ezurinho (ezur)">

**ezurinho** (`ezur`) — the app, the engine, the live route and the docs. The
history, the credits and the pull requests carry this one name.

MIT
