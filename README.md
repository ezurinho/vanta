# VANTA

![The VANTA dashboard](docs/dashboard.png)

**VANTA is a sandbox today.** It runs a synthetic match; nothing reaches Brawl
Stars. The capture, detector and ADB pieces are in the tree, but this build
does not wire them into a live runner. The start screen says so before the
button.

The project is built toward an open Brawl Stars bot: screen capture, a detector,
a playstyle file and ADB input. No memory reading, no client patching, no game
files touched. Today only the sandbox path runs.

## Install (Windows)

1. Build **`dist/VANTA.exe`** with `python scripts/build_exe.py` (PyInstaller).
2. Run it. No installer, no Python, nothing to configure first.

Windows SmartScreen warns about unsigned programs: choose **More info → Run
anyway**. The binary is built from this repository by `scripts/build_exe.py`.

The window opens on **Home** (Inicio in Spanish): the name, the mode and one
button. Press **Start** and the engine plays a synthetic match; the button never
opens Brawl Stars, and the line under it says **SANDBOX**. The arrows around the
mode name switch it, and **Advanced settings** opens the dashboard for
everything else.

The rail is one menu with one break in it: **Home, Dashboard, Modes, Brawlers,
Playstyles** are the match, and below the rule **History, Profile, Logs,
Settings** are what it left behind. The shell speaks Spanish, English and
Portuguese; Settings has an ES/EN/PT strip and applying a language restarts
VANTA. The technical pages stay in English.

| Page | What it is |
|---|---|
| Home | The whole app in one screen: mode, state and one button |
| Dashboard | Session, live field, situation and the queue |
| Modes | 20 modes as data; selecting one changes the brain's win condition |
| Brawlers | Auto pick for the mode, why it won and the 36-brawler roster |
| Playstyles | The `.pyla` files, with one active and sandboxed |
| History | Every recorded session, read back from disk |
| Profile | The coach: sessions, wins, win rate, recent form and what each brawler learned |
| Logs | What the engine says while it runs |
| Settings | Recording, auto next, engine status, data folders |

`Ctrl K` opens the command palette (pages, start/stop, every mode by name).
**Pause** holds the world and the match clock without ending the session;
**Stop** finishes it and lets the coach record the result.

A match ends on its own at the mode's win condition or the clock. With **Auto
next** on (Settings, on by default and saved) the next sandbox match starts
1.6 s after a result; the Stop button becomes Cancel during the wait. A 1-0
clock win is a win, a scoreless timeout is **open**, and an open session is
never counted as a loss.

For an unattended run, an engine exception is not a result: Auto next retries
it after 3 s, up to three consecutive failures, then stops instead of spinning.
A manual Stop never retries, and a completed match resets the failure count.
If the engine stops producing frames for 15 s, the session is marked **Stalled**
instead of pretending it is still running; Stop stays available and Start is
kept disabled so a second session cannot fight the same source.

## Auto pick

Every mode ranks the 36-brawler roster against what that win condition asks
for: tanks and mobility for Brawl Ball, range and burst for Bounty, sustain and
front line for Hot Zone. The pick is a dot product, so the card can show the
traits that won; it never scans a screen and every result is one of the 36, so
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
`ball_hawk.pyla`, Trio Showdown uses `trio_wraith_v4.pyla`, and every other mode
uses `universal.pyla`. A custom file outside the bundled folder is kept.

## Coach

The sandbox has a real win condition: the match ends when the bot scores twice,
breaks the safe, holds the zone or hits the mode's own condition, or when the
clock runs out. A decided match records a win or a loss; a clock timeout with no
lead is **open**; pressing **Stop** early is open too, never a fake loss.
**Profile** shows sessions, wins, goals, win rate, time played, the last 25
results as a form strip and the brawlers that win most.

The coach nudges the auto pick. Once a brawler has at least two finished
matches, its win rate is compared with the mode's and earns a small ranking
edge (capped at +6%); before that it uses goals per session from at least two
sessions of 15 seconds or more. The edge can only break a close call and never
changes the match percentage on the card. A pin still wins. Sessions under
three seconds of **active** play are ignored, and a paused session does not add
wall-clock time.

The same edge tunes the playstyle's `aggression` by up to ±8%: a brawler that
wins in a mode gets a little more reach, one that loses engages closer. No data
leaves the default alone, and the change is logged at the start of the session.

## What came from other bots

The useful stats from VvokAI are rebuilt locally: the current brawler, session
goals and clock, Pause, wins and win rate, recent form, a per-brawler coach, the
risk it tunes and automatic next matches. VANTA loads the Pyla playstyle
format. It has no account, trophy queue, memory reader or real lobby: the same
ideas run against the sandbox, and the app never claims a real match result.

## Data

Everything lives under `%LOCALAPPDATA%\Vanta`:

- `settings.json` — selected mode, playstyle, language, recording, auto next,
  auto pick and pin.
- `learning.json` — per-mode session, goal and win/loss record used by the
  Profile page and the coach's edge.
- `logs\` — one JSONL file per session, every third frame.
- `playstyles\` — drop your own `.pyla` here and press **Reload**.

## From source

```bash
python -m vanta.gui       # the dashboard
python -m vanta --selftest
python -m unittest discover -s tests
python scripts/build_exe.py      # dist/VANTA.exe
```

Twenty modes are data, not twenty files: one brain reads the mode's win
condition and weights. Playstyles use the Pyla format, so `ball_hawk.pyla` runs
unchanged. Details in `docs/FEATURES.md`.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

MIT
