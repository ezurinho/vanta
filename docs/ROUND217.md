# Round 217: ladder plan and trophies by brawler

## What changed

- `vanta/core/farmplan.py`: `LADDER_CAP` (1000), `ladder_target(trophies,
  cap=LADDER_CAP)` returns the next plan target above a count (0 -> 100,
  100 -> 250, 250 -> 500, 500 -> 750, 750 -> 1000; 300 -> 500, 600 -> 750,
  900 -> 1000) and never passes the cap; `ladder_plan(trophies,
  cap=LADDER_CAP, limit=MAX_PLAN)` gives every known brawler under the cap
  its next target, lowest trophies first, up to `MAX_PLAN` rows, and returns
  `(plan, skipped)`. Unknown names and bad counts are dropped; a brawler with
  no known count is never guessed.
- `vanta/core/plan_cli.py`: new `--ladder` flag builds the ladder plan from
  the last grid read and prints it; `--target N` caps the ladder at N and now
  needs `--push-all` or `--ladder`; `--ladder` is one choice like `--set`.
  No trophies exits 1 with `no trophies read yet`; every brawler at the cap
  exits 1 with `every brawler is at N or more`.
- `vanta/ui/pages/brawlers.py`: the targets row gains a `ladder` button
  between `push all` and `clear plan`; it builds the plan, saves it, refreshes
  the hero and logs `ladder plan built · N brawlers` (or `· N left out`).
  `push all` with only unknown names now logs `no trophies read yet`.
- `vanta/core/history_week.py`: `trophy_brawler_rows(rows, now=None, days=7,
  limit=5)` totals the net trophies and matches of each brawler in the last
  7 days from the farm ledger, sorted by size of the move, then matches, then
  id; `week_trophy_brawler_rows` reads the ledger. `vanta/core/history.py`
  re-exports both.
- `vanta/ui/pages/history_charts.py`: `TrophyBrawlerChart`, flat bars with
  gainers right in green and losers left in red, `+12 · 4 matches` beside
  each bar, and `No trophy rows in the last 7 days.` when empty.
- `vanta/ui/pages/history_cards.py`, `vanta/ui/pages/history.py`:
  `TrophyBrawlerCard` after `trophies by weekday`; the header adds `· top
  Bull +12` when there is a positive row.
- `vanta/ui/i18n.py`: `brawlers.ladder`, `log.plan_laddered`,
  `log.plan_laddered_skipped`, `log.plan_ladder_done`, `log.plan_ladder_empty`,
  `history.trophy_brawlers.title`, `history.trophy_brawlers.sub`,
  `history.trophy_brawlers.top`, `history.trophy_brawlers.matches` and
  `history.trophy_brawlers.none` in Spanish, English and Portuguese.
- `tests/test_round217.py`: 35 checks across the ladder helpers, the ladder
  CLI, the trophy brawler rows, the windowed ladder button, the push all fix,
  the History card, the drawdown chart and the win trend table. `tests/test_history_cards_render.py` gains the chart
  stub and two card tests.
- Version 0.9.16 and docs: README, RELEASE_NOTES, RELEASES, FEATURES,
  QUALITY, ARCHITECTURE, FARM_LOOP, UI, RESEARCH-0.9.16 and this file.

## Why

brawlfarm's ladder mode raises the whole roster evenly, one tier at a time,
farming the lowest brawler toward the next tier above the current minimum.
VANTA's `push all` sent every known brawler straight to 1000, so a 100-trophy
brawler and a 900-trophy brawler got the same target. The ladder plan gives
each brawler the next target above its trophies, lowest first, using only the
plan's own targets so the farm loop, the live args and the share text stay
the same.

brawlindustry's trophy observer and BrawlBot track trophy deltas per brawler,
and the farm ledger already stored `brawler` and `trophy_delta` on every
match row. History showed trophies by hour and by weekday but never which
brawler gained or lost the trophies; the new card closes that gap.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round217 tests.test_round216
  tests.test_round215 tests.test_round214 tests.test_round213
  tests.test_round212 tests.test_round211 tests.test_round210
  tests.test_round209 tests.test_round205 tests.test_round198
  tests.test_round193 tests.test_docs_numbers tests.test_release_doc
  tests.test_brand tests.test_i18n tests.test_readme_flags
  tests.test_ui_live_route tests.test_farm_daemon`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round217`, `tests.test_round216`,
  `tests.test_round215`, `tests.test_round214`, `tests.test_round213`,
  `tests.test_round212`, `tests.test_round211`, `tests.test_round210`,
  `tests.test_round209`, `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit`, `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure`: green.
