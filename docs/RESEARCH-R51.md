# Research for round 51

Date: 2026-12-13.

These three ideas come from public design and data-visualization guidance. Each
one fits the saved data VANTA already has. No new service or runtime dependency
is needed.

## 1. Draw the time below the peak

Source: Plotly, "Drawdown Charts: A Complete Guide with 11 Examples"
<https://plotly.com/blog/drawdown-chart-guide>

The guide recommends two linked views: an equity curve with its running peak,
then an underwater view below zero that shows how deep and how long each fall
lasted. It also asks for the maximum fall to carry dates.

VANTA already stores the running peak and the daily drawdown. A new underwater
card can show one flat bar per recorded day, the deepest fall, the longest
underwater run and the current run. A missing day stays a gap. This is a real
chart from the farm ledger, not a decoration.

## 2. Give every chart a text summary

Source: U.S. Web Design System, "Data visualizations"
<https://designsystem.digital.gov/components/data-visualizations>

The guidance says a chart must not be the only carrier of its data. It asks for
a short text summary and an accessible data table, and says labels, units and
scales must be explicit.

The new card will state the number of recorded days, underwater days, longest
run and current run in its header. The chart will label the peak line, the
deepest fall and the first and last day. This gives a reader a text answer even
when the canvas cannot speak. Existing charts keep their labels and empty
states.

## 3. Make the doctor name the next action

Source: GOV.UK Design System, "Error message"
<https://design-system.service.gov.uk/components/error-message>

The component guidance asks for plain words, a clear cause and a next step. It
warns against codes, jargon and vague "invalid" text.

The Check my setup screen already names five facts. It will gain one headline:
"Setup ready." when the game link is complete, or "Action needed: N checks."
when it is not. It will also gain a Copy report button and the Escape key to
close. The report is still read-only. A unit test covers the headline so the
wording cannot drift.
