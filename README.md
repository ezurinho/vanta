# Wraith

![The Wraith dashboard](docs/dashboard.png)

**Wraith is a sandbox today.** It runs a synthetic match, so nothing reaches the
game until you add a detector model and a device; the app says so on the
dashboard.

Under the hood it is an open Brawl Stars bot: it reads the screen, decides in a
playstyle file and plays through ADB. No memory reading, no client patching, no
game files touched.

## Install (Windows)

1. Download **`Wraith.exe`** from the [latest release](https://github.com/ezurinho/wraith/releases/latest).
2. Run it. No installer, no Python, nothing to configure first.

Windows SmartScreen warns about unsigned programs: choose **More info → Run
anyway**. The binary is built from this repository by `scripts/build_exe.py`.

The window is a dashboard: pick a mode on **Queue**, press **Start** and watch
the engine play the sandbox. Until a detector model and a device are configured,
it runs against a synthetic match, so nothing reaches the game.

| Page | What it is |
|---|---|
| Dashboard | Session, live field, situation and the queue |
| Queue | 20 modes as data; selecting one changes the brain's win condition |
| Brawlers | Auto pick for the mode, why it won and the 36-brawler roster |
| Playstyles | The `.pyla` files, with one active and sandboxed |
| History | Every recorded session, read back from disk |
| Logs | What the engine says while it runs |
| Settings | Recording, engine status, data folders |

`Ctrl K` opens the command palette (pages, start/stop, every mode by name).

## Auto pick

Every mode ranks the 36-brawler roster against what that win condition asks
for: tanks and mobility for Brawl Ball, range and burst for Bounty, sustain and
front line for Hot Zone. The pick is a dot product, so the card can show the
weights that won; it never scans a screen and every result is one of the 36, so
it cannot stall on a missing card. A brawler outside the roster is never picked.

The percentage is a match, not a rank: it is the share of the mode's weighted
needs the brawler covers. Below 50% the card says **best available** instead of
pretending the roster has a perfect answer.

**Brawlers** shows the pick, its match for the mode and the next two options.
Tap any card to pin it everywhere; tap it again to hand the choice back to the
mode. Auto pick can be switched off with the switch on that page (a tap on a
card turns it back on); off plays Bull. The pick really changes the sandbox: the
session uses a kit for the brawler's reach, so a long-range pick engages from
further away.

## Data

Everything lives under `%LOCALAPPDATA%\Wraith`:

- `settings.json` — selected mode, playstyle, recording, auto pick and pin.
- `logs\` — one JSONL file per session, every third frame.
- `playstyles\` — drop your own `.pyla` here and press **Reload**.

## From source

```bash
python -m brawl_wraith.gui       # the dashboard
python -m brawl_wraith --selftest
python -m unittest discover -s tests
python scripts/build_exe.py      # dist/Wraith.exe
```

Twenty modes are data, not twenty files: one brain reads the mode's win
condition and weights. Playstyles use the Pyla format, so `ball_hawk.pyla` runs
unchanged. Details in `docs/FEATURES.md`.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

MIT
