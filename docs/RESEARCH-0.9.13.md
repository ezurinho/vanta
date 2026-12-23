# Research for round 0.9.13

Date: 2026-12-23. Scope: what the roster and the farm plan still miss after
0.9.12.

Sources read: PylaAI's README (screen-only bot, local Flask dashboard with a
brawler queue, profiles and match history, optional Discord bot, free v0.8
models and closed v0.9+ models), PylaAi-XXZ's README (brawler selection
window with API trophy autofill, Push All 1k that sorts the in-game brawler
menu by least trophies and builds a queue for every known brawler under 1000,
recovery features, Discord webhook), brawlfarm's README (ladder and prestige
farm modes, session scheduler, local panel with a farm plan, never-spend
rails, shadow mode), Alyp's README (Brawlers page where you add a brawler
and set a goal, queue start from the dashboard, playstyle import, API roster
load) and BrawlZone's stats site. Pyla-RL's Push All 1k was read in the
earlier round; its raw README now returns 404. VANTA's own code was read for
the Brawlers page, the brawler roster, the farm plan and the plan CLI.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Roster search | PylaAI, Pyla-RL and Alyp pick brawlers from a list or a queue builder; brawlfarm's panel has a farm plan. | The Brawlers page drew all 109 cards in one scrolling grid with no way to find one: the player had to scroll and read every card. |
| Push all from the command line | Pyla-RL and PylaAi-XXZ have Push All 1k as a one-click action. | 0.9.12 added the `push all` button on the Brawlers page, but `python -m vanta plan` could only set, clear, remove, sort, export or import a plan. A script or the night daemon setup could not build the plan from the last grid read. |

## What we implemented

1. **Roster search** (`vanta/core/brawlers.py`, `vanta/ui/pages/brawlers.py`,
   `vanta/ui/i18n.py`): `search_roster(roster, query)` matches every word
   against a brawler's name, id and role, ignoring case, accents and
   punctuation; an empty query returns every brawler in its own order. The
   Brawlers page header gains a search field, a count label and a `clear`
   button on its right side. Typing filters the cards as you type, re-grids
   only the matches, shrinks the scroll region to them and says `N of 109`
   (or `no brawler matches`). A query that matches nothing shows `no brawler
   matches · try another name` under the header. The `clear` button or Esc
   empties the field and shows every card again. The field sits on the header
   line, so the grid keeps its five whole rows at the 1120x700 window. The
   labels are in Spanish, English and Portuguese.
2. **Push all CLI** (`vanta/core/plan_cli.py`): `python -m vanta plan
   --push-all` reads the last grid trophies with
   `farmstats.read_grid_trophies(stats_paths())`, builds the plan with
   `farmplan.push_all_plan` and saves it. It prints the plan text and, when
   the 12-row queue is full, how many known brawlers were left out. With no
   trophies read yet it exits 1 with `no trophies read yet`; when every known
   brawler is at 1000 or more it exits 1 with `every brawler is at 1000 or
   more`. `--push-all` is one choice like `--set` or `--clear`.
3. **Tests** (`tests/test_round214.py`, 17 checks): `search_roster` empty
   query, name, id and role matches, every word must match, case, accents
   and punctuation, unknown query and `resolve`; the plan CLI push all from
   a stats file, the left-out count, no trophies, every brawler done and the
   one-choice error; and the windowed search field filtering and clearing,
   role matches in ranked order, a mode change, Esc, Spanish labels, the
   scroll region and the 1120x700 layout.

## What we did not do

- **API trophy autofill**: needs an API token and network calls; VANTA stays
  local and reads the screen.
- **Discord / Telegram remote and webhooks**: network features outside the
  local-only rule.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **AFK-teammate avoidance**: needs teammate state reads VANTA does not have.
- **Emulator recycle by memory**: MuMu stays closed on the owner's PC while
  the crew works, and the daemon already restarts MuMu after two failures.
- **Daily wins presents and Buffies**: needs a reward calendar and OCR on
  daily screens; not enough evidence in the captures.
- **Battery stop and YouTube live**: phone-only and streaming features
  outside the desktop farm.

## Sources

- https://github.com/PylaAI/PylaAI
- https://github.com/xxz-888/PylaAi-XXZ
- https://github.com/CodeBanana69/Pyla-RL
- https://github.com/as9p/brawlfarm
- https://github.com/sonREvenge/Alyp
- https://brawlzone.net
