# Round 66: closing session summary, coach change notice and Profile trend

Date: 2026-12-16

## Sources

1. Brawl Planet, **Brawl Stars Tracker** (long-term win rates per brawler and
   battle history): a player's own matches are the useful sample.
   <https://www.brawlplanet.com/players>
2. Brawl Stats Analyzer, **Player statistics** (battle history, per-mode and
   per-brawler win rates, sample limits stated): rates need their sample.
   <https://www.brawl-stats.com/>
3. BrawlIQ, **Free Brawl Stars Stats Tracker** (win-rate trend and tilt
   detection): a trend line and a session-level summary are expected.
   <https://marcotcborges.github.io/brawliq/>
4. Brawlest, **Methodology** (every rate carries its sample; small samples
   are not a verdict): the trend waits for eight decided matches.
   <https://brawlest.com/methodology>

## What changed

- `vanta/core/coach.py`: `session_summary`, `session_summary_markdown`,
  `write_session_summary` (markdown + JSON, time per brawler) and
  `win_trend` (windows of four decided matches, delta, `enough` at two
  windows, `need` count).
- `vanta/ui/ui_session.py`: `run_rows` records each learned match of the
  run; `_finish` calls `update_coach_notice` after learning.
- `vanta/ui/ui_app_actions.py`: `finish_session_summary` writes the files,
  logs the path, saves `last_session_summary`; `update_coach_notice` stores
  `coach_seen` per mode and raises `coach_notice` when the pick changes;
  `dismiss_coach_notice` clears it; `set_playstyle` clears a matching notice.
- `vanta/ui/ui_app_lifecycle.py`: `_close` calls `finish_session_summary`
  before saving and destroying.
- `vanta/ui/ui_coach.py`: the Playstyles coach shows the changed-pick notice
  with `ok` to dismiss.
- `vanta/ui/pages/profile.py`: `TrendSpark` flat sparkline beside the form
  note, trend label (`trend old% -> new%` or `trend: N more`), and the last
  session line in the coach note.
- `vanta/ui/i18n.py`: new keys in es/en/pt for the notice, trend, last
  session and logs.
- Tests: `tests/test_coach.py` (2 new), `tests/test_ui_app.py` (3 new).
  Headless slice 2779, full suite 3007 (228 Tk-window).

## Limits

- The session summary covers matches recorded in this app run; earlier
  sessions stay in History and the coach report.
- The trend uses the last 24 decided matches kept by `Learning` (windows of
  four, up to six points); fewer than eight decided matches shows the
  remaining count, not a trend.
- No visible window was opened: tests use hidden Tk and renders use the
  private desktop capture script.
