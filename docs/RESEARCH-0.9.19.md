# Research for round 0.9.19

Date: 2026-12-29. Scope: what a farm bot still misses after 0.9.18, with the
focus on the farm plan rows added in 0.9.10 and 0.9.11 (win streak, wins and
matches targets) and how far each surface reports plan progress.

Sources read: brawlfarm's README and releases (ladder and push all, stats page
with day rows and CSV), PylaAI's README and site (queue with per-brawler
goals, win-streak mode, profiles), Alyp's plan targets, BrawlBot's README
(session tracking and milestones), and VANTA's own code: `farmplan.py`,
`streaks.py`, `farm.py` `_pick_name`, `plan_cli.py`, `brief.py`,
`history_week.py`, the Brawlers page note and the tests for rounds 212, 215,
216 and 219.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Plan progress ignored wins, matches and streaks | PylaAI and Alyp judge a queue row by its own target (trophies, wins, matches or a streak) and show the queue state. | `FarmCycle._pick_name` skipped a brawler after its wins, matches or win run reached the target, but `plan_progress` was called with the grid trophies only in `plan_cli --progress`, `brief.build_brief` and the Brawlers page note. A `carl=wins10` row never counted as done, and a plan with only those rows failed with `no trophies read yet`. |
| The grid read blocked ledger-only plans | A win or match count comes from match history, not from the collection grid. | All three progress surfaces returned early when no grid read existed, even when the plan needed no trophy count at all. |
| Per-row progress was not readable by scripts | brawlfarm's stats page and API expose the rows behind its totals. | `vanta plan --progress` and `vanta brief` printed only done/total and the next name; there was no per-row `have`/`target`/`done` list and no JSON for plan progress. |

## What we implemented

1. **Plan counts and row progress** (`vanta/core/farmplan.py`):
   `plan_counts(plan, rows)` builds the streak, wins and matches maps with
   `streaks.current_win_streak` and `streaks.brawler_totals`, the same rules
   full auto uses; `plan_needs_trophies` and `plan_needs_ledger` say which
   data a plan needs; `plan_row_progress` returns one row per brawler with
   `kind`, `target`, `have` and `done`.
2. **Ledger reader** (`vanta/core/history_week.py`, `vanta/core/history.py`):
   `farm_ledger_rows(path=None)` reads the farm match ledger and keeps the
   dict rows; a missing or broken file is an empty list.
3. **Plan progress CLI** (`vanta/core/plan_cli.py`): `--progress` reads the
   ledger for wins, matches and streak rows, needs the grid only when a row
   is a trophy target, drops unknown grid names, and gains `--json` for the
   full per-row object. `--json` without `--progress` exits 2.
4. **Daily brief** (`vanta/core/brief.py`): `build_brief` takes `rows` and
   reads the saved ledger when the plan needs it, sets `known` from the data
   the plan needs, adds `plan_rows`, and `format_brief` prints partial
   progress for a mixed plan while the grid is missing.
5. **Brawlers page** (`vanta/ui/pages/brawlers.py`): `_plan_note` reads the
   ledger for wins, matches and streak rows, so those plans show progress
   without a grid read.
6. **Tests** (`tests/test_round220.py`, 23 checks): the count and row
   helpers, the ledger reader, the CLI text and JSON, the brief object and
   lines, and the hidden-window Brawlers note in English and Spanish.

## What we did not do

- **New plan kinds**: the plan still has trophy, win streak, wins and
  matches targets; a mastery or level target would need a new screen read.
- **Auto-filling a plan from the ledger**: the plan stays the owner's choice.
- **Stopping at a plan row from the ledger**: full auto already stops when
  every row is done; a separate stop rule would duplicate it.
- **A network panel or remote queue**: VANTA stays local and reads saved
  files only.

## Sources

- https://github.com/as9p/brawlfarm
- https://github.com/PylaAI/PylaAI
- https://pyla-ai.pages.dev/
- https://github.com/Rohsomeness/BrawlBot
