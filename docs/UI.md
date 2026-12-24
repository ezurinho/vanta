# The interface: one flat, quiet theme

## Round 217: ladder plan and trophies by brawler

The Brawlers page targets row gains a `ladder` button between `push all` and `clear plan`. It reads the last grid trophies and fills the farm plan with the next target above each brawler's trophies, lowest first, and logs `ladder plan built · N brawlers` (or `· N left out` when the plan is full). With every brawler at 1000 or more it logs `every brawler is at 1000 or more`, and with no trophies read yet `no trophies read yet`. The labels are `ladder` in English, `escalera` in Spanish and `escada` in Portuguese; the row still fits the hero at 1120x700 in all three.

History gains a `trophies by brawler` card after `trophies by weekday`. It shows the top five brawlers by size of the net trophy move in the last 7 days from the farm ledger as flat bars: gainers go right in green, losers go left in red, and each row prints `+12 · 4 matches` beside the bar. The header says `net trophies · last 7 days · top Bull +12` when there is a positive row, and with no rows the card says `No trophy rows in the last 7 days.`

## Round 216: backup file and clear plan

Settings (advanced) gains `export backup` and `import backup` buttons in the data card: export writes `vanta-backup-YYYYMMDD-HHMMSS.json` to the logs folder and logs the path; import opens a file picker, restores the settings, the learning and the playstyle options, reloads the settings and the learning, and logs `backup restored · restart to apply all`. A file that is not a VANTA backup logs `bad backup: ...` and changes nothing. The Brawlers page targets row gains a `clear plan` button that empties the farm plan and logs `plan cleared · N brawlers`; with no plan it logs `no plan to clear`. The labels are `export backup` / `import backup` / `clear plan` in English, `exportar copia` / `importar copia` / `borrar plan` in Spanish and `exportar cópia` / `importar cópia` / `apagar plano` in Portuguese.

## Round 215: plan progress and capture profiles

The Brawlers page note now shows how far the farm plan got from the last grid read: `farm plan: Bull 500 · Piper 1000 · 1 of 2 done · next: Piper`. When every row reached its target it says `2 of 2 done`, and with no trophies read yet the note stays as it was. Settings (advanced) gains a `capture profile` row that cycles balanced, low-end, quality and high-ips; the labels are `equilibrado`, `bajo consumo`, `calidad` and `más fps` in Spanish and `equilibrado`, `baixo consumo`, `qualidade` and `mais fps` in Portuguese.

## Round 214: roster search

The Brawlers page header gains a search field on its right side, beside a `clear` button and a count label. Typing filters the 109 cards by name, id or role as you type, ignoring case, accents and punctuation; the count says `16 of 109`, and a query that matches nothing shows `no brawler matches · try another name` under the header. The `clear` button or Esc empties the field and shows every card again. The field sits on the header line, so the grid keeps its five whole rows at the 1120x700 window. The labels are `search` / `clear` in English, `buscar` / `limpiar` in Spanish and `buscar` / `limpar` in Portuguese.

## Round 213: push all

The Brawlers page pick card gains a `push all` ghost button in the targets
row beside `wins` and `matches`. It reads the last brawler trophy counts from
`farm-stats.json` and fills the farm plan with every known brawler under 1000
trophies, lowest first, up to the 12-row queue. The log says
`plan built · N brawlers`, or names how many known brawlers were left out
when the queue is full; with no trophies read yet it says `no trophies read
yet` and leaves the plan alone. The label is `push all` in English and
`subir todos` in Spanish and Portuguese.

## Round 212: wins and matches targets

The Brawlers page pick card gains a second row under the plan tools: an
`other targets` hint and two ghost buttons, `wins` and `matches`. `wins`
cycles off, 5, 10, 25 and 50 wins; `matches` cycles off, 10, 25, 50 and 100
matches. Both save the picked brawler in `farm_plan` with `kind: wins` or
`kind: matches`, and the plan note writes `Carl wins 10` and
`Shelly matches 25`. The `plan` button shows `plan off` while the row is a
wins or matches target, and the `streak` button shows `streak off`; a wins
or matches target replaces a trophy or streak row for the same brawler. The
labels are in Spanish, English and Portuguese (`victorias 5`,
`partidas 10`, `otras metas`).

## Round 211: win-streak targets and farm hours

The Brawlers page pick card gains a `streak` ghost button beside `plan`. Its
label is `streak off` or `streak N` and it cycles off, 2, 3, 5 and 10 wins for
the picked brawler, saving the row with `kind: streak`; the plan button shows
`plan off` while the row is a streak target. The plan note writes `Bull w3`
for a streak row, and `python -m vanta plan` prints `bull w3`.

Settings (advanced) gains a `farm hours` row under `trophy stop`. Its ghost
button cycles `always on`, `22:00-06:00`, `23:00-07:00`, `00:00-08:00`,
`01:00-09:00` and back, and saves `farm_hours` at once. The hint says `The
night daemon only plays inside this local-time window`. Simple hides the row
with the other fine rows.

## Round 210: trophy stop and plan sort

Settings (advanced) gains a `trophy stop` row under `session breaks`. Its
ghost button cycles `trophy stop off`, `stop at -10`, `stop at -20`, `stop at
-30`, `stop at -50` and back, and saves `trophy_stop` at once. The hint says
`Stop the sitting after losing this many trophies`. Simple hides the row with
the other fine rows.

The Brawlers page pick card gains a `sort plan` ghost button beside `paste
plan`. It orders the saved plan by target, lowest first, refreshes the card
and logs `plan sorted · N brawlers`; an empty plan logs `no plan to sort`.
The label and both log lines are in Spanish, English and Portuguese.

## Round 209: share the farm plan

The Brawlers page pick card gains two small ghost buttons beside `plan`:
`copy plan` and `paste plan`. Copy puts the saved plan on the clipboard as
one plain line (`bull=500, piper=1000`) and logs `plan copied · 2 brawlers`;
an empty plan logs `no plan to copy`. Paste reads the same line, accepts ids
or display names (`8-Bit=500`), saves the plan and refreshes the card, and
logs `plan pasted · 2 brawlers`. A bad line logs `bad plan · ...` and leaves
the saved plan alone; an empty clipboard logs `the clipboard has no plan`.
The three labels and five log lines are in Spanish, English and Portuguese.

## Round 205: session breaks, never-tap words and the farm plan

Settings (advanced) gains a `session breaks` row under `stop at daily goal`.
Its ghost button cycles `breaks off`, `break every 30 min`, `break every 45
min`, `break every 60 min`, `break every 90 min` and back, and saves
`break_every` at once. The hint says `Rest 10 min after that much play, then
start again`. Simple hides the row with the other fine rows, and the `more
settings` note names breaks beside the tilt guard and the data folders.

While a break runs, the top pill, the rail, the session card and Home say
`on break`; the log reads `break time · 10 min rest · starts again after it`
and later `break over · session starts again`. The Start button is the way
out of a break: pressing it starts a new sitting at once.

The Brawlers page pick card gains a `plan` button beside the `playstyle:`
button. It cycles the picked brawler's trophy target: `plan off`, `plan
100`, `plan 250`, `plan 500`, `plan 750`, `plan 1000` and back, and saves
`farm_plan` at once. When a plan exists, the card's note line reads `farm
plan: Bull 500 · Piper 1000` with the brawlers' names instead of the default
sentence.

## Round 204: simple and advanced workspace

The header's `simple`/`advanced` pill is now a two-side switch (`T.Segmented`):
a rounded track with both labels visible, a copper thumb under the active side
and a 16 ms slide when the choice changes. Clicking a side, or Left/Right on
the focused switch, changes the workspace and saves `ui_mode`; the next start
restores it. The switch keeps the 24 px header height and fits beside
`commands`, `updates` and the status chip at the 1120 px minimum.

Simple (default) keeps Home, Dashboard, Queue, Settings and Updates. In
Settings the session card drops the record toggle and the tilt guard row, and
the right column drops the engine card and the data folders; a `more settings`
card takes their place with one sentence and a `switch to advanced` button.
On Updates the `Check my setup` button is hidden. Advanced shows every page
and every row. The Settings fold logic counts only the rows and panels the
current mode shows, so both modes fit 1120x700 at 100% and 150%; the pending
About fit job is cancelled on destroy so a closed window prints no Tcl error.

## Round 203: panic key, session limit and playstyle import

Home's goal line keeps its two rows. The second row (the week cells, the
week note and the tilt guard) now ends on the right with the `Ctrl+Alt+S`
keycap and `stop`, then the `limit` button. The button cycles `limit off`,
`limit 30 min`, `limit 60 min`, `limit 120 min` and `limit 240 min` and
saves `session_limit` at once. Under 420 px the whole second row still gives
way first, so the number and the goal button stay. The keycap is a hint, not
a control: the chord works from any window.

The Playstyles page header gains an `import` button with the new `plus`
icon, beside `reload` and `open folder`. It opens the file dialog for a
`.pyla` file; the imported file lands in the user playstyles folder under a
free name and the list reloads. The header keeps one line at the 1120 px
minimum: the sentence still has 287 px of its own.

## Round 55: the daily goal in the session card

The Home strip now carries one flat goal line under the mode and Start row.
It is not a second card: the target belongs to the session the button starts.
The line shows `daily goal`, a 18 pt `3 / 10`, the remaining words, a 4 px
determinate bar and a ghost `goal 10` button at the right. The button cycles
off, 5, 10, 20 and 50, and saves the choice as `match_goal` in the settings
file. The line reads today's decided matches from the same `week_brief` that
feeds the seven-day cells; it adds no folder scan.

The states are named, not inferred from colour: `reading history…`,
`history is not readable`, `goal off`, `no matches today`, `7 to go` and
`goal reached`. A missing read is a dash. The bar is a flat accent fill on a
`SURFACE3` track and turns `OK` at the goal; the value and note carry the
same answer. The button is the existing focusable `T.Button`, so Tab reaches
it and Space runs it. Under 420 px the bar and note go first; the label, the
number and the button stay.

The line lives in `vanta/ui/pages/home.py` (`GoalLine`) and the rules in
`vanta/core/goal.py`. The settings key is in `vanta/core/resources.py` and
the copy in `vanta/ui/i18n.py`. The desktop window keeps its 1120x700 floor;
360 px is not a supported window width for this app.

## Round 54: the week brief on Home

Home keeps its one hero, one strip, one band and one rail. The hero's copy
now carries a `last 7 days` line under the ready pill. It is one row: the
8 pt eyebrow, seven flat day cells, the 18 pt win rate, the 9 pt record and
the net trophies, and a 24 px `history` button at the right. A 1 px
`LINE_SOFT` rule separates it from the status pill. Nothing glows and no
cell casts a shadow.

The seven cells are one per local day, oldest to newest. Green is a winning
day, red is a losing day, a neutral surface is a day with no decided match
or an even split. The cells are support only: the same line states the
record and the rate, and the button is a normal focusable control with the
shared two-tone ring. The strip gives way under 420 px; the words stay.

The line has three states. `reading this week…` is the loading state. `No
decided matches in the last 7 days.` is the empty state and draws no cell.
`History is not readable.` is the error state; the button says `retry` and
runs the same read again. A missing trophy ledger leaves the net blank, not
zero. The read runs through `PageJobs`, so the Tk thread never waits for the
logs.

The desktop window keeps its 1120x700 floor. At 360 px the app is not a
supported window; an embedder that gives the line less room loses the cells
first. The measured layout at 1120x700 leaves the rail 60 px above the
bottom edge.

The line lives in `vanta/ui/pages/home.py` (`WeekBrief`) and reads
`vanta/core/history_week.py` (`week_brief`). The palette, type and spacing
are the existing tokens; no new colour or font size was added.

## Round 53: the 14-day trend

History gained a `win rate trend` card between `win rate by weekday` and
`win rate by mode`. It is one flat line over the last 14 local days. A day
with a decided match is a point; a day without one is a gap, so the line
breaks instead of falling to a false zero. The only rule is a dashed 50%
line, because break-even is the reference a player reads. The last point is
ringed and labelled with its rate. The first and last dates sit under the
line.

The header states the two-week comparison in words: `this week 62% · prior
55% · +7 pts`. When the prior week has no decided match, it says `no prior
sample` and keeps the match count. The `table` button is the same focusable
control as the mode card; it lists every day, its matches, wins and rate,
and Escape closes it. A quiet day uses an em dash, not 0%.

The window smoke is not a page. `--ui-smoke` opens the real App, waits for
Tk to map it, reads its size and closes it. It is the check the release
workflow runs on the packaged exe.

## Round 52: the mode card and its table

History gained a `win rate by mode` card. It is a flat horizontal bar chart:
zero at the left edge, one bar per mode, the label at the left and the rate
plus match count at the right. The list is sorted by matches, then wins, so
the most played mode comes first. The bar of the best rate with at least
three decided matches uses the full accent; the other bars use the same accent
mixed towards the surface.

The card's header states the takeaway in words (`best Brawl Ball 67% · 12
decided`). Its `table` button is a normal focusable control; Space or Return
opens a text table with the same rows, and Escape closes it. This gives the
chart a text version without a second window.

The History page had outgrown its window: the card stack requested 2,546 px
in a 692 px list, so every card after the fourth was clipped. The list now
lives in a canvas viewport with the shared `ScrollRail`. The header and the
four totals stay fixed. The wheel scrolls only while the pointer is over the
list; Tab reaches the viewport, and the arrows, Page Up/Down, Home and End
move it. The rail hides when the stack fits.

All History charts now coalesce their `<Configure>` redraws through
`vanta/ui/ui_redraw.py`: a resize burst schedules one idle draw for the final
size instead of drawing once per event. The chart still draws immediately when
its data changes.

The window is one dark neutral ramp with a single orange accent. Cards are
flat surfaces with a 1 px border. Nothing glows, nothing fades from one tone
to another, and no page paints a gradient or a shadow. The type is one family
at six fixed sizes, and every distance comes from one spacing scale.

Settings has a three-way `theme` row (dark, light, rgb): the rgb option keeps
the same dark ramp and moves only the accent, walking a full hue turn every
9 s (the title rule follows the hue; hidden windows and systems with
animations off hold still). The saved `theme` value `rgb` survives a restart,
and the accent keeps the same contrast floors at every hue.

Labels are lowercase: nav items, page titles, buttons, card headings, status
pills and row labels. Proper names keep their case (`VANTA`, `Brawl Ball`, the
brawler names, key names such as `Ctrl K`), and full sentences of prose keep
sentence case (page subtitles, hints and the greeting).

The redesign is in `vanta/ui/theme.py` (palette, type, spacing, widgets),
`vanta/ui/shapes.py`, `vanta/ui/mark.py`, `vanta/ui/ui_hero.py`,
`vanta/ui/ui_widgets.py` and the page copy in `vanta/ui/i18n.py`.

## References

The direction came from the three named bots and from public dashboard
guidance, read before the change:

| Source | What it gave |
| --- | --- |
| [VvokAI](https://gitlab.com/nyavke/VvokAI) | dark neutral ramp, one orange accent, flat bordered panels, 224 px rail |
| [PylaAI](https://github.com/PylaAI/PylaAI) | near-black base, crimson as a single brand colour; its glass and glows are the part this design rejects |
| [Alyp](https://github.com/sonREvenge/Alyp) | pure-black base, one blue accent per theme, 8 px control radius |
| [Carbon tiles](https://www.carbondesignsystem.com/building-blocks/core/components/tile/guidelines) | tiles sit on one plane and take no drop shadow |
| [Carbon spacing](https://www.carbondesignsystem.com/building-blocks/foundations/spacing) | the 4/8/12/16/24/32 scale |
| [Material spacing](https://m3.material.io/styles/spacing) | 8 px base unit |
| [Material elevation](https://m3.material.io/styles/elevation/overview) | tonal surface steps instead of shadows |
| [Material contrast](https://m3.material.io/foundations/designing/color-contrast) | 4.5:1 for small text, 3:1 for controls |

## Palette

| Token | Value | Use |
| --- | --- | --- |
| `BG`, `STAGE` | `#0E0F11` | page and floor |
| `RAIL` | `#111214` | sidebar |
| `SURFACE` | `#15171A` | card |
| `SURFACE2` | `#1B1E22` | raised control |
| `SURFACE3` | `#24282D` | hover |
| `LINE` | `#34383E` | 1 px row border |
| `EDGE` | `#42474E` | card contour (2.05:1 on the page) |
| `CONTROL` | `#6E747D` | control contour (3.15:1 on hover) |
| `LINE_SOFT` | `#24272C` | row rule |
| `TEXT` | `#ECEEF0` | primary text (16.5:1 on the page) |
| `MUTED` | `#C0C6CC` | secondary (10.4:1 on a card) |
| `DIM` | `#AEB4BB` | caption (8.6:1 on a card) |
| `ACCENT` | `#FF6A3D` | the only action/focus colour |
| `ACCENT_HI` | `#FF8158` | hover |
| `ACCENT_INK` | `#1A0C06` | text on the accent |
| `OK` / `BAD` | `#4FD08A` / `#FF6262` | status marks only |

There is no purple, no second hue for information, and no tinted glow.

## Type and spacing

* One family: Segoe UI Variable, with Segoe UI as the Windows 10 fallback.
  The old fixed-width keycap face is gone; the keycaps use the same family.
* Six steps, and nothing between them: 8, 9, 10, 12, 18, 30 pt.
  Roles: eyebrow 8, caption 9, body 10, control 12, title 18, greeting 30.
* Spacing: page 16, side margin 24, card 16, tight 12; gaps 12, 8, 4.
* Radii: badge 6, inset 8, card 12, hero 16.
* Control heights stay on the existing ladder: 30, 28 and 24.

## What the pages lost

* The copper lit edge, the card foot, the contact shadow, the mark's glow and
  the room's rings, horizon gradient and radial lights.
* Every ALL-CAPS label (the badges, section words, meters and stat captions
  are sentence case now; the product name keeps its own wordmark).
* The owner handle in the interface: the About link and the Updates row say
  "GitHub" and "repository", never a person's name.
* Ad-hoc gaps in the page files were replaced by the shared spacing tokens.

## Captures

The same capture script writes both sets on a private Windows desktop, so no
window reaches the monitor:

* Before: `docs/ui-before/home.png`, `dashboard.png`, `settings.png`, `queue.png`
* After: `docs/ui-after/home.png`, `dashboard.png`, `settings.png`, `queue.png`

The eight README screens (`docs/home.webp`, `docs/dashboard.webp`, ...) are
the after set; they are refreshed with
`python scripts/screenshots.py`.

## Round 60: tilt guard, streaks and recap

* Home goal line gains a muted tilt line (`2 losses in a row · break at 3`) and a
  red `break suggested · 10 min` at the cap; it hides when the guard is off or
  the last result is a win.
* History gains a flat `streaks` card with three cells (`best win streak`,
  `worst loss streak`, `current run`) and two ghost header buttons: `copy recap`
  and `md summary`. All labels are lowercase.
* Settings gains a `tilt guard` row; its ghost button cycles `guard off`,
  `break at 2`, `break at 3`, `break at 5` and saves.
* Transitions stay 160 ms on transform/opacity with the reduced-motion block;
  no gradients, shadows or new hue were added.

## Round 61: records and withdraw_hp

* History gains a flat `records` card under `streaks`: six cells in two rows
  (`longest session`, `fastest win`, `most matches in a day`, `best win rate
  day`, `most kills`, `most damage`), each a title-size value, the date (and
  mode) in the eyebrow size and the lowercase label. The header states the
  decided total (`all-time · decided: N`) or `No decided matches yet.` and
  every cell prints an em dash, never a zero.
* The card is a plain grid like the streaks card: no canvas chart, no new
  colour, no new size. It sits in the History scroll stack, so the 1120x700
  minimum window is unchanged.
* The playstyle header accepts `parameters.withdraw_hp` (0.05 to 0.95); the
  bundled `universal.pyla` is v1.5 and reads `options["withdraw_hp"]` when the
  engine passes it, otherwise it keeps its computed thresholds.

## Round 62: the combat answer on Debug

* The Debug page's `last frame` card gains three rows beside the frame's
  readings: `target` (distance in tiles and the target's health, or `none`),
  `super` (`fire` or `hold` and the hit chance) and `shells` (how many shells
  are in the air and how many bodies are reloading). The rows sit in the same
  two-column grid, so the card grows by two row heights and 1120x700 still
  fits. A reason can be a sentence, so the rows cut to their room and the copy
  report keeps the engine's own reason whole.
* A frame that carried no decision prints an em dash in the three rows, never
  a zero; starting a session clears them with the rest of the card.
* The rows read the engine's answer (`best_target`, `super_shot`, the
  predicted shots and the reloading bodies), not a second scoring pass: the
  Debug page still reads only what the app already knows.


## Round 64: the active playstyle on Debug

* The Debug page gains a `playstyle` card in the left column under `files`:
  six rows in two columns — the active file name, `aggression`, `withdraw_hp`,
  `gadget_hp`, `super_hp` and `dodge` — showing the value the header declares
  or `default` where the engine's own value is in effect. It reads the header
  through `vanta.core.pyla.describe_file`, which validates and never runs the
  body.
* A file that does not validate (a bad threshold, a missing file, a syntax
  error in the body) shows its own error line under the card, packed only on
  failure like `files`; the rows print a dash and the copy report carries the
  reason beside them. The card is re-read on every show, so switching
  playstyle updates it without a restart.
* The copy report gains one heading (`playstyle`) between `files` and
  `engine`: five cards, one blank line between them. The card is two grid
  rows tall, so 1120x700 still fits (left column requests 436 px of 734).
* Labels are lowercase; the three parameter keys keep their header spelling in
  every language.

## Round 63: auto next as a three-way control

* Settings gains a cycling ghost button on the `auto next` row: `off`,
  `next match`, `rematch`. The hint under it explains each mode and the choice
  saves at once. A three-state setting uses a labelled cycle instead of a
  boolean toggle so the current state never reads as ambiguous.
* The queue countdown names the flow (`next in 10.0 s` or `rematch in
  10.0 s`); lower-case labels only, 160 ms transitions unchanged.
* The Home render refreshes (`docs/renders/vanta-*.png`) keep the dark and rgb
  skins at 1920x1080 and 1366x768.

## Round 65: light theme, empty states and keyboard focus

* The light and RGB skins now reach every widget. `ui_controls` and
  `ui_charts` read the live theme colours instead of copying the dark ones at
  import time, so cards, headings, labels, buttons, pills, toggles, meters and
  stat cards change with the palette. Default colour arguments resolve when a
  widget is built, not at import.
* The Updates page shows an empty state (`no release notes yet` / `check now
  to read the latest release notes here.`) when a check has no notes, and the
  progress bar only appears while a download runs or is ready. The release
  page link is a real ghost button with a focus ring and space/return keys.
* The Home page puts the goal line under the mode row and keeps the content
  in the upper third of tall windows. The goal week cells hide when no goal is
  set. The Playstyles footer note wraps to the page width.
* Debug cards gain a 12 px gap between their two columns; the empty best
  brawler tile on Profile draws the `profile` icon.
* Pills with a command are focusable (tab, space, return, focus ring). The
  queue card `more` label and the session card map name take keyboard focus
  with a visible focus colour.
* Copy: `updates.notes`, `updates.empty.title` and `updates.empty.hint` in
  Spanish, English and Portuguese.
* Tests: `tests/test_ui_light_theme.py` (5 checks) and two new checks in
  `tests/test_ui_updates_fit.py` (13 checks).
