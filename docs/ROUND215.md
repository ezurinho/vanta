# Round 215: plan progress, push all target and capture profiles

## What changed

- `vanta/core/farmplan.py`: new `plan_progress(plan, trophies, streaks=None,
  wins=None, matches=None)` returns `{"done": n, "total": m, "next": id or
  None}`; a brawler with no known count is not done yet and the next brawler
  is the same one `next_brawler` picks.
- `vanta/ui/pages/brawlers.py`: the plan note adds `N of M done` and
  `next: <name>` from the last grid read (`farm-stats.json`); when every row
  reached its target it says `N of N done`, and with no trophies read yet the
  note stays as it was.
- `vanta/core/plan_cli.py`: new `--target N` with `--push-all` builds the
  plan under 100, 250, 500, 750 or 1000 trophies; `--target` without
  `--push-all` and a bad target exit 2; the done message names the target;
  a stats file with only unknown names says `no trophies read yet`.
- `vanta/core/performance.py`: new module with `PROFILES` (balanced,
  low-end, quality, high-ips), `CAPTURE`, `normalise_profile`, `next_profile`
  and `capture_args(profile)`; balanced returns no flags.
- `vanta/core/resources.py`: `performance` setting, default `balanced`, with
  load and save normalisation.
- `vanta/ui/pages/settings.py`: Settings (advanced) gains a `capture profile`
  row that cycles and saves the profile; hidden in simple mode.
- `vanta/ui/ui_live.py`: the live command appends the profile's
  `--max-size`, `--max-fps` and `--bit-rate` flags.
- `vanta/ui/i18n.py`: `brawlers.plan_done`, `brawlers.plan_next`,
  `settings.performance`, `settings.performance_hint` and the four profile
  labels in Spanish, English and Portuguese.
- `tests/test_round215.py`: 21 checks across `plan_progress`, the plan CLI
  target, the capture profiles and the windowed Settings row and Brawlers
  note.
- Version 0.9.14 and docs: README, RELEASE_NOTES, RELEASES, FEATURES,
  QUALITY, ARCHITECTURE, FARM_LOOP, LIVE_SESSION, UI, RESEARCH-0.9.14 and
  this file.

## Why

The Brawlers page printed the farm plan but never said how far it got, even
though the last grid read already holds the trophies. brawlfarm's panel
updates the plan figures as events arrive and PylaAI and Alyp show each
brawler's goal in the queue.

0.9.13 added `vanta plan --push-all`, but the target was fixed at 1000.
PylaAI has Push All below target and brawlfarm's ladder mode raises the
roster in 100-trophy tiers; `--target 500` (or 100, 250, 750, 1000) lets a
player pick the tier from the command line.

Pyla-RL ships Balanced, low-end, quality and high-ips presets. VANTA's live
route always read scrcpy at 720p, 60 fps and 4M; a capture profile lowers the
stream on a slow machine and raises it on a fast one without touching the
engine or the plan.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round215 tests.test_round214
  tests.test_round213 tests.test_round212 tests.test_round211
  tests.test_round210 tests.test_round209 tests.test_round205
  tests.test_round198 tests.test_round193 tests.test_docs_numbers
  tests.test_release_doc tests.test_brand tests.test_i18n
  tests.test_readme_flags tests.test_ui_live_route tests.test_farm_daemon`:
  green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round215`, `tests.test_round214`,
  `tests.test_round213`, `tests.test_round212`, `tests.test_round211`,
  `tests.test_round210`, `tests.test_round209`, `tests.test_round205`,
  `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
