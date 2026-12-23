# Research for round 0.9.11

Date: 2026-12-23. Scope: what the farm still misses after 0.9.10.

Sources read: PylaAI's README, `webui/services.py`, `stage_manager.py` and
premium page (queue entries with `type` in `trophies` or `wins`, `push_until`,
`trophies`, `wins`, `win_streak`; win-streak targets, frozen screen restart,
Push All below target, API trophy sync, multi-instance, game mode recovery,
emulator delay test, session stats, Discord and Telegram, daily wins presents
and Buffies, five languages), Pyla-RL's README (farm plan queue, Push All 1k,
API autofill, multi-instance, performance profiles, F8 pause, feed recovery
restarting scrcpy, idle dialog, update pill, Discord and Telegram remote),
brawlfarm's README (ladder and prestige modes, session scheduler, alerts
webhook / ntfy / healthchecks, emulator recycle, local panel, stats CSV,
never-spend rails), Alyp's README (Trophies, Matches and Wins targets per
brawler, per-brawler playstyles, power saver, `.pyla` import up to 1 MiB,
Debug benchmark, portable install) and brawlindustry's README (Discord
control, session stats, trophy observer, star drop long press). VANTA's own
code was read for the farm plan, the farm cycle, the live CLI, the window
command, the night daemon, the Brawlers page and the i18n table.

## What the other bots and the code showed

| Gap | What the sources show | What VANTA did before this round |
| --- | --- | --- |
| Wins targets | Alyp sets a Wins target per brawler; PylaAI's queue entry has `type: wins` with a `wins` count. | The farm plan only had trophy and win-streak targets (`bull=500`, `piper=w3`). A player who wanted N wins on a brawler had no target for it. |
| Matches targets | Alyp sets a Matches target per brawler next to Trophies and Wins. | There was no matches target at all; the ledger already kept every decided match per brawler, but the plan never read it. |
| Plan text and commands | Both bots show the target kind in the queue and pass it to the farm. | `plan_text`, `plan_summary`, the plan CLI, the window command and the daemon only knew trophies and streaks. |

## What we implemented

1. **Wins and matches targets** (`vanta/core/streaks.py`,
   `vanta/core/farmplan.py`, `vanta/core/farm.py`, `vanta/core/live.py`,
   `vanta/ui/pages/brawlers.py`, `vanta/core/plan_cli.py`,
   `vanta/ui/ui_live.py`, `scripts/farm_daemon.py`): `WINS` holds off, 5,
   10, 25 and 50; `MATCHES` holds off, 10, 25, 50 and 100. A plan row with
   `kind: wins` or `kind: matches` is written `carl=wins10` or
   `shelly=matches25` in plan text and `--brawler-targets`; `parse_plan_text`
   reads `wins10` and `matches25` and refuses `wins4`, `wins0`, `matches5`
   and `matches0`. `brawler_totals` counts wins and decided matches over the
   ledger rows (dicts or objects): `win` and `victory` count as a win and a
   match, `loss`, `defeat` and `draw` count as a match, an unknown result is
   skipped. `FarmCycle` takes `wins` and `matches`; a streak target wins over
   wins, matches and trophies for the same brawler, and wins and matches win
   over trophies. `_pick_name` keeps a brawler until its total wins or
   decided matches reach the target, then skips it; a loss still counts as a
   match and never takes a win away. The Brawlers page gains a second row
   with `wins` and `matches` buttons that cycle the picked brawler's target;
   the plan note writes `Carl wins 10` and `Shelly matches 25`, and
   `python -m vanta plan` prints `carl wins 10`.
2. **Plan text helpers** (`vanta/core/farmplan.py`): `plan_row_text` and
   `target_arg` are the one place that turns a row into text or a
   `--brawler-targets` item, so the Brawlers note, the plan summary, the plan
   CLI, the window command and the daemon all print the same words.
3. **Tests** (`tests/test_round212.py`, 22 checks): the wins and matches
   cycles and damaged values, `brawler_totals` over dicts and objects, plan
   normalise / text / summary / row text / target arg / kind / set / next /
   reached / next_brawler / sort, later row replaces the kind, bad wins and
   matches, `FarmCycle` cleaning, priority, skip, loss and finished plan,
   live target parsing and CLI refusal, window and daemon commands, plan CLI
   set / remove / export / import, the windowed Brawlers buttons, the plan
   note and the second row fitting the hero at 1120x700 in English and
   Spanish.

## What we did not do

- **Push all 1k**: VANTA does not keep a full owned-brawler list with
  trophies, so it cannot queue every brawler under 1000 without guessing.
- **Brawl Stars API trophy autofill**: needs an API token and network calls;
  VANTA stays local and reads the screen.
- **Daily wins presents and Buffies**: needs a reward calendar and OCR on
  daily screens; not enough evidence in the captures.
- **Emulator recycle by memory**: MuMu stays closed on the owner's PC while
  the crew works, and the daemon already restarts MuMu after two failures.
- **Discord / Telegram remote and webhooks**: network features outside the
  local-only rule.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **AFK-teammate avoidance**: needs teammate state reads VANTA does not have.

## Sources

- https://github.com/PylaAI/PylaAI
- https://github.com/PylaAI/Pyla-RL
- https://github.com/as9p/brawlfarm
- https://github.com/myddxyz/brawlindustry
- https://github.com/sonREvenge/Alyp
