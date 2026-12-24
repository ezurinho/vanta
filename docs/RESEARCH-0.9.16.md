# Research for round 0.9.16

Date: 2026-12-23. Scope: what a farm bot still misses after 0.9.15, with the
focus on how other bots raise the whole roster and on the trophy data already
sitting in the farm ledger.

Sources read: brawlfarm's README and source (`farmplan.py`, `scheduler.py`:
ladder mode raises the whole roster evenly, one 100-trophy tier at a time,
farming the lowest brawler toward the next tier above the current minimum up
to a goal; prestige mode takes one brawler to 1000 at a time; the stats page
has a trophy chart, a day table and CSV export; alerts go to webhook, ntfy or
healthchecks; never-spend rails and shadow mode), borabrawl / Pyla-RL's README
(aimbot, dodgebot, analog joystick, teammate follow, fog escape, wall unstuck,
trophy tracking, farm plan queue, Push All 1k, API autofill, multi-instance,
performance profiles, update pill, EN/RU UI, Discord and Telegram remote),
BrawlBot's README (session tracking with trophy deltas, trophies per hour,
milestones every 1k and per-brawler 250/500/750/1000/1250/1500), PylaAI's
README (Flask dashboard, brawler queue, profiles, match history, optional
Discord bot), Alyp's README (Brawlers page goals, playstyle import, API roster
load, profile import/export), brawlindustry's README (session stats, trophy
observer that tracks trophies gained and lost per brawler across sessions) and
BrawlZone's stats site. VANTA's own code was read for the farm plan, the plan
CLI, the Brawlers page targets row, the farm ledger and the History cards.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Ladder plan | brawlfarm's ladder mode raises the whole roster evenly, one tier at a time, farming the lowest brawler toward the next tier above the current minimum. | VANTA had `push all` (every known brawler straight to 1000) and a per-brawler `plan` button, but no way to raise the whole roster one step at a time. A 100-trophy brawler and a 900-trophy brawler both got the same 1000 target. |
| Trophies by brawler | brawlindustry's trophy observer tracks trophies gained and lost per brawler across sessions; BrawlBot tracks trophy deltas per brawler; brawlfarm's stats page has a trophy chart. | The farm ledger already stored `brawler` and `trophy_delta` on every match row, and History showed trophies by hour and by weekday, but never which brawler gained or lost the trophies. |
| Push all with unknown names | brawlfarm never guesses a count it did not read. | `push all` with a stats file that held only unknown names logged `every brawler is at 1000 or more` instead of `no trophies read yet`, because it checked the raw map instead of the known brawlers. |

## What we implemented

1. **Ladder plan** (`vanta/core/farmplan.py`, `vanta/core/plan_cli.py`,
   `vanta/ui/pages/brawlers.py`, `vanta/ui/i18n.py`):
   `ladder_target(trophies, cap=LADDER_CAP)` returns the next plan target
   above a count (0 -> 100, 100 -> 250, 250 -> 500, 500 -> 750, 750 -> 1000;
   300 -> 500, 600 -> 750, 900 -> 1000) and never passes the cap;
   `ladder_plan(trophies, cap=LADDER_CAP, limit=MAX_PLAN)` gives every known
   brawler under the cap its next target, lowest trophies first, up to
   `MAX_PLAN` rows, and returns `(plan, skipped)`. It uses only the plan's own
   targets (100, 250, 500, 750, 1000), so the plan validation, the farm loop,
   the live args and the share text stay the same. `python -m vanta plan
   --ladder [--target N]` builds the plan from the last grid read and prints
   it; `--target 500` caps the ladder at 500. The Brawlers page targets row
   gains a `ladder` button between `push all` and `clear plan`.
2. **Trophies by brawler** (`vanta/core/history_week.py`,
   `vanta/core/history.py`, `vanta/ui/pages/history_charts.py`,
   `vanta/ui/pages/history_cards.py`, `vanta/ui/pages/history.py`,
   `vanta/ui/i18n.py`): `trophy_brawler_rows(rows, now=None, days=7,
   limit=5)` totals the net trophies and matches of each brawler in the last
   7 days from the farm ledger, sorted by size of the move; `week_trophy_brawler_rows`
   reads the ledger. History gains a `trophies by brawler` card after
   `trophies by weekday`: flat bars with gainers right in green and losers
   left in red, `+12 · 4 matches` beside each bar, and the top gainer in the
   header (`top Bull +12`).
3. **Push all fix** (`vanta/ui/pages/brawlers.py`): `push all` with only
   unknown names in the stats file now logs `no trophies read yet`.
4. **Tests** (`tests/test_round217.py`, 33 checks): the ladder target and
   plan (rounding, cap, unknown names, bad counts, display names, left out),
   the ladder CLI (plan text, cap, no trophies, all at the cap, left out, one
   choice, `--target` needs `--push-all` or `--ladder`), the trophy brawler
   rows (grouping, skipped rows, window, limit, unknown name, ledger read),
   the windowed ladder button (English, Spanish, all done, unknown names,
   1120x700 fit in three languages), the push all fix and the History card
   (bars, colours, header, empty state, packed on the page).

## What we did not do

- **Prestige mode** (one brawler to 1000 at a time): the `plan` button and
  `vanta plan --set bull=1000` already do this in one step.
- **Alerts to webhook, ntfy or healthchecks**: network features outside the
  local-only rule.
- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **Discord / Telegram remote and multi-instance farms**: network features
  and extra instances outside the local-only, low-CPU rule.
- **Milestones every 1k and per-brawler 250/500/750/1000**: the plan targets
  and the History cards already show progress; a separate milestone log
  would duplicate the ledger.
- **CSV export of the match history**: the Profile page already writes
  Markdown, CSV and HTML coach reports.

## Sources

- https://pypi.org/project/brawlfarm/
- https://github.com/as9p/brawlfarm
- https://github.com/CodeBanana69/Pyla-RL
- https://github.com/PylaAI/PylaAI
- https://github.com/sonREvenge/Alyp
- https://github.com/myddxyz/brawlindustry
- https://github.com/topics/brawlstars
- https://brawlzone.net
