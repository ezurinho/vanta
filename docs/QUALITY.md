# Quality, measured

What VANTA is worth as an engineering product, what this pass changed, and how
it compares with PylaAI and the local VvokAI copy. Measured on 2026-12-07,
VANTA 0.4.1 (historical), on this Windows machine; the test gate was refreshed
on 2026-12-10.

## The number

**8.2 / 10 overall.** The structure is the useful part: code structure **8.1**,
testing **9.4** (this pass ran ruff clean and the touched modules green; the
tree counts 3965 tests, 3725 headless; the 240 Tk-window
checks were not opened because the pass must show no window), UX **9.7**, docs **9.4**, CI **9.3** (the headless
suite is the gate),
startup **8.8** (the Tk app builds in about 400 ms with all eleven pages, and
a map render decodes only on the page that shows it),
openness/privacy **10**, live perception **4.5**. The live route is the low
score, and it is why this is not a 9+. That **4.5 caps the overall score at
8.2**: the cap is a rule, not an average, and no amount of polish in the other
seven dimensions lifts the total while live perception stays there. The
evidence is the measured live assets and pipeline in [docs/LIVE.md](LIVE.md),
[PERFORMANCE_PIPELINE.md](PERFORMANCE_PIPELINE.md) and the recorded frames in
`captures/match/`; this pass did not hand-edit a gate or lower a threshold to
raise it. As a live bot rather than an
engineering product, the honest number is **6.3 / 10**. The structure is 8.1
and not more: the `App` still owns about 1,300 lines of window, tick and status.
The window's modules live under `vanta/ui/` and the engine's under
`vanta/core/`. The UI's eleven pages live under `vanta/ui/pages/`, one module each (the biggest
is `settings.py`), and `ui_pages.py` is only a compatibility
facade; the biggest library module is now `ui_widgets.py`. The previous UI split
took the old 2,487-line `ui_widgets.py` down by moving the shell
(`ui_shell.py`, about 570 lines) and the home's lit stage (`ui_hero.py`, about
260); this pass took the 1,856-line page file and the repeated body/title
contracts out of it. The bullets below are measurements; the score itself is a
judgment built on them.

## What was measured

- Last windowed pass before this change: all green. The tree now counts 3965 tests; the headless slice is 3725 tests, of which the touched modules ran green in this pass. The Tk
  checks skip unless `VANTA_TK=1` (the daily suite opens no window). The full
  count also includes
  the Tk-window checks, including the page alignment contract, the three
  map-face contracts, the two input-recovery tests and the four precision
  contracts.
  (Profile, Settings, Dashboard and QueueCard). A short page now drops its
  prose, its meters and its panels in a named order with a measured margin
  instead of clipping them, and every one of the eleven pages fits the
  1120x700 minimum at 100% and at 150%, in height and in width, with every
  label keeping its own text (3 Dec 2026). A page says itself once: its
  sentence is the page's header, in the app's own language, and the top bar
  keeps its icon, its title and a static rule instead of a second summary.
  At that minimum the field folds to a preview (the dashboard's four blocks
  cannot give it more than its share); 1320x860 is the size the layout is
  built for, and the minimum is the safety size the tests pin. 100-150% are
  the supported display scales: above that the app still runs, but the
  settings' left column and the live legend do not fit the minimum yet.
  The settings test walks the remembered place (a negative x and a
  corrupt file) through `App`'s save/restore methods without opening a Tk
  root, and a mapped run closes a real window at a place it set, reopens
  and finds the place (`test_the_place_survives_a_mapped_close_and_a_hidden_reopen`,
  which maps the window at zero alpha).
- The live proof and the shot bench are measured on saved frames, with no
  emulator and no window. `hud.match_signals` now proves on the clock pill or
  on the player's bar with its three-slot ammo strip, either one enough: on a
  hand-checked 96-frame sample (43 live matches, 53 menus) it finds 40 of the
  43 live frames (93.0%) and 0 of the 53 menus; the old bar, clock and ring
  rule found 27 of 43 (62.8%), because a death screen hides the bar and a
  mode's banner can cover the clock. `scripts/fire_bench.py` runs every saved
  frame through the real brain and prints the motive: of 364 frames labelled
  match, 6 propose a shot, 43 show no red bar at all, 249 show a red bar that
  never reached the world as a body, 60 have no player, 5 are held by the
  playstyle's `ammo < 0.5` reloading rule and 1 is out of range. On the 11
  trusted frames of `captures/match`, 8 still fall in that 249 after 0.9.1:
  the red bar the wide pass sees is the Heist safe's bar in frames 041-047,
  not an enemy body. Frame `040` was the real miss: a 27 px wounded fill
  with the health number over the top rows split the half-scale group in
  two, and the track started one pixel past the candidate's edge. The
  grouping now lets a wider row continue a group when the other edge stays
  put (bounded by the same spread limit), `_confirm` looks one pixel
  further for the track when the edge pixel is not the track, and the
  top-left HUD red bar is no longer an enemy. The bench resets its detector
  per saved frame, so a frame no longer depends on the file before it.
- One `MapThumb` owns every map face: the session header, the dashboard's
  mode rows and the queue all draw the same 30/44 square render, and the
  session card no longer shows the same map twice. `vanta/ui/map_sizes.py` owns
  the sizes and the 7/8 px radii the alpha corners use; `portraits.load_map`
  prefers `assets/maps/30` and `44`, and `scripts/import_maps.py` writes
  them. A hidden page now pays none: the queue's 20 rows and the
  dashboard's session card and five minis take their maps on the page's
  first show. A shown tile paints its objective mark at once and decodes
  its render about 140-215 ms later, past the window's first paint; a tile
  destroyed before its turn cancels. The UI palette is now warm graphite
  with the same copper: DIM clears
  6.16/5.77/5.20 on the three surfaces, EDGE 1.77 on the page and 1.67 on a
  card, and RAISED 1.18 on a card. The type ladder is one UI family,
  Segoe UI Variable, at two optical sizes: Display carries the title and up,
  Text the body and every control; `MONO` is the keycap/metric utility, and
  each summary metric carries its own small mark. That pair
  now passes a measured 1120x700/150 % in both languages: the longest
  Spanish stat caption wraps and its card grows to hold the value under
  it, the session's `ESPACIO` keeps its edge and its sentence steps
  aside, the session's buttons keep their 30 px edge with the clock
  sentence gone before them, and the radar is drawn for its 51 px column
  instead of the 64 px it asked for. The page walk measures both
  languages now, and a new test pins the keycap, the buttons and the
  radar.
- 86% line coverage of `vanta/` (the Tk window checks are tests, not
  statements; the count moves with any edit, so the percentage is the durable
  number); ruff clean. The headless CI does not set a coverage floor.
- The first click on Settings paints at once: the engine rows ask the MuMu
  manager from a worker. History paints a reading state at once and its one
  exact folder scan and totals land from its page worker, never on the Tk
  thread. The scan is indexed per log (mtime + size) in a hidden folder under
  the logs: about 7,600 real logs cost about 25 s once, then about 3 ms for
  a page open in the app's own process (about 51 ms in a fresh process,
  which reads the saved index once), and a live match reads only the log it
  appends. The
  fast path trusts the saved stamps: only the newest log changes while VANTA
  runs, so a log edited by another program is re-read on the next scan the
  folder's change triggers, not on that fast path. A cancelled scan keeps
  its completed files but never claims their partial totals. A Settings
  revisit is 22 ms.
- The UI's selftest is its own module now (`ui_selftest.py`): the pages,
  the grid, the queue, the palette, the session, the field, the view, the
  data pages and the idle shell are nine sections, and a window test runs
  it and reads the report. `vanta/ui/app.py` holds the app and its entry
  points, `ui_pages.py` is the page facade, and the tree measures 86%.
- Precision, measured where every decision crosses: `ATTACK_PROJ_SPEED`
  normalises a roster stat and scales it to the capture (the game's 4000
  stat is 480 px/s at 720p and 720 at 1080p, so a 1080p lead no longer
  lands a third of a body short); `pair` builds a min-total,
  maximum-cardinality matching, nearest first (a reorder no longer swaps
  two enemies' histories, and a maximum matching can no longer take 168.634
  px when 164.654 is available); `nav.is_path_blocked` asks
  `first_hit_distance` directly, so the exact Liang-Barsky entry (142.835
  px for the diagonal wall at 101/300) has one owner; and health now reads
  the fill at full resolution (a full bar is 1.0, 96% stays 0.959, 99% stays
  0.990, the damaged player 0.7748 and the damaged enemy 0.404, where the
  half-scale scan said 0.964 for a full bar, a width-only cap said 1.0 for
  96%, and the HUD/detector disagreed on the enemy). Four headless tests
  pin those numbers; the headless slice is now 3725.
- The input channel no longer hides a dead shell: a command that never
  echoes kills the shell after 3 s (longer than the 1.2 s hold), and the
  device reopens one within a 2 s budget, and immediately once per budget
  if it had already echoed a command, so a broken adb is a pause rather
  than a bot that looks alive with no finger. Two headless tests pin the
  silent shell and the budget; the live `--arm` route allows one frame for
  that reopen and stops only if a second step fails, so a transient drop is
  not the end of the run and a broken adb does not play blind.
- The recorder, the recommendation and the mark got more tests: the
  recorder's PNG now round-trips every row, the dedup's small change and
  its mismatched pair are pinned again, the grid's cells and the run's
  three stops; the resolver's missing and empty folders too; and the mark
  is covered whole, while `ui_shell.py` and `ui_hero.py` land as the
  split's own files.
- Startup: `python -m vanta --selftest` 164 ms; the Tk app builds in
  about 400 ms with all eleven pages loaded on this machine while the suite
  runs (six warm builds: 372-454 ms; the same build without the Debug page
  is 380-433 ms, so its 19 rows add about 20 ms), and a map render now
  decodes only on the page that shows it, not inside that build. numpy and
  Pillow are not on the UI import path.
- CI: Windows and Ubuntu, Python 3.12, lint, the headless suite (3725 tests
  in this tree) and the documentation checks; a separate Windows job runs the
  full 3965-test suite, Tk windows included.
- Persistence: a failed settings or learning write now returns False, records
  the error and shows it on Settings instead of disappearing.
- Safe data files: `safefile.py` writes through a temp file and `os.replace`,
  keeps `.bak`, restores a damaged file and saves the broken bytes as
  `.corrupt`; Settings shows the repair line. HUD layout validation checks
  calibration and touch layouts before a run, and the super point+radius uses
  square pixels on 16:9 frames. `pyla.resolve` finds user playstyles, and
  `compare` and `bench` print `--json` objects for tuning.
- Repo agent: `vanta/core/repo_agent.py` observes the repo's real checks
  (version files, docs index, README truth and flag coverage, commit
  trailers, agent ignore rules, installer runtime dependencies and runtime
  probe, release notes, README and release workflow assets, action pins,
  workflow hygiene, English copy, saved test cache, docs counts, dependencies,
  errors and memory), ranks safe actions with rules, context-aware learned
  rates (all-time Laplace, newest eight outcomes, that exact context and a
  time-decayed rate), a failure streak penalty, a lower close ratio when the
  top kind trends down and a UCB exploration bonus, applies the best one and
  saves every outcome in `.agent/memory.json`. Two failures on the same
  context block the action for a 7-day cooldown that doubles on failed
  retries up to 28 days and a success clears it; expired blocks are dropped
  by compaction; per-kind confidence, recent rate, trend, streaks, UCB bonus,
  per-context confidence, streak penalty and blocks ready to retry show in
  status. The
  Settings data card shows the same one-line status in the theme accent
  color; `python -m vanta agent run [--dry-run] [--json]`, `status [--json]`
  and `reset-memory` are the CLI.

## What this pass changed

| Change | Why it matters |
|---|---|
| `save_settings` returns a bool and records `LAST_SAVE_ERROR`; `Learning` exposes `last_save_error` | A full disk no longer loses settings or coach data silently |
| Settings page shows **Not saved: ...** in red; the moment it happens the error is also written to Logs | The failure is visible where the setting was changed and from anywhere in the app |
| `.test` extra (numpy, Pillow), CI installs `.[dev,test]` | The gate runs on a clean checkout with the packages the tests actually use |
| Version consistency test; docs corrected to 83% / ~10,770 / 688 | The docs stop lying as the code moves |
| This page and the README link | The score and the comparison are reproducible, not a claim in chat |
| `ui.py` split into `ui_tokens.py` (378 lines, the numbers), `theme.py` (the palette, the type and the card's foot), `ui_widgets.py` (the cards and `build_shell`), the engine probes in `resources.py`; today the app is `vanta/ui/app.py` (about 1,300 lines) and `vanta/ui/ui_pages.py` is the page facade (the old file was 1,273 and 1,424 in that split) | A 5,370-line file became modules with no API change: `from vanta import ui` re-exports the app's entry points and the page classes, the shell is one `build_shell(app)` call and `engine_status`/`list_playstyles` left the pages |
| The session loop moved to `ui_session.py` (442 lines, `SessionController`); a start failure is a named *Failed* state (status pill, badge and the error log) instead of an exception in the Tk callback; the page glides in the direction of the tab; `build_shell` returns a `Shell` the app assigns | A failing start can no longer leave the window saying *Running* with no runner; the tab's direction is no longer ignored; one owner per state |
| `BrawlersPage._resize` budgets the page's `PageHeader`; the roster decodes on an idle task | The supported 1120x700 minimum fits again (it was 313 px against 348), and the Home paints before 36 faces decode |
| `theme.Panel` tags its shadow `shadow`; the two language tests open the app with `language="en"` | A borderless card draws one shape, and a test no longer asserts English against the app's Spanish default |
| `App` claims the default Tk root and drops the theme fonts built for another one | A host that creates a root first (the tests, the selftest, an embedder) no longer makes Tk substitute the default face: the window keeps its typeface and its size ladder |
| The Settings page fits 1120x700 (right-column pads and gaps trimmed); the Situation radar is 64 px | The About panel leaves the column before its button is cut, and the copy still wraps and fits at the minimum |
| The Session mode line, the Situation meters/footer and the Queue note decide from their real, font-scaled heights with a named margin | At 150 % a card keeps the reading a player acts on (Health) and drops the note, not a half-cut strip; the Queue trades its last modes for a whole note |
| The dashboard's rows and the queue's rows now fit the app's own minimum: `Pitch` requests 420x160 and grows into its row, the dashboard's floors are 224 + 84, the queue's rows are 48 px under the header, and `ModeRow`/`ModeMini`/`WeightsStrip` ask for 1 px wide so the grid decides (the queue asked 1002 px in an 882 px slot before) | Every page, the dashboard and the queue included, now requests at most its 1120x700 slot at 100% and 150%, in height and in width; `test_every_page_fits_the_minimum_window` pins both |
| The brawlers' hero re-fits after its note re-wraps (the canvas stayed 253 px against a 38 px note), the session's pick inset is 54 px (52 cut 3 px of the play file's descenders at 100%), and the data folder's path is cut to its column instead of claiming a 400 px wrap (a path has no spaces to wrap at) | Every mapped label keeps its own text at 1120x700 at 100% and 150%; the page test walks the labels as well as the page's edges |
| The stat card re-fits its caption and grows its canvas to keep the value under it; the session packs its keycap before its sentence, fits its optional lines to the real body, and the radar draws for the box it is given | At 1120x700/150 % in Spanish the number no longer loses its mark to a wrapped caption, `ESPACIO` keeps its 11 px, the session's three buttons keep their 30 px edge and the clock sentence goes before them, and the radar is no longer drawn 64 px wide in a 51 px column; the page walk measures English and Spanish and a new test pins the three parts |
| CI runs lint, the headless slice (3725 tests) and the docs checks on Windows and Ubuntu, plus the full 3965-test suite on a Windows job | The fast gate needs no device or visible window; the full job is the one that opens Tk windows |
| `scripts/headless_suite.py` names the headless slice and `tests/test_headless_suite.py` pins it | The fast gate cannot silently list nothing, run a window module, or pass when every module skipped itself |
| One header per page: the page's `PageHeader` is its one sentence (from `i18n.py`) and the top bar keeps the icon, the title and a static rule; the `SheenBar`, the `Button`'s ambient halo and the backdrop's dust are gone, and the mode switch steps with `chevron_left`/`chevron` | A Spanish screen is no longer half English (the bar was translated, the page under it was not), a page no longer repeats its own name, the title's rule stops looking like a loading bar, and the shell keeps its motion for what changes |
| The pick inset sizes from its two fonts (a fixed 54 px box cut the file's line at 150%), the settings' sandbox sentence wraps to its panel, the data path fills its column and re-cuts itself on its own width (using the label's box, not the body's border-inclusive width), and `_fit_playstyle` asks for the file's whole line, not three quarters of it | Every mapped label keeps its own text at 1120x700 at 100% and 150%, now including the ones the type's own height provision had to guess before; the `fit()` cut walks back to a word when the words keep 60% of the room |
| The playstyles, history, logs, profile and settings pages read their copy from `i18n.py` too (Reload, Open folder, ACTIVE, use, the history's four totals and its row meta, the profile's five cards, its form and legend, the edge and its four rows, the coach note and foot, the corroborated sandbox notes, the settings' six panels, its shortcuts, its engine rows and its about line) | Every page a user opens is now the app's language, not only the dashboard: the app has no English body left under a Spanish header |
| A page that was never shown pays no map render: `QueuePage` builds its rows without a mode, and the dashboard takes the session card's map and its five minis on `on_show`; a shown `MapThumb` paints its mark at once, decodes past the first paint and cancels when destroyed; the brawlers' first show pins that no face is decoded when the page opens | The startup click is no longer followed by map decodes on pages the user had not opened, the brawlers' 109 faces start after the first paint, and a destroyed tile no longer paints into a widget Tk deleted |
| `ui_shell.py` (the rail, the header, the page host, the palette and the rule) and `ui_hero.py` (the backdrop, the mark with its glint and the wordmark) leave `ui_widgets.py`; the recorder, the recommendation and the mark get tests | The biggest UI module is no longer the 2,487-line file it was, and the recorder, the recommendation and the mark now pin behaviour no test did (a PNG's every row, the resolver's empty folder, the mark's gold): a PNG that did not round-trip or the mark's gold drifting from its constant fails the suite |
| The ten pages moved to `vanta/ui/pages/`, one module each, plus `errors.py`; `ui_pages.py` is a compatibility facade and `vanta/ui/app.py` imports `vanta.ui.pages` | A page can no longer be changed only by finding it in a 1,856-line file, and a caller cannot accidentally depend on the facade |
| The engine and the window split into `vanta/core/` and `vanta/ui/`; 71 files moved and every import, mock target and test updated | The window can no longer hide an engine import behind a same-folder module, and the engine imports no Tk; `python -m vanta.gui`, `python -m vanta.live` and the CLI keep their commands |
| `PageHeader` owns the body's first line (`BODY_TOP`/`body_grid`) and `card_title` owns every card heading; the two `_title` copies and the inline Language label are gone | The body gap and the card title can no longer drift from one page to another; the Settings language head packs its action before its title so the card does not grow a row |
| `tests/test_ui_structure.py` pins the one-module-per-page split, the facade and both layout contracts | A page added back into `ui_pages.py`, a second body offset or a third title rule now fails without opening a window |
| The dashboard's words, the palette's categories and the top status read from `i18n.py` (the four card eyebrows, the state and badge words, the meter names, the footer, `+N modos`, `espacio · empezar / parar`), and the first paint does too (the top bar and the rail's status, the card badges and `Ready`, the `simulator` hint, the four stat cards, the weight strip's four labels, the `SPACE` key and the field's `GOL` flash); the shell tests that assert the copy open the app in English | A Spanish screen is Spanish past its header on the screen a user looks at most, at launch and after a session: the card under `SESIÓN` no longer says `IDLE`/`Ready`/`match clock`, and the window opens on `Inactivo`, not `Idle` |
| The window remembers its size and place (`window` in settings, clamped to the virtual desktop, saved on close and restart, negative x/y serialized with `%+d`) | The save/restore path is covered by a fake window (negative place, monitor above, corrupt place) with no Tk root, and by a mapped run that closes a real window at a place it set, reopens and finds it (`test_the_place_survives_a_mapped_close_and_a_hidden_reopen`, the window mapped at zero alpha) |
| The session's Pause and Stop share one 100 px width, the buttons' height ladder (30/28/24) lives once in `theme.BUTTON_H*`, and Home's hero Start keeps its own 56 | Two ghost actions read as peers, the same kind of button cannot pick two heights on two pages, and the hero's one 56 is not a card button pretending to be one |
| The Brawlers auto-pick card's foot pairs the note with the next pick (the note fills the left, `Next …` sits beside it behind an 8 px gap), and the engine state is cut to the room its row leaves ("En vivo · 127.0.0.1:16494 · Brawl Stars en marcha" asked for more width than its row at 150%) | The card's last line is one row again, and Settings no longer cuts the state a player reads: `test_every_page_fits_the_minimum_window` caught the cut at 1120x700@1.667 in Spanish, and the exe rebuilt with that fix passed its own selftest |
| The Logs console follows the engine only from the end of the page being read (on Logs, `see("end")` runs again only when the view is already at its tail; away from the page, it keeps the newest line for the next visit), and it scrolls with the roster's own `ScrollRail` on the page's stage: one thin copper thumb, one pixel wide while the session fits, instead of a native trough inside the card | Reading the first error of a match is possible while the engine writes, and the console's rail is the roster's rail instead of a piece of another application; Tk holds a scrolled-up view across the append and the bounded trim, and Clear takes the rail with the session, pinned by `test_the_console_follows_the_end_only_from_the_end` and `test_the_console_wears_the_roster_rail` |
| The Home's foot is the queue's own rail: the five modes after the one now, as the dashboard's queue card in one row (`ModeRow(compact=True)`: 30 px map, the name and the objective's bar, which draws nothing below a 3 px weight; the five cards share one width and one card gap), and Pause joins Start on the strip's line (the dashboard's second action, switched off until a session exists) | The Home no longer counts the queue and hides it: pressing a card is the same press as a row on the queue page, a mode change paints the rail only for the page in front (`current_page`) and never for a page a person cannot see, the rail's cards and the band's cells end on one margin, and the strip keeps its one height because the pause sits on Start's line; `App.set_mode` mirrors the Home and `test_the_home_arrows_step_through_the_modes` presses a real card, the contract's home block changes the mode on Settings and finds the rail unpainted until the Home is shown, and the rest pins the order, the place, the widths, the gap and Start's right edge |
| The sandbox's own **Debug page** (the tenth rail page, `pages/debug.py`): ENTORNO, ARCHIVOS, MOTOR and ÚLTIMO CUADRO, with **Copiar** putting the same lines on the clipboard; the follow job reads the last frame twice a second, one `EngineCard` owns the four engine rows on both pages, one `ReadingRow` keeps every name beside its reading, and the platform query plus the folders wait for the first show | The app can say what it is doing (runtime, engine, folders, the last frame) without the game, a screenshot or one credential; the page fits the 1120x700 minimum at 100% and 150%, the report keeps the page's four headings with a blank line between them, and it carries the sentence beside each card's rows instead of seven silent dashes |
| The dodge aims at the threat's future point (`dodge_geom`: interpolated projectile positions over a 450 ms horizon, 16 samples, and a temporal clearance of 0.008), and `scripts/dodge_bench.py` scores it on 92 analytic scenes with the same body and step | The old aim moved away from where the shot was, not where it would be: the bench went from 83/92 (90.2%) to 92/92 (100.0%) with 0 false clears, and the nine gained scenes are the tight pinches at 0.22-0.30 |
| `match_signals` proves on the clock pill or on the bar's ammo strip, and either anchor is enough; `bar_pips` reads three near-equal runs under the bar in the game's ammo colour, lit or dark | The old rule ANDed the bar, the clock and the attack ring, so a death screen (no bar) or a covered clock cost a live frame: 27 of 43 hand-checked live frames (62.8%) became 40 of 43 (93.0%), with 0 of 53 menus, measured on the same sample (`tests/fixtures/verified_gate.json`) |
| `scripts/fire_bench.py` and `vanta.core.live.fight_plan`: every saved frame through the real `Bot`, the playstyle's attack callback wrapped, and one motive per frame (no red bar, red bar without a body, out of range, wall, no ammo, reloading, policy); `_fight_tap` sends the same plan | The live route's "0 attacks" now has a number and a cause: of 364 saved match frames, 6 propose a shot, 43 have no red bar, 249 have a red bar the world dropped (8 of the 11 trusted frames are here after 0.9.1; frame 040 is now out of range), and the 5 close-range frames are held by the playstyle's `ammo < 0.5` reloading rule |
| Every nav item, page title, button, card heading and status is lowercase in the shell and in 475 `i18n.py` keys (es/en/pt), while proper names and full sentences keep their case; Settings shows the data folder as `%USERPROFILE%\...` | The window reads as one voice instead of mixing Title Case with sentence case, and a screenshot no longer carries the Windows account name; the four 720p after captures are reviewed and the shell/i18n tests pin the copy |

## The comparison

| | VANTA 0.4.1 (historical) | PylaAI | VvokAI |
|---|---|---|---|
| Licence | MIT | CC BY-NC 4.0 public; v0.9+ closed paid | no public product |
| Tests / CI | 3965 tests (headless 3725, plus 240 Tk-window checks), 86% full-suite coverage, ruff, headless CI | no public suite; docs thin | n/a |
| Automation | sandbox; live = health bars only, shadow/arm gate, **no armed run** | full auto-play, four models, lobby/queue/result | local copy with six models (`docs/FORKS.md`) |
| UX | Tk, eleven pages, one sentence per page in ES/EN/PT, command palette, focus rings | Flask dashboard | local panel |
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

VANTA is the better **engineering** product: MIT, 3965 tests, 86% coverage, a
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
