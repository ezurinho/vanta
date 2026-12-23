# Research for round 0.9.14

Date: 2026-12-23. Scope: what the farm plan and the live capture still miss
after 0.9.13.

Sources read: Pyla-RL's feature list (aimbot, dodgebot, analog joystick,
teammate follow and spacing, fog escape, wall unstuck, trophy tracking, farm
plan queue with build/sort/import/export, Push All 1k, Brawl Stars API
autofill, multi-instance, performance profiles Balanced/low-end/quality/
high-ips, update pill, EN/RU UI, Discord and Telegram remote), PylaAI's
README (screen-only bot, local Flask dashboard with a brawler queue,
profiles and match history, optional Discord bot, free v0.8 models and closed
v0.9+ models), PylaAi-XXZ's README (brawler selection window with API trophy
autofill, Push All 1k that sorts the in-game menu by least trophies, recovery
features, Discord webhook), brawlfarm's README and 1.1.0 release notes (Trio
Showdown farm, ladder and prestige modes, session scheduler, local panel with
a farm plan, stats page with a trophy chart and a day table, CSV export,
schedule override, never-spend rails, shadow mode), Alyp's README (Brawlers
page with a goal per brawler, queue start from the dashboard, playstyle
import, API roster load, profile import/export), brawlindustry's README
(session stats, trophy observer) and BrawlZone's stats site. VANTA's own code
was read for the farm plan, the plan CLI, the Brawlers page note, the
Settings rows, the live command and the capture flags.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Plan progress | brawlfarm's panel updates the session and plan figures as events arrive and lists the roster as a list; PylaAI and Alyp show the queue with each brawler's goal. | The Brawlers page note printed the plan text (`farm plan: Bull 500 · Piper 1000`) but never said how many rows were done or which brawler was next, even though `farm-stats.json` already holds the last grid trophies. |
| Push all target | PylaAI has Push All below target; brawlfarm's ladder mode raises the whole roster in 100-trophy tiers. | 0.9.13 added `vanta plan --push-all`, but the target was fixed at 1000: a player who wanted the roster at 500 or 750 could not ask for it. |
| Capture profiles | Pyla-RL ships Balanced, low-end, quality and high-ips presets. | The live route always read scrcpy at 720p, 60 fps and 4M. A slower machine had no preset to lower the stream, and a fast one had no preset to raise it. |

## What we implemented

1. **Plan progress** (`vanta/core/farmplan.py`,
   `vanta/ui/pages/brawlers.py`, `vanta/ui/i18n.py`):
   `plan_progress(plan, trophies, streaks=None, wins=None, matches=None)`
   returns `{"done": n, "total": m, "next": id or None}`. A brawler with no
   known count is not done yet, and the next brawler is the same one
   `next_brawler` picks. The Brawlers page note adds `N of M done` and
   `next: <name>` from the last grid read; when every row reached its target
   it says `N of N done`; with no trophies read yet the note stays as it was.
   The labels are in Spanish, English and Portuguese.
2. **Push all target** (`vanta/core/plan_cli.py`): `--target N` with
   `--push-all` builds the plan under 100, 250, 500, 750 or 1000 trophies.
   `--target` without `--push-all` exits 2 with `choose --target with
   --push-all`; a bad target exits 2 with `bad target: N (choose 100, 250,
   500, 750, 1000)`. The done message names the target (`every brawler is at
   500 or more`), and a stats file with only unknown names now says `no
   trophies read yet` instead of claiming every brawler is done.
3. **Capture profiles** (`vanta/core/performance.py`,
   `vanta/core/resources.py`, `vanta/ui/pages/settings.py`,
   `vanta/ui/ui_live.py`, `vanta/ui/i18n.py`): `PROFILES` holds balanced,
   low-end, quality and high-ips; `capture_args(profile)` returns the
   `--max-size`, `--max-fps` and `--bit-rate` flags (empty for balanced, so
   the engine defaults stay). Settings (advanced) has a `capture profile` row
   that cycles and saves `performance`; the live route passes the flags for
   the choice.
4. **Tests** (`tests/test_round215.py`, 21 checks): `plan_progress` empty
   plan, trophy rows, streak/wins/matches rows and the `next_brawler`
   agreement; the plan CLI push all target 500, 250, 1000, bad targets,
   `--target` without `--push-all`, the target-aware done message, unknown
   names and the left-out count; the profiles, `capture_args`, normalise and
   cycle, the settings round trip and the live command flags; and the
   windowed Settings row in English and Spanish, the Brawlers note progress
   in English and Spanish and the 1120x700 layout.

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
- https://github.com/myddxyz/brawlindustry
- https://brawlzone.net
