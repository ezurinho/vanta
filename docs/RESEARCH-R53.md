# Research for round 53

Date: 2026-12-13.

The three ideas below come from public packaging and chart guidance. Each one
uses data or a build VANTA already has. No new runtime dependency is needed.

## 1. Check that the packaged window really opens

Sources: PyInstaller, "Using PyInstaller"
<https://pyinstaller.org/en/stable/usage.html> and "What PyInstaller Does and
How It Does It" <https://pyinstaller.org/en/stable/operating-mode.html>.

PyInstaller says a windowed one-file build has no console for standard
output, and the one-file bootloader unpacks to a temporary folder before the
program starts. A `--version` run proves the archive unpacks, not that Tk
maps a window. The build already runs the app's headless selftest; the release
workflow skipped it.

Idea: add `--ui-smoke`. It builds the same `App` a user gets, waits for Tk to
map the window, reads its real size, closes it, and returns a non-zero code
when no window appears. The Windows release workflow runs it on the built exe
before it publishes the asset. A second guard writes the traceback to
`startup-error.log` and shows a native message box, because a windowed build
has nowhere to print.

## 2. Draw a trend with gaps, not zeros

Sources: Department for Education, "Charts"
<https://design.education.gov.uk/design-system/patterns/charts> and Government
Analysis Function, "Accessible charts: a checklist of the basics"
<https://analysisfunction.civilservice.gov.uk/policy-store/charts-a-checklist/>.

The DfE pattern says a chart must not rely on colour alone, must include a
text version of the same information, and must separate bars so they can be
compared. The Analysis Function checklist asks for a text alternative that
serves the same purpose, such as a table or a written takeaway.

Idea: a 14-day win-rate line. A day with no decided match is a gap, not a
zero-rate day. The card header states this week against the previous week in
words, and a `table` button lists every day with matches, wins and rate. The
line uses one accent colour, a dashed 50% break-even rule, visible end labels
and a solid card, so no reading depends on colour alone.

## 3. Compare two equal windows

Source: Office for National Statistics, "Simple comparisons: Bar chart"
<https://service-manual.ons.gov.uk/data-visualisation/chart-types/bar-charts>.

The ONS guidance says a comparison chart starts at zero and uses a logical
order. Two seven-day windows are the same length, so the difference between
them is a rate in percentage points, not a raw count that a busy week can
inflate.

Idea: the trend card compares the last seven local days with the seven before
them. It reports both rates and the point change. A window with no decided
match says so instead of showing 0%, and the match count is printed beside
the rate so a small sample is visible.

## What this round did not change

The live route is still unproven on a real device. The new card reads saved
logs. It does not start a match, send input or read a live frame.
