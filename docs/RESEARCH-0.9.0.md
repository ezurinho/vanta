# Research for round 0.9.0

Date: 2026-12-22. Scope: how Brawl Stars bots let a user change a playstyle
without editing the file, and how they pick a playstyle per brawler. Sources
read: the PylaAI home, pricing and FAQ pages, the sonREvenge/Alyp README, the
borabrawl README, the GOV.UK Design System text input page and toggle switch
discussion, and the UX Patterns Guide spinbutton page.

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| A playstyle carries its own controls | PylaAI sells "One playstyle, your options": toggles and numbers right on the dashboard, saved per playstyle. A user should not edit a `.pyla` body to turn aimbot off or change a distance. |
| The file already declares the controls | VANTA's `.pyla` header already has an `options` list (toggle, number, select, text) with defaults, ranges, steps and choices. The missing part is a place to store the chosen values and a panel to change them. |
| One brawler, one playstyle | PylaAI: "Give each brawler in the queue its own playstyle, or keep the global one. Pyla switches playstyle with the brawler and remembers each choice for the next run." Alyp has the same rule: a default for the queue, and a style per brawler, with Default to follow the queue again. |
| Keep the global choice easy to return to | Both tools keep "use global" as the first choice. A missing or broken override falls back to the global file, never to a dead end. |
| Toggles for on/off, steppers for known steps | GOV.UK research found users read a toggle switch faster than two state buttons. The UX Patterns Guide puts a stepper where the value has a default and a known step. A free number field is for large ranges or exact entry. |
| Save only what changed | A saved copy of a default goes stale when the playstyle author changes the default. Storing only values that differ from the header default keeps new defaults flowing to users who never touched the control. |

## What we implemented

1. **Saved option values** (`vanta/core/playstyle_options.py`): one JSON file
   `playstyle-options.json` in the app data folder, keyed by playstyle id.
   Every value is cleaned against the header: toggles must be booleans,
   numbers are clamped to `min`/`max`, selects must be one of the choices,
   text must be a string. Unknown keys and values equal to the default are
   dropped. A broken file reads as empty; a failed save returns False.
2. **Runtime order** (`vanta/core/pyla.py`): `apply_playstyle_options` merges
   the declared defaults, then the header parameters, then the saved values,
   then the caller's own options. A saved value equal to the default never
   overrides a header parameter of the same name.
3. **Where saved values apply**: live runs (`build_session` with
   `use_saved=True`), the app's sandbox session (`Runner`), the capture replay
   and every brawler style swap. A bench and a plain `session.build` stay on
   the declared defaults, so a seed plays the same on every machine.
4. **Playstyles page card** (`vanta/ui/ui_playstyle_options.py`): one row per
   declared option. Toggle for on/off, `-` and `+` stepper for numbers, a
   cycling button for selects, a text field for text. Every change saves at
   once and logs the option and value. A `reset` button returns the file to
   its defaults and is enabled only when something is saved.
5. **Per-brawler playstyle** (`vanta/core/brawler_styles.py`): settings key
   `brawler_playstyles` maps a known brawler id to one plain `.pyla` file
   name. The Brawlers page pick card has a `playstyle:` button that cycles
   `use global` and every file. Full auto switches the brain when it picks a
   brawler; a single-brawler run starts with that brawler's own file. A
   missing file falls back to the global one.
6. **Brain swap** (`Bot.use_playstyle` in `vanta/core/loop.py`): swaps the
   playstyle, its options, API version, dodge config, shell tracker and
   persistent state on a running bot without rebuilding the world or the HUD.
7. **Tests** (`tests/test_round201.py`, 26 checks): option cleaning, clamping,
   store round trip, broken store, failed save, apply order, playstyle body
   reading a saved value, build paths, brain swap, per-brawler map, settings
   round trip, the panel controls and the Brawlers page cycle.

No runtime dependency was added and no network call was added.
