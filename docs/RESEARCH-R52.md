# Research for round 52

Date: 2026-12-13.

The three ideas below come from public chart and interface guidance. Each one
fits data VANTA already stores in its match logs. No new service or runtime
dependency is needed.

## 1. Compare modes on one zero-based scale

Source: Office for National Statistics, "Simple comparisons: Bar chart"
<https://service-manual.ons.gov.uk/data-visualisation/chart-types/bar-charts>

The guidance says a bar chart starts at zero, uses a logical category order,
and suits side-by-side comparison. A second page on ordering says to sort bars
by value when no natural order exists
<https://service-manual.ons.gov.uk/data-visualisation/guidance/ordering-in-charts>.

VANTA already saves the mode and the result of each match. A new History card
can group the last seven days by mode and draw one flat bar per mode. The bars
share a zero origin, so a longer bar is a higher win rate. The list is sorted
by matches, then wins: the mode a player uses most comes first. The card
header names the best rate once that mode has three decided matches. A draw, a
failed run and a missing mode are not counted.

## 2. Give the chart a text version on demand

Sources: Department for Education, "Charts"
<https://design.education.gov.uk/design-system/patterns/charts> and
U.S. Web Design System, "Data visualizations"
<https://designsystem.digital.gov/components/data-visualizations>

The DfE pattern says every chart needs at least one text version of the same
information. USWDS says a chart must not be the only carrier of its data and
asks for the underlying data in an accessible form.

The new mode card gets a `table` button. It opens a real row per mode with the
mode, matches, wins and win rate. The button is a normal focusable control:
Tab reaches it, Space or Return opens the table, and Escape closes it. The
header line above the chart also states the takeaway in words, so the card has
a short text answer even while the table is closed.

## 3. Draw once per resize burst

Source: "The tkinter Canvas Widget", Performance Issues
<https://ccia.ugr.es/mgsilvente/tkinterbook/canvas.htm>

The Tk canvas repairs a damaged rectangle on an idle task, and every item that
touches the rectangle is redrawn. A chart bound to `<Configure>` therefore
redraws its whole canvas for every step of a resize, even when the next event
makes that work stale. Batching the work is the documented pattern for canvas
updates.

The History charts now put a resize request in a small queue. A burst of events
schedules one idle callback, and that callback draws once for the final size.
The queue also cancels its callback when the chart is destroyed. A unit test
drives twenty requests through a fake widget and asserts one draw.

## What this round did not change

The live route is still unproven on a real device. These cards read saved
logs; they do not start a match, send input or read a live frame.
