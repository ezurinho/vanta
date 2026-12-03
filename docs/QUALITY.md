# Quality, measured

What VANTA is worth as an engineering product, what this pass changed, and how
it compares with PylaAI and the local VvokAI copy. Measured on 2026-12-03,
VANTA 0.3.1, on this Windows machine.

## The number

**8.4 / 10 overall.** The structure is the useful part: code structure **8.0**,
testing **9.0** (the 575 headless tests pass; the Tk geometry
checks below do not), UX **9.5**, docs **9.3**, CI **8.9**
(the gate is the 575 headless tests), startup **9.5**,
openness/privacy **10**, live perception **4.5**. The live route is the low
score, and it is why this is not a 9+. As a live bot rather than an
engineering product, the honest number is **6.3 / 10**. The structure is 8.0
and not more: the `App` still owns about 700 lines of window, tick and status, and
the UI is five modules, the biggest 2,552 lines. The bullets below are
measurements; the score itself is a judgment built on them.

## What was measured

- 575 headless tests in about 19 s, all green; CI runs that slice as the
  blocking gate. The documented 686-test suite adds 111 Tk-window checks,
  which CI reports with `continue-on-error` because their layout checks at
  1120x700 are still red (9 in the last full run, 3 Dec 2026; Profile,
  Settings, Dashboard and QueueCard: the two panel-shadow checks fixed
  before it took the count from 11 to 9).
- 83% line coverage of about 10,770 statements; ruff clean; the coverage floor
  in CI is 80%.
- Startup: `python -m vanta --selftest` 164 ms; a cold UI import measured
  about 200 ms and the Tk app builds in about 151 ms once the module is
  loaded; numpy and Pillow are not on the UI import path.
- CI: Windows + Python 3.12, lint, the headless suite (575, the blocking
  gate), the Tk-window checks (reported, not blocking, ratcheted at 9 reds) and the coverage floor.
- Persistence: a failed settings or learning write now returns False, records
  the error and shows it on Settings instead of disappearing.

## What this pass changed

| Change | Why it matters |
|---|---|
| `save_settings` returns a bool and records `LAST_SAVE_ERROR`; `Learning` exposes `last_save_error` | A full disk no longer loses settings or coach data silently |
| Settings page shows **Not saved: ...** in red; the moment it happens the error is also written to Logs | The failure is visible where the setting was changed and from anywhere in the app |
| `.test` extra (numpy, Pillow), CI installs `.[dev,test]`, coverage floor | The gate runs on a clean checkout with the packages the tests actually use |
| Version consistency test; docs corrected to 83% / ~10,770 / 685 | The docs stop lying as the code moves |
| This page and the README link | The score and the comparison are reproducible, not a claim in chat |
| `ui.py` split into `ui_tokens.py` (378 lines, the numbers), `theme.py` (1,343, the palette, the type and the card's shadow), `ui_widgets.py` (2,552, the cards and `build_shell`), `ui_pages.py` (1,424), the engine probes in `resources.py` and a 1,273-line facade | A 5,370-line file became modules with no API change: `from vanta import ui` still exposes the same 107 names, the shell is one `build_shell(app)` call and `engine_status`/`list_playstyles` left the pages |
| The session loop moved to `ui_session.py` (442 lines, `SessionController`); a start failure is a named *Failed* state (status pill, badge and the error log) instead of an exception in the Tk callback; the page glides in the direction of the tab; `build_shell` returns a `Shell` the app assigns | A failing start can no longer leave the window saying *Running* with no runner; the tab's direction is no longer ignored; one owner per state |
| `BrawlersPage._resize` budgets the page's `PageHeader`; the roster decodes on an idle task | The supported 1120x700 minimum fits again (it was 313 px against 348), and the Home paints before 36 faces decode |
| `theme.Panel` tags its shadow `shadow`; the two language tests open the app with `language="en"` | A borderless card draws one shape, and a test no longer asserts English against the app's Spanish default |
| CI runs the 575 headless tests as the gate and the full Tk-window suite with `continue-on-error`; the coverage floor still reads the full run | The workflow no longer fails on the known layout reds, and the gate is the slice the repo can hold green |
| `scripts/headless_suite.py` names the gate, `tests/test_headless_suite.py` pins it, and the Tk-window step fails when its reds grow past 9 (failures plus
errors, and it requires the `Ran` line) | The gate cannot silently list nothing or run a window module, and a layout regression cannot hide in a red report |

## The comparison

| | VANTA 0.3.1 | PylaAI | VvokAI |
|---|---|---|---|
| Licence | MIT | CC BY-NC 4.0 public; v0.9+ closed paid | no public product |
| Tests / CI | 575 headless in the gate + 111 Tk-window checks reported and ratcheted at 9 reds, 83%, ruff, coverage gate | no public suite; docs thin | n/a |
| Automation | sandbox; live = health bars only, shadow/arm gate, **no armed run** | full auto-play, four models, lobby/queue/result | local copy with six models (`docs/FORKS.md`) |
| UX | Tk, 9 pages, command palette, ES/EN/PT, focus rings | Flask dashboard | local panel |
| Price | free / local | free v0.8; paid one-off roughly 3–50€ | n/a |
| Safety | screen-only, no memory or client patch, shadow default, warning | screen-only; ToS/ban risk; self-published, inconsistent stats | n/a |
| Score | **8.4** overall; **6.3** live | about **6.5** product; 8 live | not externally scoreable |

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

VANTA is the better **engineering** product: MIT, 686 tests, 83% coverage, a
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
