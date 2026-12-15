# Round 60: tilt guard, streaks and the session recap

Date: 2026-12-15

## Sources

1. BrawlTools, **Brawl Stars stats tracker**: session splits, streak totals and
   shareable recap cards are the features players ask for from a stats tool.
   <https://brawltools.gg/>
2. BrawlMetrics, **tracker and session summary**: shows win/loss runs and a
   short review after a session. <https://brawlmetrics.com/>
3. PylaAI, **playstyles and dashboard**: match history and playstyle telemetry
   beside the bot session. <https://github.com/PylaAI/PylaAI>
4. Nielsen Norman Group, **progress and status feedback**: a small persistent
   line beside the main control is enough; no modal and no new colour.
   <https://www.nngroup.com/articles/progress-indicators/>

## What changed

- `vanta/core/guard.py`: pure tilt rules over decided rows. The cap is 0, 2, 3
  or 5 losses in one sitting; a win or a gap longer than 30 minutes resets the
  run; damaged rows are ignored, never counted as losses. A break suggestion
  lasts 10 minutes.
- `vanta/core/streaks.py`: best win run, worst loss run and current run over
  decided matches.
- `vanta/core/recap.py`: seven-day plain-text recap built from `week_brief`,
  `summarize_brawlers`, `summarize_modes`, `goal_week` and `streak_stats`; saved
  as `recaps/recap-*.txt` and copied to the clipboard.
- `vanta/core/report.py`: `session_summary` (cap 5,000 rows, damaged and
  unreadable counted, draws and failed runs named), `summary_markdown` and
  `write_session_summary` writing `.md` and `.json`.
- `vanta/ui/pages/home.py`: tilt line in the goal area, fed from the 20 newest
  decided matches in `week_brief`.
- `vanta/ui/pages/settings.py`: `tilt_guard` row, persisted in settings.
- `vanta/ui/pages/history.py`, `history_cards.py`: `StreaksCard`, `copy recap`
  and `md summary` actions, logged with the saved path.
- Tests: `tests/test_guard_streaks_recap.py` (19 checks: pure logic and hidden
  root UI; no window is mapped).

## Not done

- No OCR read of the scoreboard, so the guard reads decided results from
  VANTA's own match logs.
- Real-device session not run on this machine by design (no visible windows).
