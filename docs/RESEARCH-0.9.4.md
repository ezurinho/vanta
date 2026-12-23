# Research for round 0.9.4

Date: 2026-12-23. Scope: what other Brawl Stars bots ship that VANTA still
lacks, and what the ban reports say about long sessions. Sources read:
as9p/brawlfarm README and PyPI page, PylaAI site (home, premium, FAQ) and
its `webui/services.py` and `stage_manager.py`, FelipeCagnin2007/borabrawl
README, the BotHub scheduling docs, the Brawl Stars ban-wave posts (October
2026 maintenance and ban wave, July 2024 mastery bot bans, July 2025 rldv1
ban wave) and a proxy guide's anti-ban advice.

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| Play in sessions with breaks | brawlfarm: "Session scheduler: play in sessions with breaks through the day instead of around the clock, on by default." BotHub: Gaussian break schedules, mean 45 min play / 8 min break. VANTA had a tilt guard (break after losses) and a session limit (stop for good), but no rest after a set time of play. |
| Never tap a spend button | brawlfarm: "never taps ACCEPT on a team invite, GET or Upgrade, EQUIP NOW, any shop buy button, the pass VAULT, or anything priced in gems; never blind-taps in the shop." VANTA's guard only knew price symbols, pass words, a green pay control under a dark modal and a dark sheet. |
| A farm plan queue with targets | PylaAI: "Add several brawlers to the queue and choose the trophy target for each one. PylaAI switches brawlers automatically whenever a target is reached." borabrawl: "Farm plan queue", "Push All 1k". PylaAI's `webui/services.py` stores `push_until`, `trophies`, `wins`, `type` and `win_streak`; `stage_manager.py` moves on when the value reaches `push_until`. VANTA rotated a list of brawlers but had no target per brawler and no plan in the UI. |
| The picked brawler must reach full auto | PylaAI and borabrawl play the brawler the player picked. VANTA's window passed `--brawler` but not `--brawlers`, so full auto always rotated the default `bull`. |
| A limit must be a limit | A session limit that fires on the first poll is worse than no limit: the user sets 60 minutes and the run stops after 200 ms. The deadline has to be compared with the clock. |

## What we implemented

1. **`vanta/core/breaks.py`**: `BREAK_EVERY = (0, 30, 45, 60, 90)`,
   `BREAK_MINUTES = 10`, `normalise_every`, `next_every` and `break_state`.
2. **Session controller** (`vanta/ui/ui_session.py`): `_break_at` and
   `_break_until` belong to the sitting; `_break_start` rests the chain for
   ten minutes and keeps the limit deadline; `_break_end` starts the next
   match when auto next is on; `_paint_break` shows `on break` on the pill,
   the rail, the session card and Home; Stop cancels a break.
3. **Session limit fix** (`vanta/ui/ui_session.py`): `_limit_stop` compares
   `_limit_at` with `time.monotonic()` and keeps the deadline while it is in
   the future. The limit check waits while a break is running.
4. **Never-tap words** (`vanta/core/purchaseguard.py`): `NEVER_TAP` matches
   ACCEPT, EQUIP NOW, UPGRADE, BUY, VAULT, GET and a gem price. A never-tap
   word cancels the touch; a vault or a gem price also stops the app like a
   pay sheet.
5. **Farm plan** (`vanta/core/farmplan.py`): `TARGETS = (0, 100, 250, 500,
   750, 1000)`, `normalise_plan`, `plan_names`, `plan_target`, `set_target`,
   `next_target_for`, `plan_summary`, `reached` and `next_brawler`.
6. **Brawlers page** (`vanta/ui/pages/brawlers.py`): a `plan` button beside
   the playstyle button cycles the picked brawler's target and saves
   `farm_plan`; the note line shows the plan with brawler names.
7. **Live route** (`vanta/ui/ui_live.py`, `vanta/core/live.py`,
   `vanta/core/farm.py`): `live_command` passes `--brawlers` with the picked
   brawler or the plan list and `--brawler-targets`; `FarmCycle` skips a
   brawler whose known grid trophies reached its target and stops without a
   retry when every target is done.
8. **Settings** (`vanta/core/resources.py`, `vanta/ui/pages/settings.py`):
   `break_every` and `farm_plan` defaults and cleaning; the `session breaks`
   row lives in advanced, like the tilt guard.
9. **Copy** (`vanta/ui/i18n.py`): the new labels and log lines in English,
   Spanish and Portuguese.
10. **Tests** (`tests/test_round205.py`, `tests/test_purchaseguard.py`):
    rules, settings round trips, farm cycle targets, live command, CLI
    targets, the break controller, the limit deadline, the Settings row and
    the Brawlers plan button.
