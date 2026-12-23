# Round 204: simple and advanced workspace

## What changed

- `vanta/ui/ui_controls.py`: new `Segmented` control. A rounded track with
  two or more options, a copper thumb under the active side, hover ink, a
  focus ring and Left/Right keys. `set(value)` updates the choice and slides
  the thumb when the window animates; `command(value)` runs on a click or a
  key. `theme.py` exports it through the existing `ui_controls` star import.
- `vanta/ui/ui_shell.py`: the header's `mode_pill` is now `mode_switch`, a
  `T.Segmented` with `simple` and `advanced` wired to `app.set_ui_mode`. The
  `Shell` dataclass carries `mode_switch` instead of `mode_pill`.
- `vanta/ui/ui_app_navigation.py`: `set_ui_mode(mode)` normalises the value,
  saves `ui_mode` in settings, updates the switch, the rail and every page
  that defines `apply_ui_mode`; `toggle_ui_mode()` flips between the two
  sides. `_apply_ui_mode` still leaves an advanced-only page for Home when
  the workspace becomes simple.
- `vanta/ui/pages/settings.py`: `apply_ui_mode()` hides the record toggle and
  the tilt guard row in simple, hides the engine card and the data folders
  and shows the new `more settings` card with a `switch to advanced` button.
  Advanced shows every row and card. `_set_left_state` and `_apply_right`
  count only the rows and panels the current mode shows, so the fold logic
  fits both modes. The pending About fit job is cancelled on destroy.
- `vanta/ui/pages/updates.py`: `apply_ui_mode()` hides the `Check my setup`
  button in simple and shows it in advanced.
- `vanta/ui/i18n.py`: `settings.simple_title`, `settings.simple_note` and
  `settings.simple_open` in English, Spanish and Portuguese.
- `tests/test_ui_mode.py`: 7 checks (the switch click and keys, the saved
  choice, the rows each mode shows, the `more settings` button and the
  Settings page fitting at 1120x700 in both modes).
- `tests/test_ui_app.py`: the `_window` helper takes `ui_mode`; the About
  fold test runs in advanced, where the full right column is shown.
- Version 0.9.3 and docs: README, RELEASE_NOTES, RELEASES, FEATURES, QUALITY,
  ARCHITECTURE, UI, RESEARCH-0.9.3 and this file.

## Why

Esteban asked for a simple and an advanced mode in every UI, like
nightfall-fortnite: simple is the basic, clean workspace with no odd options;
advanced is everything (fine settings, debug, options); the switch is visible
in the header and the choice is saved. VANTA already had a simple/advanced
pill that hid advanced pages; this round turns it into a real two-side switch
and makes simple hide the fine settings inside the pages that stay visible.

## Checks

- `python -m ruff check .` clean.
- `python scripts/headless_suite.py`: 3179 tests OK (skipped=49).
- Windowed: `tests.test_ui_mode` (7), `tests.test_ui_updates_fit` (13),
  `tests.test_ui_app` (full), `tests.test_ui_home_goal`,
  `tests.test_ui_playstyles_state`, `tests.test_ui_playstyle_count`,
  `tests.test_ui_structure` and `tests.test_guard_streaks_recap` green.
- `tests.test_docs_numbers`, `tests.test_release_doc`, `tests.test_i18n`,
  `tests.test_brand` and `tests.test_round198` green.
