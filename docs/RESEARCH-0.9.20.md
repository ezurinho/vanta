# Research for round 0.9.20

Date: 2026-12-29. Scope: what still breaks or slows a local bot owner after
0.9.19, with the focus on saved data, HUD calibration files and playstyle
tuning from the command line.

Sources read: VANTA's own code, tests and docs: `resources.py`, `learning.py`,
`playstyle_options.py`, `hud.py`, `calibrate.py`, `live.py`, `doctor.py`,
`pyla.py`, `compare.py`, `bench.py`, `config/hud-720.json`, `playstyles/` and
the tests for rounds 198, 201, 206, 216 and 220. External web search was not
available this round: the search quota was exhausted until 2026-12-30 00:00
UTC, so no external page was fetched. The findings below come from the repo
code, tests, docs and standard file-safety practice; no outside product claim
is made here.

## What the code showed

| Gap | What the code did before this round | What can go wrong |
| --- | --- | --- |
| No last-good copy of small data files | `save_settings`, `Learning._save` and `save_store` wrote a temp file and replaced the real file, but kept no backup and did not `fsync`. | A bad save or a crash after the replace leaves no way back; a damaged JSON file loads defaults silently. The owner sees lost settings, coach data or playstyle options with no warning. |
| Repairs were invisible | `load_settings` and `Learning._load` caught `OSError` and `ValueError` and returned defaults. The Settings page only showed write errors. | A damaged file looks like a fresh install; the owner cannot tell why their plan, theme or options reset. |
| HUD file trusted too much | `HudLayout.load` read the JSON and indexed `item["x"]`, `point`, etc. without checks; `hud_layout` had no check in `vanta doctor` or `--check`. | A missing key, a negative width or a point outside the frame raised a raw `KeyError`/`TypeError` in a run, or silently made a wrong zone. |
| Super zone stretched on 16:9 | The super point+radius set `rw = rh = 2 * radius` in normalized units, using the same fraction on width and height. | On 1280x720 the zone was 2x wider in pixels than it was tall, so the super charge read covered the wrong part of the button. |
| Touch layout errors were vague | `Layout.load` called `float(v)` and `tuple(...)` with no shape, type or range checks. | `--layout bad.json` failed with a raw Python error or accepted a point outside the frame. |
| Imported playstyles missed by tuning tools | `pyla.resolve` looked only in the bundled folder when no folder flag was set; `compare.resolve_path` looked only in `playstyles/`. | A `.pyla` imported on the Playstyles page could not be named by id in `vanta compare` or `--bench`, and one broken file in `discover` stopped the whole lookup. |
| Tuning output was human-only | `compare` and `bench` printed tables only; the table did not show which mode dragged a playstyle down. | A script or a spreadsheet had to parse fixed-width text, and a mixed-mode average hid a weak mode. |

## What we implemented

1. **Crash-safe JSON files** (`vanta/core/safefile.py`): `write_json` writes
   to `<path>.tmp`, flushes and `fsync`s, replaces in one step and keeps the
   previous good file as `<path>.bak`. `read_json(path, expect=...)` returns
   `(data, status)` with `ok`, `missing`, `recovered` or `corrupt`; a damaged
   main file is restored from `.bak` and its broken bytes are copied to
   `<path>.corrupt`. A damaged file never replaces the last good backup.
2. **Settings, learning and options on top of it**: `resources.py`,
   `learning.py` and `playstyle_options.py` use the shared helper, record a
   load notice and keep the existing save-error text. `errors.load_notice`
   combines the notices and the Settings page shows `recovered: ...` or
   `load warning: ...` in Spanish, English and Portuguese before the saved
   line.
3. **HUD validation** (`vanta/core/hud.py`, `calibrate.py`, `live.py`,
   `doctor.py`): `HudLayout.from_dict` validates the frame, three ammo boxes,
   the super box or point+radius and the clock box with field-level errors;
   `HudLayout.load` adds the path. The super point+radius uses square pixels
   (`radius * max(width, height)`) and clamps to the frame. `live.hud_layout_check`
   is part of `environment_checks` and `doctor.inspect`, and `live.main`
   returns 9 before a run when `--hud-layout` is bad. `Layout.load` validates
   every touch pair and reports the path and field.
4. **Playstyle lookup and JSON tuning**: `pyla.resolve` searches the bundled
   folder and the user playstyle folder when no folder or
   `VANTA_PLAYSTYLE_DIR` is set, scans files one by one so one broken file
   does not hide valid playstyles, and keeps explicit folders strict.
   `compare.summarize` adds one row per mode; `vanta compare --json` prints
   one object with `schema`, `modes`, `matches`, `seed`, `brawler`, `lead`,
   `ally`, `playstyles` and `best`. `vanta --bench --json` prints the same
   bench rows with `min_s`, `median_s`, `max_s`, `deaths`, `dealt`, `taken`,
   `kills`, `hit_pct` and `obj_pct`.
5. **Tests** (`tests/test_round221.py`, 51 checks): safe-file round trip,
   backup, recovery, corrupt copy and failed replace; settings, learning and
   options recovery; the Settings page notice; HUD validation and the square
   super zone; `hud_layout_check` and doctor; `Layout.load`; user folder
   lookup; compare and bench JSON; i18n keys.

## What we did not do

- **Automatic cloud or multi-version backups**: one `.bak` copy beside the
  file covers a bad write or a damaged file without growing without limit;
  the existing `vanta backup` export remains the full manual snapshot.
- **Changing the HUD geometry of existing good files**: the bundled
  `config/hud-720.json` passes the same validation and keeps its boxes; only
  the super point+radius math changed.
- **Changing farm plan mixed-grid behavior**: the plan progress rules from
  0.9.19 stay the same, including the exit code 1 for a trophy row with no
  grid read.
- **New external sources**: web search was unavailable this round, as noted
  above.

## Sources

- Repository code, tests and docs named in this file (`vanta/core/`,
  `config/hud-720.json`, `playstyles/`, `tests/test_round*.py`).
- No external URL was fetched on 2026-12-29; the web search quota was
  exhausted until 2026-12-30 00:00 UTC.
