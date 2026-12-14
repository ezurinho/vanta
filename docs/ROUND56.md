# Round 56 research: the goal needs a history

Date: 2026-12-14. Public sources only. VANTA stays a session tool for the
built-in sandbox or an explicit emulator route.

## Sources

- Ian Li, Anind Dey and Jodi Forlizzi, "A Stage-Based Model of Personal
  Informatics Systems" (CHI 2013), section *Visualizing Streaks*. It says a
  streak is the time since the last failure to meet the goal, and that a
  glanceable count belongs on the home page.
  <https://v1.personalinformatics.org/docs/chi2013/willett.pdf>
- UI Patterns, *Streak Counter*. It asks for the count near the action that
  keeps it alive, in the unit of the behaviour, with the next step obvious.
  <http://ui-patterns.com/patterns/StreakCounter>
- Turas Design System, *Designing a dashboard*. It asks for headline
  information before detail, context beside a number, and planned loading,
  empty and error states.
  <https://www.turasdesignsystem.nhs.scot/design/data-visualisation/data-dashboards/designing-a-dashboard>
- Envy Design, *Goal progress UI design*. A goal card names the target, the
  amount reached, the state and the remaining work; the mobile shape stacks
  the words above a full-width bar.
  <https://envydesign.jp/patterns/en/dashboard-goal>

## Three ideas

1. **Goal streak (chosen).** The daily goal already shows today. Add the run
   of recent days that met the same goal: `2d at goal` or `no streak`. The
   Home already reads seven saved days for the week brief, so the count adds
   no scan and no request. A gap or a day under the target stops the run; an
   off goal has no streak; an unread history is a dash, not zero.
2. **Pace marker (not built).** A thin mark on the bar at the share of the
   day that has passed would say ahead or behind. It needs a clock rule per
   time zone and a new test for midnight, so it stays for a later round.
3. **Session receipt (not built).** A flat card after a live session with
   matches, win rate, net trophies and duration would close the run. The
   live route has no real-device session yet, so a receipt would be tested
   only on fixtures. It stays open.

## What ships

- `goal_streak` in `vanta/core/goal.py`, with tests for the trailing run, a
  gap, a day under the target, an off goal and an empty list.
- The streak word in the Home goal line. Under 420 px it gives way with the
  note and the bar; the number and the goal button stay.
- A sixth read-only row in **Check my setup**: `Goal streak`. It names the
  run, `goal off` or `not read yet`, and never a false zero.
