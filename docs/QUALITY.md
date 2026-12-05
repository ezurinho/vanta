# Quality, measured

What VANTA is worth as an engineering product, what this pass changed, and how
it compares with PylaAI and the local VvokAI copy. Measured on 2026-12-03,
VANTA 0.3.1, on this Windows machine; the test gate was refreshed on
2026-12-04.

## The number

**8.2 / 10 overall.** The structure is the useful part: code structure **8.1**,
testing **9.4** (the last full windowed gate: all 914 tests and ruff passed,
the Tk layout checks included; the current tree has 918 tests and its headless
slice is 731, all green, but the windowed gate was not rerun after the map
faces),
UX **9.7**, docs **9.4**, CI **9.3** (the whole suite is the gate),
startup **9.5**,
openness/privacy **10**, live perception **4.5**. The live route is the low
score, and it is why this is not a 9+. As a live bot rather than an
engineering product, the honest number is **6.3 / 10**. The structure is 8.1
and not more: the `App` still owns about 700 lines of window, tick and status.
The UI's nine pages now live under `vanta/pages/`, one module each (the biggest
is `settings.py` at 529 lines), and `ui_pages.py` is only a 9-line compatibility
facade; the biggest library module is now `ui_widgets.py`. The previous UI split
took the old 2,487-line `ui_widgets.py` down by moving the shell
(`ui_shell.py`, about 570 lines) and the home's lit stage (`ui_hero.py`, about
260); this pass took the 1,856-line page file and the repeated body/title
contracts out of it. The bullets below are measurements; the score itself is a
judgment built on them.

## What was measured

- Last windowed pass: 914 tests in about 297 s, all green. The current
  tree has 918 tests: the headless slice is 731 tests in about 27 s, all green,
  and the two map-face contracts plus the two input-recovery tests bring the
  count to 918. The Tk-window checks that build real windows and lay them out
  at 1120x700 were not rerun after the map faces; a map face does not open a
  window.
  (Profile, Settings, Dashboard and QueueCard). A short page now drops its
  prose, its meters and its panels in a named order with a measured margin
  instead of clipping them, and every one of the nine pages fits the
  1120x700 minimum at 100% and at 150%, in height and in width, with every
  label keeping its own text (3 Dec 2026). A page says itself once: its
  sentence is the page's header, in the app's own language, and the top bar
  keeps its icon, its title and a static rule instead of a second summary.
  At that minimum the field folds to a preview (the dashboard's four blocks
  cannot give it more than its share); 1320x860 is the size the layout is
  built for, and the minimum is the safety size the tests pin. 100-150% are
  the supported display scales: above that the app still runs, but the
  settings' left column and the live legend do not fit the minimum yet.
  The settings test now walks the remembered place (a negative x and a
  corrupt file) through `App`'s save/restore methods without opening a Tk
  root.
- One `MapThumb` owns every map face: the session header, the dashboard's
  mode rows and the queue all draw the same 30/44 square render, and the
  session card no longer shows the same map twice. `vanta/map_sizes.py` owns
  the sizes and the 7/8 px radii the alpha corners use; `portraits.load_map`
  prefers `assets/maps/30` and `44`, and `scripts/import_maps.py` writes
  them. The UI palette is now warm graphite with the same copper: DIM clears
  6.16/5.77/5.20 on the three surfaces, EDGE 1.77 on the page and 1.67 on a
  card, and RAISED 1.18 on a card. The type ladder is now read in two
  faces: Display carries the title and up, Text carries the body and every
  control, and each summary metric carries its own small mark. That pair
  still needs a measured 1120x700/150 % pass: the longest Spanish stat
  caption now wraps under its mark instead of clipping, and its sparkline
  steps aside when it does.
- 88% line coverage of about 11,795 statements in `vanta/` (the Tk window
  checks are tests, not statements; the non-UI slice's 70% is the last figure
  measured before this run); ruff clean; the coverage floor in CI is 84%.
- The first click on Settings paints at once: the engine rows ask the MuMu
  manager from a worker. History paints a reading state at once and its one
  exact folder scan and totals land from its page worker (about 16 s cold for
  7 450 logs on this machine), never on the Tk thread; a second visit reuses
  the bounded per-file cache without reading the logs again. A Settings revisit
  is 22 ms.
- The UI's selftest is its own module now (`ui_selftest.py`, about
  230 statements, 81%): the pages, the grid, the queue, the palette, the session, the field,
  the view, the data pages and the idle shell are nine sections, and a window
  test runs it and reads the report. `ui.py` went from 59% to 84%, the
  facade now only exposes names, and the coverage rose from 84% to 88%.
- The input channel no longer hides a dead shell: a command that never
  echoes kills the shell after 3 s (longer than the 1.2 s hold), and the
  device reopens one within a 2 s budget, and immediately once per budget
  if it had already echoed a command, so a broken adb is a pause rather
  than a bot that looks alive with no finger. Two headless tests pin the
  silent shell and the budget; the live `--arm` route allows one frame for
  that reopen and stops only if a second step fails, so a transient drop is
  not the end of the run and a broken adb does not play blind.
- The recorder, the recommendation and the mark got more tests: `recorder.py`
  67% (a PNG now round-trips every row, the dedup's small change and its
  mismatched pair are pinned again, the grid's cells and the run's three
  stops), `recommend.py` 93% (the resolver's missing and empty folders too)
  and `mark.py` 100%; `ui_shell.py` and `ui_hero.py` land at 92% each.
- Startup: `python -m vanta --selftest` 164 ms; a cold UI import measured
  about 200 ms and the Tk app builds in about 151 ms once the module is
  loaded; numpy and Pillow are not on the UI import path.
- CI: Windows + Python 3.12, lint, the headless suite (731 tests in this
  tree, about 27 s, the fast gate) and the whole suite of 918 tests (blocking)
  with the coverage floor.
- Persistence: a failed settings or learning write now returns False, records
  the error and shows it on Settings instead of disappearing.

## What this pass changed

| Change | Why it matters |
|---|---|
| `save_settings` returns a bool and records `LAST_SAVE_ERROR`; `Learning` exposes `last_save_error` | A full disk no longer loses settings or coach data silently |
| Settings page shows **Not saved: ...** in red; the moment it happens the error is also written to Logs | The failure is visible where the setting was changed and from anywhere in the app |
| `.test` extra (numpy, Pillow), CI installs `.[dev,test]`, coverage floor | The gate runs on a clean checkout with the packages the tests actually use |
| Version consistency test; docs corrected to 83% / ~10,770 / 688 | The docs stop lying as the code moves |
| This page and the README link | The score and the comparison are reproducible, not a claim in chat |
| `ui.py` split into `ui_tokens.py` (378 lines, the numbers), `theme.py` (1,343, the palette, the type and the card's foot), `ui_widgets.py` (2,552, the cards and `build_shell`), the engine probes in `resources.py`, and today `ui.py` is 1,184 lines with a 9-line `ui_pages.py` compatibility shim (it was 1,273 and 1,424 in that split) | A 5,370-line file became modules with no API change: `from vanta import ui` still exposes the same 106 names, the shell is one `build_shell(app)` call and `engine_status`/`list_playstyles` left the pages |
| The session loop moved to `ui_session.py` (442 lines, `SessionController`); a start failure is a named *Failed* state (status pill, badge and the error log) instead of an exception in the Tk callback; the page glides in the direction of the tab; `build_shell` returns a `Shell` the app assigns | A failing start can no longer leave the window saying *Running* with no runner; the tab's direction is no longer ignored; one owner per state |
| `BrawlersPage._resize` budgets the page's `PageHeader`; the roster decodes on an idle task | The supported 1120x700 minimum fits again (it was 313 px against 348), and the Home paints before 36 faces decode |
| `theme.Panel` tags its shadow `shadow`; the two language tests open the app with `language="en"` | A borderless card draws one shape, and a test no longer asserts English against the app's Spanish default |
| `App` claims the default Tk root and drops the theme fonts built for another one | A host that creates a root first (the tests, the selftest, an embedder) no longer makes Tk substitute the default face: the window keeps its typeface and its size ladder |
| The Settings page fits 1120x700 (right-column pads and gaps trimmed); the Situation radar is 64 px | The About panel leaves the column before its button is cut, and the copy still wraps and fits at the minimum |
| The Session mode line, the Situation meters/footer and the Queue note decide from their real, font-scaled heights with a named margin | At 150 % a card keeps the reading a player acts on (Health) and drops the note, not a half-cut strip; the Queue trades its last modes for a whole note |
| The dashboard's rows and the queue's rows now fit the app's own minimum: `Pitch` requests 420x160 and grows into its row, the dashboard's floors are 224 + 84, the queue's rows are 48 px under the header, and `ModeRow`/`ModeMini`/`WeightsStrip` ask for 1 px wide so the grid decides (the queue asked 1002 px in an 882 px slot before) | Every page, the dashboard and the queue included, now requests at most its 1120x700 slot at 100% and 150%, in height and in width; `test_every_page_fits_the_minimum_window` pins both |
| The brawlers' hero re-fits after its note re-wraps (the canvas stayed 253 px against a 38 px note), the session's pick inset is 54 px (52 cut 3 px of the play file's descenders at 100%), and the data folder's path is cut to its column instead of claiming a 400 px wrap (a path has no spaces to wrap at) | Every mapped label keeps its own text at 1120x700 at 100% and 150%; the page test walks the labels as well as the page's edges |
| CI runs the whole suite of 918 tests as the gate; the headless slice stays the fast one | The workflow blocks on every check now, and the ratchet for the old layout reds is gone because there are none |
| `scripts/headless_suite.py` names the headless slice and `tests/test_headless_suite.py` pins it | The fast gate cannot silently list nothing or run a window module |
| One header per page: the page's `PageHeader` is its one sentence (from `i18n.py`) and the top bar keeps the icon, the title and a static rule; the `SheenBar`, the `Button`'s ambient halo and the backdrop's dust are gone, and the mode switch steps with `chevron_left`/`chevron` | A Spanish screen is no longer half English (the bar was translated, the page under it was not), a page no longer repeats its own name, the title's rule stops looking like a loading bar, and the shell keeps its motion for what changes |
| The pick inset sizes from its two fonts (a fixed 54 px box cut the file's line at 150%), the settings' sandbox sentence wraps to its panel, the data path fills its column and re-cuts itself on its own width (using the label's box, not the body's border-inclusive width), and `_fit_playstyle` asks for the file's whole line, not three quarters of it | Every mapped label keeps its own text at 1120x700 at 100% and 150%, now including the ones the type's own height provision had to guess before; the `fit()` cut walks back to a word when the words keep 60% of the room |
| The playstyles, history, logs, profile and settings pages read their copy from `i18n.py` too (Reload, Open folder, ACTIVE, use, the history's four totals and its row meta, the profile's five cards, its form and legend, the edge and its four rows, the coach note and foot, the corroborated sandbox notes, the settings' six panels, its shortcuts, its engine rows and its about line) | Every page a user opens is now the app's language, not only the dashboard: the app has no English body left under a Spanish header |
| `ui_shell.py` (the rail, the header, the page host, the palette and the rule) and `ui_hero.py` (the backdrop, the mark with its glint and the wordmark) leave `ui_widgets.py`; the recorder, the recommendation and the mark get tests | The biggest UI module is about 1,600 lines instead of 2,487, and the recorder, the recommendation and the mark now pin behaviour no test did (a PNG's every row, the resolver's empty folder, the mark's gold): a PNG that did not round-trip or the mark's gold drifting from its constant fails the suite |
| The nine pages moved to `vanta/pages/`, one module each, plus `errors.py`; `ui_pages.py` is a compatibility facade and `vanta/ui.py` imports `vanta.pages` | A page can no longer be changed only by finding it in a 1,856-line file, and a caller cannot accidentally depend on the facade; the biggest page is now 529 lines |
| `PageHeader` owns the body's first line (`BODY_TOP`/`body_grid`) and `card_title` owns every card heading; the two `_title` copies and the inline Language label are gone | The body gap and the card title can no longer drift from one page to another; the Settings language head packs its action before its title so the card does not grow a row |
| `tests/test_ui_structure.py` pins the one-module-per-page split, the facade and both layout contracts | A page added back into `ui_pages.py`, a second body offset or a third title rule now fails without opening a window |
| The dashboard's words, the palette's categories and the top status read from `i18n.py` (the four card eyebrows, the state and badge words, the meter names, the footer, `+N modos`, `espacio · empezar / parar`), and the first paint does too (the top bar and the rail's status, the card badges and `Ready`, the `simulator` hint, the four stat cards, the weight strip's four labels, the `SPACE` key and the field's `GOL` flash); the shell tests that assert the copy open the app in English | A Spanish screen is Spanish past its header on the screen a user looks at most, at launch and after a session: the card under `SESIÓN` no longer says `IDLE`/`Ready`/`match clock`, and the window opens on `Inactivo`, not `Idle` |
| The window remembers its size and place (`window` in settings, clamped to the virtual desktop, saved on close and restart, negative x/y serialized with `%+d`) | The save/restore path is covered by a fake window (negative place, monitor above, corrupt place) with no Tk root; a mapped run is still pending |

## The comparison

| | VANTA 0.3.1 | PylaAI | VvokAI |
|---|---|---|---|
| Licence | MIT | CC BY-NC 4.0 public; v0.9+ closed paid | no public product |
| Tests / CI | 918 tests (headless 731, plus Tk-window checks), 88%, ruff, coverage gate | no public suite; docs thin | n/a |
| Automation | sandbox; live = health bars only, shadow/arm gate, **no armed run** | full auto-play, four models, lobby/queue/result | local copy with six models (`docs/FORKS.md`) |
| UX | Tk, 9 pages, one sentence per page in ES/EN/PT, command palette, focus rings | Flask dashboard | local panel |
| Price | free / local | free v0.8; paid one-off roughly 3–50€ | n/a |
| Safety | screen-only, no memory or client patch, shadow default, warning | screen-only; ToS/ban risk; self-published, inconsistent stats | n/a |
| Score | **8.2** overall; **6.3** live | about **6.5** product; 8 live | not externally scoreable |

The PylaAI and VvokAI figures are judgments from that public evidence, not
measured benchmarks; the VANTA bullets above are the reproducible part.

PylaAI sources: [GitHub](https://github.com/PylaAI/PylaAI),
[README](https://raw.githubusercontent.com/PylaAI/PylaAI/main/README.md),
[site](https://pyla-ai.angelfirela.dev/), [FAQ](https://pyla-ai.angelfirela.dev/faq),
[pricing](https://pyla-ai.angelfirela.dev/premium),
[Patreon](https://www.patreon.com/pyla), and Supercell's
[fair-play policy](https://supercell.com/en/safe-and-fair-play). PylaAI has no
test suite in the public repo, its ban/win numbers disagree between pages, and
the v0.9+ builds are closed.

VvokAI: the web search found no site, repository, store listing, Discord or
third-party mention tied to Brawl Stars; the only VvokAI source is the local
copy described in `docs/FORKS.md`. It cannot be rated from the outside without
that copy's URL or build.

## Verdict

VANTA is the better **engineering** product: MIT, 918 tests, 88% coverage, a
real CI gate, docs, no account, no telemetry, local-first, and a UI a person can
use. PylaAI is the more complete **live farmer** (models, lobby, queue) but has
no public test suite, thin docs, closed paid builds, and self-published numbers
that contradict each other. VvokAI cannot be compared publicly; if the local
copy in `docs/FORKS.md` is the reference, it has more live models and VANTA is
behind there.

So: **better than PylaAI in quality, transparency, safety and UX; not yet
better in live automation. Better than the local VvokAI copy in engineering;
not yet in perception.** The next milestone is the only one that changes the
live score: walls/entities/objective models, 30 fps, and the first armed run.
