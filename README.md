# Brawl Wraith

Open Brawl Stars bot: it reads the screen, decides in a playstyle file and plays
through ADB. No memory reading, no client patching.

## Desktop app

`BrawlWraith.exe` — pick a mode, press start. It runs the real engine against a
synthetic match until a detector and a device are plugged in.

```bash
python -m brawl_wraith.gui       # from source
python scripts/build_exe.py      # dist/BrawlWraith.exe
```

## Engine

```bash
python -m brawl_wraith --selftest
python -m unittest discover -s tests
```

Twenty modes are data, not twenty files: one brain reads the mode's win
condition and weights. Playstyles use the Pyla format, so `ball_hawk.pyla` runs
unchanged. Details in `docs/FEATURES.md`.

## Warning

Automating Brawl Stars breaks Supercell's terms of service and can get the
account banned. Use an account you are willing to lose.

MIT
