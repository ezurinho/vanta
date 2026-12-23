# Round 214: roster search and push all from the command line

## What changed

- `vanta/core/brawlers.py`: new `_search_key(text)` keeps letters and digits
  only, lowercased, so `8-Bit` becomes `8bit` and `él` becomes `el`;
  `resolve()` uses it; new `search_roster(roster, query)` returns the
  brawlers whose name, id or role contains every word typed, in their own
  order; an empty query returns every brawler.
- `vanta/ui/pages/brawlers.py`: the header's right side gains a search
  field, a count label and a `clear` button. Typing filters the cards as you
  type, re-grids only the matches, shrinks the scroll region to them and
  says `N of 109` or `no brawler matches`; a query that matches nothing
  shows `no brawler matches · try another name` under the header. Esc or
  `clear` empties the field and shows every card again. `_fit_rows` resets
  the row sizes of the rows a search hides, and a mode change re-grids the
  matches in the new ranked order.
- `vanta/core/plan_cli.py`: new `--push-all` flag reads the last grid
  trophies with `farmstats.read_grid_trophies(stats_paths())`, builds the
  plan with `farmplan.push_all_plan` and saves it; it prints the plan text
  and the left-out count when the queue is full, or exits 1 with `no
  trophies read yet` or `every brawler is at 1000 or more`.
- `vanta/ui/i18n.py`: `brawlers.search.label`, `brawlers.search.clear`,
  `brawlers.search.count`, `brawlers.search.none` and
  `brawlers.search.empty` in Spanish, English and Portuguese.
- `tests/test_round214.py`: 17 checks across `search_roster`, the plan CLI
  push all and the windowed search field.
- Version 0.9.13 and docs: README, RELEASE_NOTES, RELEASES, FEATURES,
  QUALITY, ARCHITECTURE, FARM_LOOP, UI, RESEARCH-0.9.13 and this file.

## Why

The Brawlers page drew all 109 cards in one scrolling grid with no way to
find one. PylaAI, Pyla-RL and Alyp pick brawlers from a list or a queue
builder, and brawlfarm's panel has a farm plan. A search field on the header
line filters by name, id or role without taking a row from the grid, so the
five whole rows at the 1120x700 window stay.

0.9.12 added the `push all` button on the Brawlers page, but
`python -m vanta plan` could only set, clear, remove, sort, export or import
a plan. `--push-all` builds the same plan from the command line.

## Checks

- `python -m ruff check .` clean.
- `python -m unittest tests.test_round214 tests.test_round213
  tests.test_round212 tests.test_round211 tests.test_round210
  tests.test_round209 tests.test_round205 tests.test_round198
  tests.test_round193 tests.test_docs_numbers tests.test_release_doc
  tests.test_brand tests.test_i18n tests.test_readme_flags`: green.
- `python tools/check_english.py`, `python tools/check_readme_cli.py`,
  `python tools/check_commit_trailers.py --self-test`: green.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round214`, `tests.test_round213`,
  `tests.test_round212`, `tests.test_round211`, `tests.test_round210`,
  `tests.test_round209`, `tests.test_round205`, `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit`, `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure`: green.
