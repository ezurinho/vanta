# Round 216: backup file, clear plan and plan progress on the CLI

## What changed

- `vanta/core/backup.py`: new module. `collect()` packs the settings, the
  learning and the playstyle options under a `vanta_backup: 1` marker with
  the app version and a timestamp; `export_backup(path=None, directory=None)`
  writes one JSON file atomically (default
  `vanta-backup-YYYYMMDD-HHMMSS.json` in the logs folder); `read_backup` and
  `import_backup` check the marker and restore the three parts, keeping the
  files on disk when the backup has no learning or options; `latest_backup`
  picks the newest backup in the logs folder.
- `vanta/core/backup_cli.py`: new module. `python -m vanta backup --export
  [PATH]`, `--import PATH` and `--latest`; one choice at a time; a bad file
  exits 2 with `bad backup: ...`; no backup exits 1 with `no backup found`.
- `vanta/__main__.py`: the `backup` command is listed in the root help, the
  choices and the epilog.
- `vanta/ui/pages/settings.py`: Settings (advanced) gains `export backup` and
  `import backup` buttons in the data card. Export writes the file and logs
  the path; import opens a file picker, restores the backup, reloads the
  settings and the learning, refreshes the rows and the pick, and logs
  `backup restored · restart to apply all`.
- `vanta/ui/pages/brawlers.py`: the targets row gains a `clear plan` button
  that empties `farm_plan`, saves and logs `plan cleared · N brawlers`;
  with no plan it logs `no plan to clear`.
- `vanta/core/plan_cli.py`: new `--progress` flag prints `plan progress: N of
  M done, next: <name>` from the last grid read; all done prints `N of N
  done`; empty plan prints `plan progress: empty`; no trophies exits 1 with
  `plan progress: no trophies read yet`.
- `vanta/ui/i18n.py`: `settings.backup_export`, `settings.backup_import`,
  `settings.backup_files`, `brawlers.clear_plan`, `log.plan_cleared`,
  `log.plan_clear_empty`, `log.backup_saved`, `log.backup_restored`,
  `log.backup_bad` and `log.backup_failed` in Spanish, English and Portuguese.
- `tests/test_round216.py`: 30 checks across the backup core, the backup CLI,
  the plan progress CLI and the windowed clear plan button and Settings
  backup buttons. `tests/test_readme_flags.py` lists `backup_cli.py`.
- Version 0.9.15 and docs: README, RELEASE_NOTES, RELEASES, FEATURES,
  QUALITY, ARCHITECTURE, FARM_LOOP, UI, RESEARCH-0.9.15 and this file.

## Why

VANTA kept its data in three JSON files under the app data folder, and moving
to another machine or keeping a copy meant finding and copying three files by
hand. Alyp has profile import/export and PylaAI keeps profiles in its
dashboard; one backup file with a clear restore path closes that gap without
a network listener.

The Brawlers page could set, push, sort, copy and paste the farm plan but had
no one-click way to empty it, and `python -m vanta plan` could not print the
plan progress that 0.9.14 added to the page note.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round216 tests.test_round215
  tests.test_round214 tests.test_round213 tests.test_round212
  tests.test_round211 tests.test_round210 tests.test_round209
  tests.test_round205 tests.test_round198 tests.test_round193
  tests.test_docs_numbers tests.test_release_doc tests.test_brand
  tests.test_i18n tests.test_readme_flags tests.test_ui_live_route
  tests.test_farm_daemon`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round216`, `tests.test_round215`,
  `tests.test_round214`, `tests.test_round213`, `tests.test_round212`,
  `tests.test_round211`, `tests.test_round210`, `tests.test_round209`,
  `tests.test_round205`, `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
