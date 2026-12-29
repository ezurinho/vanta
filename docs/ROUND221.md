# Round 221: safe data files, HUD validation and playstyle tuning

## What changed

- `vanta/core/safefile.py`: new shared JSON helper. `write_json(path, data,
  backup=True, sort_keys=False)` writes through a temp file with `fsync` and
  `os.replace`, and keeps the previous good file as `.bak`; a damaged file
  never replaces the backup. `read_json(path, backup=True, expect=None)`
  returns `(data, status)` with `ok`, `missing`, `recovered` or `corrupt`;
  recovery restores `.bak` over the main file and copies the broken bytes to
  `.corrupt`.
- `vanta/core/resources.py`, `vanta/core/learning.py`,
  `vanta/core/playstyle_options.py`: use `safefile` for settings, learning
  and playstyle options; record `LAST_LOAD_STATUS`/`LAST_LOAD_NOTICE` and
  `Learning.last_load_status`/`last_load_notice`; keep the existing save
  error strings. `user_playstyles_dir()` exposes the user folder without
  creating it.
- `vanta/ui/pages/errors.py`, `vanta/ui/pages/settings.py`,
  `vanta/ui/i18n.py`: `load_notice(app)` combines the settings and learning
  notices; the Settings data card shows a failed save first, then
  `recovered: ...` or `load warning: ...` in Spanish, English and Portuguese,
  then the saved line.
- `vanta/core/hud.py`: `HudLayout.from_dict` validates the frame, three ammo
  boxes, the super box or point+radius, and the clock box; `HudLayout.load`
  wraps errors with the path; `HudLayout.summary()` gives the check line. The
  super point+radius uses square pixels (`radius * max(width, height)`) and
  clamps to the frame.
- `vanta/core/calibrate.py`: `hud_layout(data)` returns the validated layout
  and `write_calibration` validates before writing; the old `_zone_from_point`
  helper is gone.
- `vanta/core/live.py`: `hud_layout_path()` and `hud_layout_check()` validate
  the HUD file; `environment_checks` adds the check; `live.main` returns 9
  with `hud layout: ...` before a run when `--hud-layout` is bad. `Layout.load`
  validates JSON, object shape, finite numbers and 0..1 bounds with the path
  and field in every error.
- `vanta/core/doctor.py`, `vanta/core/report.py`: `inspect` appends
  `hud_layout_check()` and the report names the check `hud_layout`.
- `vanta/core/pyla.py`: `resolve` searches the bundled folder and the user
  playstyle folder when no folder or `VANTA_PLAYSTYLE_DIR` is set, scans
  files one by one so a broken unrelated file does not hide valid playstyles,
  and keeps explicit folders strict.
- `vanta/core/compare.py`: `resolve_path` uses `pyla.resolve_path` and wraps
  errors in `PlaystyleError`; `summarize` adds per-mode rows; `--json` /
  `json_output` prints one object (`schema`, `modes`, `matches`, `seed`,
  `brawler`, `lead`, `ally`, `playstyles`, `best`).
- `vanta/core/bench.py`, `vanta/__main__.py`: `--json` / `json_output` on
  `run_bench` prints one object with per-mode rows (`mode`, `runs`, `done`,
  `done_pct`, `min_s`, `median_s`, `max_s`, `deaths`, `dealt`, `taken`,
  `kills`, `hit_pct`, `obj_pct`); the root CLI passes `--json` to the bench.
- `tests/test_round221.py`: 51 checks across the safe-file helper, settings,
  learning and options recovery, the Settings notice, HUD and layout
  validation, live/doctor checks, user playstyle lookup, compare/bench JSON
  and i18n keys.
- Version 0.9.20 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, RESEARCH-0.9.20 and this file.

## Why

Settings and playstyle options already replaced their files atomically, but
there was no last-good copy and no warning when a damaged file loaded
defaults. A bad HUD calibration file failed inside a run instead of a
preflight check, and the super point+radius stretched its zone on 16:9 frames.
`vanta compare` and `--bench` only printed tables and could not find a
playstyle imported into the user folder. This round closes those gaps with
shared file safety, validation before a run and machine-readable tuning
output.

## Checks

- `python -m ruff check .` clean.
- `python -m pytest -q tests/test_round221.py`: 51 passed, 24 subtests passed.
- Targeted suites: `tests/test_persistence.py` (5 passed),
  `tests/test_config_file.py`, `tests/test_hud.py`, `tests/test_calibrate.py`,
  `tests/test_pyla.py` (34 passed), `tests/test_compare_cli.py` (4 passed),
  `tests/test_bench_cli.py` (4 passed), `tests/test_doctor.py` (20 passed
  with i18n), `tests/test_emulators.py` (41 passed), `tests/test_live.py`
  (110 passed), `tests/test_coverage_live_session.py` (74 passed, 2 skipped),
  `tests/test_round201.py` (24 passed, 2 skipped),
  `tests/test_round206.py` and `tests/test_round216.py` (53 passed,
  2 skipped together), `tests/test_round218.py` and `tests/test_round219.py`
  (38 passed, 2 skipped together), `tests/test_round220.py`,
  `tests/test_round198.py`, `tests/test_readme_flags.py`, `tests/test_i18n.py`
  and `tests/test_docs_numbers.py`: green. `tests/test_release_doc.py` turns
  green on the release row commit.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: the device session dropped mid-run
  before the summary. The touched and neighboring modules
  (`tests/test_installer.py`, `tests/test_pyla_check_env_summary.py`,
  `tests/test_round199.py`, `tests/test_records.py`,
  `tests/test_history_week.py`, `tests/test_learning.py`,
  `tests/test_pyla_doctor.py`, `tests/test_pyla_cli.py`,
  `tests/test_pipeline_bench.py`) passed when rerun on their own (102 passed
  in the first group, 92 passed in the second).
