# Research for round 55

Date: 2026-12-14.

The interface already has a Home week brief and a History stack. This round
adds one answer a player asks before pressing Start: how many matches do I
want today, and how close is that goal? The ideas below use the saved match
logs and the existing settings file. No runtime dependency is added.

Sources:

- Microsoft Learn, "Tips for designing a great Power BI dashboard"
  <https://learn.microsoft.com/en-us/power-bi/create-reports/service-dashboards-design-tips>.
  It asks for the important number on one screen, with context beside it,
  and for the eye to reach it first.
- Carbon Design System, "Progress bar" guidelines and accessibility
  <https://www.carbondesignsystem.com/building-blocks/core/components/progress-bar/guidelines>
  and <https://www.carbondesignsystem.com/building-blocks/core/components/progress-bar/accessibility>.
  A determinate bar is for a measurable goal; its label and status must be
  readable as words, not only as colour.
- Envy Design, "Goal progress UI design" (2026-11-14)
  <https://envydesign.jp/patterns/en/dashboard-goal>.
  A goal card names the target, the amount reached, the rate, the remaining
  work and the state. The mobile shape stacks those words above a full-width
  bar.

## 1. A daily match goal in the session strip

The Home strip already holds the mode, Start and Pause. Add one flat line
below that row: `daily goal`, the big `3 / 10`, the remaining `7 to go`, a
determinate 4 px bar and a `goal 10` button. The button cycles off, 5, 10, 20
and 50 matches. The value is saved in `settings.json` as `match_goal`, so it
survives a restart. The number is the decided matches of the local day from
the week brief the Home already reads; the new line adds no disk scan.

Why a match goal: VANTA is a session tool. The week brief says how the week
went; this line says what the current day still needs. It is visible before
Start and it does not need a new page.

## 2. Names for every state, and no invented zero

The line has six named states: reading history, history not readable, goal
off, no matches today, in progress and goal reached. The words carry the
state. The bar is support only, and the accent has at least 3:1 contrast on
the surface. A missing read shows a dash, not zero. When the goal is off, the
line still shows today's match count; it does not pretend a target exists.
The goal button is a normal focusable control; Space runs it, like every
other button in the app.

## 3. A narrow fallback that keeps the answer

Under 420 px the bar and the note go away first. The label, the big number and
the goal button stay, so the line still answers the question in the space an
embedder can give it. The desktop window keeps its 1120x700 floor; 360 px is
not a supported window for PANEL itself, but the new line has a tested fold
for a narrow host. The existing week brief uses the same rule for its cells.

## What this round did not change

The live route is still unproven on a real device. The goal reads saved logs.
It does not start a match, send input or read a live frame. The strategy,
sizing, costs and real order paths are untouched; VANTA is not a trading app.
