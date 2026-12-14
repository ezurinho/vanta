# Research for round 57

Date: 2026-12-14. Public sources only. VANTA stays a session tool.

## Sources

- Envy Design, "Goal progress UI design" (2026-11-14).
  <https://envydesign.jp/patterns/en/dashboard-goal>. It says a goal bar needs
  the pace to date and a written forecast; the remainder divided by the time
  left is the number a person can act on.
- Dashboardblocks, "Goals" block.
  <https://www.dashboardblocks.com/docs/blocks/goals>. The target block shows
  "how much a day is left to do", not only the percentage.
- FluxTime docs, "Goal forecasts".
  <https://www.fluxtime.io/docs/goal-forecasts>. It writes "Needs 2h 15m/wk to
  finish by Jul 2027" and keeps that need apart from the measured pace.
- BrawlTools Live. <https://live.brawltools.net/>. It treats a Brawl Stars
  session as a separate unit that starts with the first battle and ends after
  60 minutes without one, and shows session totals rather than career totals.

## Three ideas

### 1. Pace to the goal (chosen)

The goal line shows `3 / 10` and `7 to go`. It does not say whether seven more
matches still fit in the day. Add the required rate: `1.4/h to goal`. The
number is the remaining matches divided by the hours left before local
midnight. It is a requirement, not a forecast. A met goal, an off goal, an
unread history and a closed day each have a named state. The words hide first
at 420 px, like the note and the bar.

Why this one: it turns a passive count into the one number a player can act
on, and it uses the clock the page already has. No new scan and no network.

### 2. A session card (not built)

A card that starts with the first battle and ends after 60 quiet minutes,
with matches, wins, net trophies and duration. BrawlTools Live shows that
players read sessions, not only days. It is not built because the saved log
does not record a session boundary, and inventing one would be a second
state model.

### 3. A steady-pace marker on the bar (not built)

A tick on the goal bar at the share of the day already gone, so the fill and
the tick can be compared. Envy Design uses this "pace to date" marker. It is
not built because the 4 px bar is too thin for a second mark at 1120 px, and
the written rate already carries the answer.

## What this round did not change

The live route is still read-only from the page. The pace reads the saved
match count the Home already has. It does not start a match, send input or
read a live frame.
