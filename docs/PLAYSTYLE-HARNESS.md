# Playstyle harness

The `pyla-playstyles` repository is archived. Its checks, fuzzer, match-log
replay and flat reports live in `vanta/harness/`, next to the playstyles they
exercise. Nothing here opens a window, a device or the game.

## Commands

```
python -m vanta harness check [PLAYSTYLE]
python -m vanta harness fuzz 200 --seed 7
python -m vanta harness fuzz 200 --seed 7 --all
python -m vanta harness fuzz 200 --seed 7 --playstyle playstyles/universal.pyla
python -m vanta harness replay --list logs/before.jsonl.gz,logs/after.jsonl.gz
python -m vanta harness validate logs/before.jsonl.gz
python -m vanta harness doctor --offline
python -m vanta harness update --offline
```

The packaged console script is `vanta-harness`. Every command takes no window
and no network unless it asks GitHub for the latest release.

- `check` runs the 29 named scenarios the way Pyla runs a playstyle: empty
  builtins, only `math`, `random`, `time` and the engine names. It reads the
  bundled `playstyles/pyla_ball_hawk.pyla` when no file is named. `--chart PATH`
  writes the flat movement page; `--movement-csv`, `--summary-json` and
  `--check-update` work as before.
- `fuzz` throws random hostile match states at the bundled playstyle with a
  fixed seed. The brawler kits come from `assets/roster.json`, not from a
  local PylaAI install. `--playstyle PATH` fuzzes any other `.pyla` file and
  `--all` fuzzes every bundled playstyle, prints one report per file and ends
  with `SUMMARY: N files, N passed, M failed` (exit 1
  when one fails). All seven bundled files pass fuzz --all: `universal.pyla`
  (MODE[0] on an empty mode list, dead range reads), `trio_hybrid_p11_community.pyla`
  and `trio_showdown_v4.pyla` (missing spawnable/teammate data, raising path,
  hold and predict helpers, pixel vectors outside the 75 px stick) now fall
  back on a safe value instead of losing the frame.
- `replay` grades real match logs and compares playstyles. It writes the CSV,
  the JSON (with the `consistency` band: median, inside, scored, band, pct)
  and the flat chart with recent form, peak window, strong streak and coverage.
- `validate` checks one plain or gzip JSONL log and names the line and field.
- `doctor` reads the setup: the bundled playstyle, the chart module inside the
  package, Python, the log folder and the latest release (`--offline` and
  `--latest VERSION` skip the request; `--strict` exits 1 when one item needs
  a fix).
- `update` prints the six-hour cached release answer and never installs.

## Where the files went

| Upstream file | In VANTA |
| --- | --- |
| `ball_hawk.pyla` | `playstyles/pyla_ball_hawk.pyla` (already bundled) |
| `check_env.py` | `vanta/harness/check_env.py` |
| `fuzz_env.py` | `vanta/harness/fuzz_env.py` |
| `replay_logs.py`, `match_log.py` | `vanta/harness/` |
| `playstyle_chart.py`, `movement_chart.py` | `vanta/harness/` |
| `doctor.py`, `pyla_harness.py` | `vanta/harness/` |
| `tests/test_*.py` | `tests/test_pyla_*.py` |
| `tests/fixtures/*.jsonl` | `tests/fixtures/pyla/` |

Bundled playstyles now include `zone_holder.pyla` (Hot Zone / Heist: holds
`objective_point` or the map centre, shoots and supers in reach, backs off below
34% health) and `gem_grabber.pyla` (Gem Grab: chases a loose gem from
`find_gem()` inside `gem_radius`, returns to the centre or `objective_point`
with gems in hand, fights in reach and retreats below `retreat_at` health).
`bounty_hunter.pyla` (Bounty / Knockout: keeps a shooting band of
`keep_distance` tiles from the nearest enemy, fires inside attack range,
spends the super inside its reach and steps away below `retreat_at` health,
sliding sideways when the map edge blocks the retreat) joins them. All three
keep a legal stick vector when a helper is missing or raises. Renders of
the dark Home page at 1920x1080 and 1366x768 live in `docs/renders/` and are
written by `python scripts/render_pages.py` on a private desktop.

The RGB palette (`theme: "rgb"` in the settings file, or the rgb option in
the settings theme row) keeps the dark ramp and lets the accent walk the hue wheel every
9 seconds. The title rule redraws from the hue on each tick; hidden windows and
Windows with animations off stay frozen. Contrast floors hold at every hue.

The release checks point at `ezurinho/vanta`: `doctor` and `update` read its
GitHub releases and `upgrade_commands` names `VANTA-<version>-win64.zip`.

## File-based config

`VANTA_CONFIG` points at a JSON file with the same keys as `settings.json`:
`mode`, `playstyle`, `record`, `auto_next`, `autopick`, `pinned`, `language`,
`theme`, `device`, `update_repo`, `update_mode`, `window`, `match_goal`.
`vanta.core.resources.load_settings()` and `save_settings()` use that file when
the variable is set and `%LOCALAPPDATA%\Vanta\settings.json` when it is not.
A missing, broken or out-of-range value falls back to the default.

`load_settings()` now also returns the saved `theme`. Before this change the
theme toggle wrote it but a restart read the default back, so the light choice
was lost.
