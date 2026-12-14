# Research for round 54

Date: 2026-12-14.

The three ideas below come from public dashboard and accessibility guidance.
Each one uses data and widgets VANTA already has. No runtime dependency is
added.

## 1. Put the week answer where the eye lands first

Sources: Microsoft Learn, "Tips for designing a great Power BI dashboard"
<https://learn.microsoft.com/power-bi/create-reports/service-dashboards-design-tips>
and NHS Turas, "Dashboard layout"
<https://www.turasdesignsystem.nhs.scot/design/data-visualisation/data-dashboards/dashboard-layout>.

Microsoft says a dashboard should tell its story on one screen and that the
most important information belongs at the top left, with a card to make a
number prominent. Turas says to show summary information before detail and
to make the main message readable without examining every chart.

Idea: Home gets one short `last 7 days` line under the ready pill. The rate
is the one 18 pt number; the record and net trophies are 9 pt support. The
line is before Start, so the first screen answers "how did the week go?"
before the player presses anything. The line does not add a second card
stack.

## 2. Keep the text, not only the colour

Sources: W3C, "Understanding Success Criterion 1.4.11: Non-text Contrast"
<https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast> and
"Understanding Success Criterion 2.4.13: Focus Appearance"
<https://www.w3.org/WAI/WCAG22/Understanding/focus-appearance>.

W3C asks for 3:1 contrast for the visual information that identifies a
control or a graphical object. A focus indicator also needs a visible change,
and the app already draws a two-tone ring on every drawn control.

Idea: the seven cells use green, red and a neutral surface for a quiet day.
They are never the only channel: the same line prints `4W · 2L`, `67%` and
`+38 cups`. The `history` button is a normal focusable `T.Button` with the
shared focus ring, so Tab reaches it and Space opens it. A screen reader
reads the words, not the cells.

## 3. Name the empty and failed states, and never invent a zero

Source: NHS Turas, "Designing a dashboard"
<https://www.turasdesignsystem.nhs.scot/design/data-visualisation/data-dashboards/designing-a-dashboard>.

Turas says to plan how a dashboard communicates loading, errors, zero values
and when no data is available, and to give numbers enough context.

Idea: the brief has three named states. It says `reading this week…` while
the read runs off the Tk thread. With no decided match it says `No decided
matches in the last 7 days.` and draws no fake cell. If the read raises, it
says `History is not readable.` and the button becomes `retry`. A missing
trophy ledger leaves the net blank instead of printing zero. A day with no
match is a gap, and a day with the same wins and losses is neutral, not a
loss.

## What this round did not change

The live route is still unproven on a real device. The brief reads saved
logs. It does not start a match, send input or read a live frame. The
desktop window keeps its 1120x700 floor; 360 px is not a supported window
width for this app.
