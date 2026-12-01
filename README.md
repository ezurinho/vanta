# Wraith

![The Wraith dashboard](docs/dashboard.png)

Open Brawl Stars bot: it reads the screen, decides in a playstyle file and,
once a detector model and a device are configured, plays through ADB. No memory
reading, no client patching, no game files touched.

**Today it ships as a sandbox.** It runs a synthetic match by default, so
nothing reaches the game until you add a detector and a device — the app says
so on the dashboard.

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
| Playstyles | The `.pyla` files, with one active and sandboxed |
| History | Every recorded session, read back from disk |
| Logs | What the engine says while it runs |
| Settings | Recording, engine status, data folders |

`Ctrl K` opens the command palette (pages, start/stop, every mode by name).

## Data

Everything lives under `%LOCALAPPDATA%\Wraith`:

- `settings.json` — selected mode, playstyle and recording toggle.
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
