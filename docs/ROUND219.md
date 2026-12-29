# Round 219: daily brief and the trophy goal week

## What changed

- `vanta/core/trophygoal.py`: new `day_net(row)` reads `trophies` (real
  `summarize_trophies` rows) and falls back to `net`; a missing or damaged
  value is a gap, never zero. New `goal_week(days, goal)` returns the last
  seven cells (`met`, `under`, `gap`), `met`, `known_days` and the label;
  new `goal_streak(days, goal)` counts the recent met days ending with today.
- `vanta/core/history_week.py`: `week_brief` reads `day_net` for `net` and
  `today_trophies`, counts only real reads in `known_days`, and adds
  `trophy_days` (the seven daily rows with `known` and `trophies`). Before
  this round it read only `net`, so every real ledger row counted as zero.
- `vanta/core/brief.py`: new module. `build_brief(entries, trophies,
  settings, grid, now)` packs the week, today, the trophy goal (progress,
  streak and week count) and the plan progress; `format_brief(data)` writes
  the plain lines (`vanta · last 7 days`, `record 12W 8L · 60%`, `net
  trophies +45`, `today · 3W 1L · 75% · 25 min`, `trophy goal: 50 reached ·
  2d at goal`, `plan progress: 1 of 2 done, next: Piper`). A missing ledger
  or a quiet day is a dash, never a false zero.
- `vanta/core/brief_cli.py`: new module. `python -m vanta brief [--json]`
  prints the brief from the saved data, with no window and no network.
- `vanta/__main__.py`: the `brief` command is listed in the root help, the
  choices and the epilog.
- `vanta/ui/pages/home.py`: the Home goal label adds the run (`· 2d at
  goal`); the brief labels live in one frame and `_fit` hides the strip, then
  today's line, then the net and the record before they can touch the history
  button at the 1120x700 minimum.
- `vanta/ui/pages/history_charts.py`: new `TrophyGoalChart`, seven flat
  cells with the net value inside and the day label below; met is green,
  under is the inset, a gap is outlined and shows a dash.
- `vanta/ui/pages/history_cards.py`, `vanta/ui/pages/history.py`: new
  `TrophyGoalCard` after `trophies by brawler`; the header shows `2/4 days
  at goal · 1d in a row`, `trophy goal off` or `No trophy rows in the last 7
  days.` The page reads the week trophy rows once for both cards.
- `vanta/ui/i18n.py`: `home.brief.goal_streak`, `history.trophy_goal.title`,
  `history.trophy_goal.sub`, `history.trophy_goal.off`,
  `history.trophy_goal.none`, `history.trophy_goal.met`,
  `history.trophy_goal.streak` and `history.trophy_goal.goal` in Spanish,
  English and Portuguese.
- `tests/test_round219.py`: 28 checks across the week brief fix, the trophy
  goal week and streak, the brief builder and formatter, the CLI text and
  JSON, the root help and dispatch, the three-language strings, the Home
  goal streak and fit, and the History card. `tests/test_readme_flags.py`
  lists `brief_cli.py`.
- Version 0.9.18 and docs: README, RELEASE_NOTES, RELEASES, FEATURES,
  QUALITY, ARCHITECTURE, RESEARCH-0.9.18 and this file.

## Why

`summarize_trophies` writes `trophies`, but `week_brief` read `net`, so the
Home net cups, today's trophies, the 0.9.17 trophy goal label and the recap
all showed zero with real ledger rows. The tests passed only because they
fed rows with the old `net` key. The fix reads both keys and treats a
missing or damaged value as a gap.

The trophy goal had today's progress only, while the match goal already had
a seven-day view and a streak. brawlfarm's stats page has a day table and a
trophy chart, and BrawlBot tracks session trophy deltas; the new week and
streak close that gap on Home and History.

The week brief, today's record, the trophy goal and the plan progress lived
only in the window. `python -m vanta brief` prints the same numbers from the
saved data, and `--json` gives scripts the same object.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round219 tests.test_round218
  tests.test_round217 tests.test_round216 tests.test_round215
  tests.test_round214 tests.test_round213 tests.test_round212
  tests.test_round211 tests.test_round210 tests.test_round209
  tests.test_round205 tests.test_round198 tests.test_round193
  tests.test_docs_numbers tests.test_release_doc tests.test_brand
  tests.test_i18n tests.test_week_brief tests.test_ui_home_brief
  tests.test_readme_flags tests.test_ui_live_route tests.test_farm_daemon`:
  green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round219`, `tests.test_round218`,
  `tests.test_round217`, `tests.test_round216`, `tests.test_round215`,
  `tests.test_round214`, `tests.test_round213`, `tests.test_round212`,
  `tests.test_round211`, `tests.test_round210`, `tests.test_round209`,
  `tests.test_round205`, `tests.test_round203`, `tests.test_ui_mode`,
  `tests.test_guard_streaks_recap`, `tests.test_ui_updates_fit`,
  `tests.test_ui_home_goal`, `tests.test_ui_playstyles_state`,
  `tests.test_ui_playstyle_count`, `tests.test_ui_structure`: green.
