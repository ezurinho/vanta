# Research for round 0.9.3

Date: 2026-12-22. Scope: how desktop apps split settings into a simple and an
advanced level, where the switch belongs and how the choice is kept. Sources
read: Microsoft's "Guidelines for app settings" (Windows apps design), Toptal's
"How to Improve App Settings UX", BBMM's "Designing Settings: Progressive
Disclosure", the UX StackExchange thread on progressive reduction and
disclosure, and the nightfall-fortnite repo's own 1.10 Simple/Advanced switch
(the reference esteban named).

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| Two levels: basic by default, advanced on request | Toptal: basic settings populate the panel by default and satisfy average users; advanced settings appeal to users who want granular control. VANTA keeps simple as the default and puts the fine rows behind advanced. |
| Progressive disclosure, not a second app | BBMM and UX StackExchange: show the common settings plainly and tuck advanced ones behind a clear path. VANTA hides the fine rows in place and names them in one `more settings` card, instead of building a second settings page. |
| Keep the number of settings small | Microsoft: keep settings simple, define smart defaults and keep the number of settings to a minimum. Simple shows six rows instead of eight and three right-column cards instead of four. |
| The switch is visible and both sides are named | nightfall 1.10: a segmented `Simple` / `Advanced` control in the top bar, remembered as `ui.advanced`. VANTA's old pill only named the current mode; the new `Segmented` switch shows both sides and lights the active one. |
| Save the choice and load it at start | Microsoft: keep the selected preference outside a page that is recreated during navigation and load it when the app starts. VANTA saves `ui_mode` in settings and reads it before the first widget is built. |
| Change is immediate and visible | Microsoft: when a user changes a setting, the app should immediately reflect the change. VANTA repacks the rail and the Settings rows on the same click, with no restart. |
| Plain words, no jargon | Toptal: avoid names with jargon; describe settings in plain language. The card says `engine, tilt guard and data folders are in advanced`, the same words the rows use. |
| Leave a way back | nightfall shows a note line in Simple: "Switch to Advanced (top bar) to edit key binds, offsets and runtime info." VANTA's `more settings` card names the hidden rows and has a `switch to advanced` button beside the header switch. |

## What we implemented

1. **`T.Segmented`** (`vanta/ui/ui_controls.py`): a canvas switch with two or
   more options, a sliding thumb, hover ink, a focus ring and Left/Right keys.
   `set(value)` updates the choice; `command(value)` runs on a click or key.
2. **Header switch** (`vanta/ui/ui_shell.py`): the `mode_pill` becomes
   `mode_switch`, a `T.Segmented` with `simple` and `advanced`, wired to
   `app.set_ui_mode`.
3. **Navigation** (`vanta/ui/ui_app_navigation.py`): `set_ui_mode` normalises,
   saves `ui_mode`, updates the switch, the rail and every page that defines
   `apply_ui_mode`; `toggle_ui_mode` stays as the two-side flip.
4. **Settings** (`vanta/ui/pages/settings.py`): simple hides the record and
   tilt rows and the engine and data cards, shows the `more settings` card,
   and the fold logic measures only the visible rows and panels. Advanced
   shows all of them.
5. **Updates** (`vanta/ui/pages/updates.py`): simple hides `Check my setup`;
   advanced shows it.
6. **Copy** (`vanta/ui/i18n.py`): `settings.simple_title`, `settings.simple_note`
   and `settings.simple_open` in English, Spanish and Portuguese.
7. **Tests** (`tests/test_ui_mode.py`): the switch click and keys, the saved
   choice, the rows each mode shows, the `more settings` button and the
   Settings page fitting at 1120x700 in both modes.
