# VANTA 0.4.0

The engine and the window are separate packages now. Nothing changes for a
player: `python -m vanta.gui`, `python -m vanta.live` and `python -m vanta`
keep their commands.

## Layout

- `vanta/core/` holds the engine: the world, the loop, the screen reader, the
  session worker and the data files. It imports no Tk.
- `vanta/ui/` holds the window: the app, the theme, the widgets and the ten
  pages under `vanta/ui/pages/`.
- 71 files moved; every import, mock target and test was updated. The live
  command stays at `vanta/live.py` as a one-line entry.

## Debug

- A folder that cannot be read says so in its row and under the Files card,
  with the failure class, instead of showing a dash.

## Home

- The gaps follow the app's 4/8 rhythm, and the two hints use one separator
  instead of double spaces.

## Limits

The live route has not been run armed against the game. The README lists what
is untested, including other emulators and display scales above 150%.

## Checks

The full suite (972 tests) and ruff pass. The published 0.3.7 release is the
last tagged build.
