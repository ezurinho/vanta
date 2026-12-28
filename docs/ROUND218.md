# Round 218: trophy goal for today

## What changed

- `vanta/core/trophygoal.py`: `GOALS` (0, 50, 100, 200, 300),
  `normalise_goal(value)` and `next_goal(value)`; `today_trophies(rows,
  now=None)` sums the known `trophy_delta` of today's farm ledger rows and
  returns `None` when no row has a real read; `progress_from_net(net, goal)`
  and `goal_progress(rows, goal, now=None)` return `goal`, `trophies`,
  `remaining`, `reached` and `known`; `goal_line(progress)` writes
  `trophy goal: +45 of 100`, `trophy goal: 100 reached` or
  `trophy goal: no trophies read yet`.
- `vanta/core/history_week.py`: `week_brief` adds `today_trophies` from the
  last day of the trophy rows (known -> net, unknown -> None).
- `vanta/core/resources.py`: `trophy_goal` default 0; load and save normalise
  it to 0, 50, 100, 200 or 300.
- `vanta/ui/pages/settings.py`: Settings (advanced) gains a `trophy goal` row
  after `trophy stop`; it cycles off, 50, 100, 200, 300 and saves
  `trophy_goal`. The row is hidden in Simple view.
- `vanta/ui/pages/home.py`: the week brief card adds a goal label after
  today's record: `goal +45 of 100`, `goal -10 of 100`, `goal 100 reached`,
  `goal: no trophies read yet`, or nothing when the goal is off.
- `vanta/ui/i18n.py`: `home.brief.goal`, `home.brief.goal_reached`,
  `home.brief.goal_unknown`, `settings.trophy_goal`,
  `settings.trophy_goal_hint`, `settings.trophy_goal.off` and
  `settings.trophy_goal.set` in Spanish, English and Portuguese.
- `tests/test_round218.py`: 12 checks across the pure helpers, the week
  brief, the settings round-trip, the settings row and the brief goal line.
- `docs/RESEARCH-0.9.17.md`: round sources and what is left out.

## Version

0.9.17. Docs counts: 3767 tests, 3527 headless, 240 Tk-window.
