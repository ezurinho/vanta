# Research for round 0.9.15

Date: 2026-12-23. Scope: what a farm bot still misses after 0.9.14, with the
focus on moving data between machines and on the small daily actions around
the farm plan.

Sources read: brawlfarm's PyPI page and 1.1.0 release notes (local panel at
`http://127.0.0.1:8765/` with a browsable API at `/docs`, endpoints such as
`GET /api/health`, `GET /api/instances` and `POST /api/instances/{name}/start`,
bound to 127.0.0.1 with no auth; farm plan, stats page, CSV export, schedule
override, never-spend rails, shadow mode), the GitHub `brawlstars` topic
(184 repos, including PylaAI and BSL-V53), PylaAI's README (local Flask
dashboard with a brawler queue, profiles and match history), Pyla-RL's feature
list (farm plan queue with build/sort/import/export, Push All 1k, performance
profiles, update pill), PylaAi-XXZ's README (brawler selection window, Push
All 1k, recovery features), Alyp's README (Brawlers page with a goal per
brawler, playstyle import, API roster load, profile import/export),
brawlindustry's README (session stats, trophy observer) and BrawlZone's stats
site. VANTA's own code was read for the settings file, the learning file, the
playstyle options file, the plan CLI, the Brawlers page targets row and the
Settings data card.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Backup file | Alyp has profile import/export; PylaAI keeps profiles and match history in its dashboard; brawlfarm exports CSV. | VANTA kept its data in three separate JSON files (`settings.json`, `learning.json`, `playstyle-options.json`) under the app data folder. Moving to another machine or keeping a copy meant finding and copying three files by hand; there was no export, no import and no backup. |
| Clear plan | brawlfarm's panel lets the user clear the farm plan; PylaAI and Alyp edit the queue from the panel. | The Brawlers page could set a target, push all, sort, copy and paste the plan, but there was no one-click way to empty it: the user had to clear every brawler or paste an empty line. |
| Plan progress on the CLI | brawlfarm's panel shows the plan figures; Pyla-RL prints its queue state. | 0.9.14 added plan progress to the Brawlers page note, but `python -m vanta plan` could not print it: a headless run had to read `farm-stats.json` and the plan by hand. |

## What we implemented

1. **Backup file** (`vanta/core/backup.py`, `vanta/core/backup_cli.py`,
   `vanta/__main__.py`, `vanta/ui/pages/settings.py`, `vanta/ui/i18n.py`):
   `collect()` packs `settings`, `learning` and `playstyle_options` under a
   `vanta_backup: 1` marker with the app version and a timestamp;
   `export_backup(path=None, directory=None)` writes one JSON file atomically
   (default `vanta-backup-YYYYMMDD-HHMMSS.json` in the logs folder);
   `read_backup(path)` and `import_backup(path)` check the marker and restore
   the three parts, keeping the files already on disk when the backup has no
   learning or options; `latest_backup()` picks the newest backup in the logs
   folder. `python -m vanta backup --export [PATH]`, `--import PATH` and
   `--latest` are the command line; Settings (advanced) gains `export backup`
   and `import backup` buttons in the data card, and a restore reloads the
   settings and the learning and logs `backup restored · restart to apply
   all`.
2. **Clear plan** (`vanta/ui/pages/brawlers.py`, `vanta/ui/i18n.py`): the
   targets row gains a `clear plan` button that empties `farm_plan`, saves and
   logs `plan cleared · N brawlers`; with no plan it logs `no plan to
   clear`. The row still fits the hero at 1120x700 in English, Spanish and
   Portuguese.
3. **Plan progress on the CLI** (`vanta/core/plan_cli.py`): `--progress`
   prints `plan progress: N of M done, next: <name>` from the last grid read;
   with every row done it prints `N of N done`; with no plan it prints `plan
   progress: empty`; with no trophies read yet it exits 1 with `plan
   progress: no trophies read yet`. It is one choice like `--set`.
4. **Tests** (`tests/test_round216.py`, 30 checks): the backup core (collect,
   export, atomic write, logs folder default, import of all three parts,
   settings-only backup, bad files, latest), the backup CLI (round trip,
   default folder, latest, missing backups, bad file, two actions, root help
   and flags), the plan progress CLI (done and next, all done, empty, no
   trophies, streak rows, exclusive choice) and the windowed clear plan
   button (English, Spanish, 1120x700 fit), the Settings backup buttons
   (export, import, cancel, bad file, learning reload, 1120x700 fit).

## What we did not do

- **Local HTTP panel API** (brawlfarm's `127.0.0.1:8765` with `/docs`): a
  network listener in a desktop bot adds attack surface and a port to guard;
  the CLI and the Settings buttons cover the same jobs without a server.
- **CSV export of the match history**: the Profile page already writes
  Markdown, CSV and HTML coach reports; a second CSV path would duplicate it.
- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **Discord / Telegram remote and webhooks**: network features outside the
  local-only rule.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.

## Sources

- https://pypi.org/project/brawlfarm/
- https://github.com/as9p/brawlfarm
- https://github.com/topics/brawlstars
- https://github.com/PylaAI/PylaAI
- https://github.com/xxz-888/PylaAi-XXZ
- https://github.com/CodeBanana69/Pyla-RL
- https://github.com/sonREvenge/Alyp
- https://github.com/myddxyz/brawlindustry
- https://brawlzone.net
