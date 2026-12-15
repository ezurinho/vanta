# Playstyle harness

The `pyla-playstyles` repository is archived. Its checks, fuzzer, match-log
replay and flat reports live in `vanta/harness/`, next to the playstyles they
exercise. Nothing here opens a window, a device or the game.

## Commands

```
python -m vanta harness check [PLAYSTYLE]
python -m vanta harness fuzz 200 --seed 7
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
  local PylaAI install.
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
