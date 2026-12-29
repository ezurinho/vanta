# Research for round 0.9.18

Date: 2026-12-29. Scope: what a farm bot still misses after 0.9.17, with the
focus on the daily numbers a player checks after a sitting, the trophy goal
added in 0.9.17 and the headless readout of the same data.

Sources read: brawlfarm's README, PyPI page and 1.1.0 release notes (stats
page with range filters, a trophy chart with a day table under it and a CSV
export built from the same rows; Fleet page with today's games and trophies;
session scheduler; ladder and prestige modes), PylaAI's README and site
(local dashboard with a match history tab, brawler queue and profiles),
BrawlBot's README (session tracking with trophy deltas, trophies per hour and
milestones), brawlify, brawlplanet and brawltime.ninja (trophy history over
time and win rate per brawler) and brawlinsights' trophy change table (win
and loss deltas by trophy range). VANTA's own code was read for the week brief
(`vanta/core/history_week.py`), `summarize_trophies`, the trophy goal
(`vanta/core/trophygoal.py`), the Home brief (`vanta/ui/pages/home.py`) and
the History cards.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Week brief read the wrong key | brawlfarm's stats page draws its day table from the same rows it stores; PylaAI's match history reads its own records. | `summarize_trophies` wrote `trophies`, but `week_brief` read `net`, so every real ledger row counted as zero: the Home net cups, today's trophies, the 0.9.17 trophy goal label and the recap all showed 0. The tests passed only because they fed rows with the old `net` key. |
| Trophy goal week and streak | brawlfarm's stats page has a day table and a trophy chart; BrawlBot tracks session trophy deltas. | The trophy goal showed today's progress only. There was no seven-day view and no run count, while the match goal already had both. |
| Headless daily brief | brawlfarm's stats page and API expose the day's numbers; PylaAI has a match history tab. | The week brief, today's record, the trophy goal and the plan progress lived only in the window. `vanta plan --progress` printed only the plan. |
| Brief row fit | — | At the 1120x700 minimum the Home brief labels overlapped the history button when the week, today, the net and the goal were all shown. |

## What we implemented

1. **Week brief fix** (`vanta/core/history_week.py`, `vanta/core/trophygoal.py`):
   `trophygoal.day_net(row)` reads `trophies` (real `summarize_trophies`
   rows) and falls back to `net` (old callers and saved rows); a missing or
   damaged value is a gap, never zero. `week_brief` uses it for `net` and
   `today_trophies`, counts only real reads in `known_days`, and adds
   `trophy_days` (the seven daily rows with `known` and `trophies`).
2. **Trophy goal week and streak** (`vanta/core/trophygoal.py`,
   `vanta/ui/pages/home.py`, `vanta/ui/pages/history_charts.py`,
   `vanta/ui/pages/history_cards.py`, `vanta/ui/pages/history.py`,
   `vanta/ui/i18n.py`): `goal_week(days, goal)` returns the cells (`met`,
   `under`, `gap`), `met`, `known_days` and the label; `goal_streak(days,
   goal)` counts the recent met days ending with today. The Home goal label
   adds the run (`goal 50 reached · 2d at goal`), and History gains a
   `trophy goal` card with seven day cells (`2/4 days at goal · 1d in a row`);
   with the goal off it says `trophy goal off`, and with no rows `No trophy
   rows in the last 7 days.`
3. **Daily brief** (`vanta/core/brief.py`, `vanta/core/brief_cli.py`,
   `vanta/__main__.py`): `build_brief` packs the week, today, the trophy goal
   (progress, streak and week count) and the plan progress; `format_brief`
   writes the plain lines; `python -m vanta brief [--json]` prints them from
   the saved data, with no window and no network.
4. **Brief row fit** (`vanta/ui/pages/home.py`): the Home brief labels live
   in one frame and `_fit` hides the strip, then today's line, then the net
   and the record before they can touch the history button at 1120x700.
5. **Tests** (`tests/test_round219.py`, 28 checks): the week brief with real
   `summarize_trophies` rows, the old `net` key and damaged rows, the ledger
   read, `goal_week` and `goal_streak`, `day_net`, the brief builder and its
   empty and unknown states, the text and JSON CLI, the root help and
   dispatch, the three-language strings, the Home goal streak and fit, and
   the History card (cells, colours, off, empty, packed, Spanish).

## What we did not do

- **Local HTTP panel API** (brawlfarm's `127.0.0.1:8765`): a network listener
  in a desktop bot adds attack surface and a port to guard; the CLI and the
  Settings buttons cover the same jobs without a server.
- **Alerts to webhook, ntfy or healthchecks**: network features outside the
  local-only rule.
- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **CSV export of the stats**: History already exports the sessions to CSV
  and the Profile page writes CSV coach reports; a second CSV path would
  duplicate it.
- **Multi-instance farms and Discord / Telegram remote**: network features
  and extra instances outside the local-only, low-CPU rule.
- **A stop at the trophy goal**: the match goal already stops the chain
  (`stop_at_goal`); a second stop rule would need a clear owner decision.

## Sources

- https://github.com/as9p/brawlfarm
- https://pypi.org/project/brawlfarm/
- https://github.com/as9p/brawlfarm/releases
- https://github.com/PylaAI/PylaAI
- https://pyla-ai.pages.dev/
- https://github.com/Rohsomeness/BrawlBot
- https://brawlify.com/
- https://www.brawlplanet.com/players
- https://brawltime.ninja/
- https://brawlinsights.com/en/tools/trophy_table
