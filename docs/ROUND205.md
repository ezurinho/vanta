# Round 205: session breaks, never-tap words and the farm plan queue

## What changed

- `vanta/core/breaks.py`: new pure module. `BREAK_EVERY = (0, 30, 45, 60,
  90)`, `BREAK_MINUTES = 10`, `normalise_every`, `next_every` and
  `break_state` (interval, time left, due, ratio).
- `vanta/ui/ui_session.py`: the session controller owns `_break_at` and
  `_break_until`. `_break_start` rests the chain for ten minutes, logs
  `break time · 10 min rest · starts again after it`, keeps the sitting's
  limit deadline and paints `on break` on the pill, the rail, the session
  card and Home. `_break_end` logs `break over · session starts again` and
  starts the next match when auto next is on. Stop cancels a break. The
  limit check waits while a break is running.
- `vanta/ui/ui_session.py`: `_limit_stop` now compares `_limit_at` with
  `time.monotonic()`. Before this round the first poll after Start stopped
  the sitting at once, because the deadline was never compared with the
  clock.
- `vanta/core/purchaseguard.py`: `NEVER_TAP` matches ACCEPT, EQUIP NOW,
  UPGRADE, BUY, VAULT, GET and a gem price (`80 GEMS`). A never-tap word
  cancels the touch; a vault or a gem price also stops the app like a pay
  sheet.
- `vanta/core/farmplan.py`: new pure module. `TARGETS = (0, 100, 250, 500,
  750, 1000)`, `normalise_plan`, `plan_names`, `plan_target`, `set_target`,
  `next_target_for`, `plan_summary`, `reached` and `next_brawler`.
- `vanta/ui/pages/brawlers.py`: the pick card gains a `plan` button beside
  the playstyle button. It cycles the picked brawler's target and saves
  `farm_plan`; the note line shows the plan with brawler names.
- `vanta/ui/ui_live.py`: `live_command` passes `--brawlers` with the picked
  brawler (or the plan list) and `--brawler-targets` for a plan. Before this
  round full auto always rotated the default `bull`.
- `vanta/core/live.py`: `--brawler-targets A=500,B=1000` parses and checks
  the targets before any capture and passes them to `FarmCycle`.
- `vanta/core/farm.py`: `FarmCycle(targets=...)` cleans the targets to its
  own brawlers; `_pick_name` skips a brawler whose known grid trophies
  reached its target; `_plan_done` stops the cycle without a retry when
  every target is done. `FarmPolicy.retry_failures` is the switch the live
  loop already reads.
- `vanta/core/resources.py`: `break_every` (0, 30, 45, 60, 90) and
  `farm_plan` defaults, load cleaning and save cleaning.
- `vanta/ui/pages/settings.py`: the `session breaks` row cycles off, 30, 45,
  60 and 90 minutes and saves `break_every`. It lives in advanced, like the
  tilt guard; the simple note names it.
- `vanta/ui/i18n.py`: `state.break`, `log.break_start`, `log.break_end`,
  `settings.break`, `settings.break_hint`, `settings.break.off`,
  `settings.break.set`, `brawlers.plan_off`, `brawlers.plan_set` and
  `brawlers.plan_note` in English, Spanish and Portuguese.
- `tests/test_round205.py`: 25 checks. `tests/test_purchaseguard.py`: 5 new
  checks for the never-tap words.
- Version 0.9.4 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, UI, RESEARCH-0.9.4 and this file.

## Why

The round looked at what other Brawl Stars bots ship and what the ban waves
say. brawlfarm plays in sessions with breaks and never taps a spend button;
PylaAI and borabrawl keep a farm plan queue with a trophy target per brawler
and play the picked brawler. VANTA had a tilt guard and a session limit but
no rest after a set time of play, a purchase guard that only knew pay
sheets, and full auto that always rotated `bull`. The limit also stopped the
sitting on the first poll instead of at its deadline.

## Checks

- `python -m ruff check .` clean.
- `python scripts/headless_suite.py`: headless suite OK.
- Windowed: `tests.test_round205` (25), `tests.test_round203`,
  `tests.test_ui_mode`, `tests.test_guard_streaks_recap`,
  `tests.test_ui_updates_fit` green.
- `tests.test_docs_numbers`, `tests.test_release_doc`, `tests.test_i18n`,
  `tests.test_brand` and `tests.test_round198` green.
