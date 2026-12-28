# Research for round 0.9.17

Date: 2026-12-28. Scope: what a farm bot still misses after 0.9.16, with the
focus on the daily numbers a player checks after a sitting and on the trophy
data already in the farm ledger.

Sources read: BrawlBot's README (session tracking with trophy deltas,
trophies per hour, milestones every 1k and per-brawler 250/500/750/1000/1250/1500),
brawlfarm's README and source (`farmplan.py`, `scheduler.py`: ladder mode,
stats page with a trophy chart, a day table and CSV export), Pyla-RL's README
(trophy tracking, farm plan queue, Push All 1k), PylaAI's README (brawler
queue, profiles, match history), Alyp's README (Brawlers page goals) and
brawlindustry's README (trophy observer that tracks trophies gained and lost
per brawler across sessions). VANTA's own code was read for the daily match
goal (`vanta/core/goal.py`, Home's GoalLine), the farm ledger, the week brief
(`vanta/core/history_week.py`) and the Settings session rows.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Daily trophy target | BrawlBot tracks trophy deltas per session; brawlfarm's stats page has a trophy chart and a day table. | VANTA had a daily goal for matches (`match_goal`, Home's goal line) and the week's net trophies, but no target for today's net trophies. |
| Today's net trophies on Home | brawlindustry and BrawlBot show the session's trophy move. | The Home week brief showed the week's net trophies and today's record, never today's net trophies. |

## What we implemented

1. **Trophy goal** (`vanta/core/trophygoal.py`, `vanta/core/resources.py`,
   `vanta/ui/pages/settings.py`, `vanta/ui/i18n.py`): `GOALS` holds off, 50,
   100, 200 and 300; `normalise_goal` and `next_goal` cycle one button;
   `today_trophies(rows, now)` sums the known `trophy_delta` of today's farm
   ledger rows and returns `None` when no row has a real read;
   `progress_from_net(net, goal)` and `goal_progress(rows, goal, now)` return
   `goal`, `trophies`, `remaining`, `reached` and `known`; `goal_line` writes
   the plain line. Settings (advanced) gains a `trophy goal` row that cycles
   and saves `trophy_goal`.
2. **Home brief** (`vanta/core/history_week.py`, `vanta/ui/pages/home.py`):
   `week_brief` adds `today_trophies` from the last day of the trophy rows;
   the brief card adds a goal label: `goal +45 of 100`, `goal 100 reached`,
   `goal: no trophies read yet` or nothing when the goal is off.
3. **Tests** (`tests/test_round218.py`, 12 checks): the cycle and damaged
   values, today's rows only, unknown is not zero, progress from a net,
   goal progress, the plain line, the week brief field, settings defaults and
   round-trip, the settings row in English and Spanish, and the brief goal
   line in English, Spanish and Portuguese.

## What we did not do

- **A stop at the trophy goal**: the match goal already stops the chain
  (`stop_at_goal`); a second stop rule would need a clear owner decision.
- **Trophies per hour**: the History cards already show trophies by hour.
- **Alerts to webhook, ntfy or healthchecks**: network features outside the
  local-only rule.
- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **Discord / Telegram remote and multi-instance farms**: network features
  and extra instances outside the local-only, low-CPU rule.

## Sources

- https://github.com/PylaAI/PylaAI
- https://github.com/as9p/brawlfarm
- https://github.com/CodeBanana69/Pyla-RL
- https://github.com/sonREvenge/Alyp
- https://github.com/myddxyz/brawlindustry
- https://github.com/topics/brawlstars
- https://brawlzone.net
