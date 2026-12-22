# Round 201: playstyle options and per-brawler playstyles

## What changed

- `vanta/core/playstyle_options.py`: saved values for the controls a `.pyla`
  header declares. `document_id`, `declared`, `defaults`, `same_value`,
  `clean_value`, `clean_values`, `stored_values`, `load_store`, `save_store`,
  `saved_for`, `values_for`, `update_value`, `reset_values`, `has_saved`,
  `format_number` and `format_value`. The store is `playstyle-options.json` in the app data
  folder, keyed by playstyle id. Only values that differ from the header
  default are kept. Numbers clamp to `min`/`max`; bad types fall back to the
  default; a broken file reads as empty; a failed save returns False.
- `vanta/core/pyla.py`: `apply_playstyle_options(document, options, saved)`
  merges declared option defaults, header parameters, saved values and the
  caller's options, in that order. A saved value equal to the default never
  overrides a header parameter of the same name.
- `vanta/core/brawler_styles.py`: `normalise`, `style_for`, `available_names`,
  `choices`, `next_style`, `resolve_style` and `effective_playstyle`. The
  settings key `brawler_playstyles` maps a known brawler id to one plain
  `.pyla` file name. Bad rows are dropped; a missing file falls back to the
  global playstyle.
- `vanta/core/resources.py`: `brawler_playstyles` defaults to `{}`, is
  cleaned on load and save, and the loaded default is a fresh copy.
- `vanta/core/loop.py`: `Bot.use_playstyle(playstyle, options,
  projectile_config, path)` swaps the brain of a running bot: playstyle,
  options, API version, persistent state, dodge config, shell tracker and
  `playstyle_file`.
- `vanta/core/live.py`: `build_bot` and `build_session` accept saved option
  values (`build_session` reads them only with `use_saved=True`);
  `apply_brawler_style` loads a file and swaps it onto a bot; `main` resolves
  the starting brawler's own style and full auto's `use_brawler` switches the
  style with the picked brawler.
- `vanta/core/session.py`, `vanta/core/runner.py`, `vanta/core/capture.py`:
  the app's sandbox session and the capture replay apply saved options; a
  bench and a plain build stay on the declared defaults.
- `vanta/ui/ui_playstyle_options.py`: the `playstyle options` card. One row
  per declared option: toggle, `-`/`+` stepper, cycling select button or text
  field. Every change saves at once and logs `option <name> = <value>`; a
  failed save logs `could not save the option <name>`. `reset` returns the
  file to its defaults and is enabled only when something is saved.
- `vanta/ui/pages/playstyles.py`: the options card sits between the coach and
  the file list and hides when the active file declares no options.
- `vanta/ui/pages/brawlers.py`: the pick card gains a `playstyle:` button
  that cycles `use global` and every `.pyla` file for the picked brawler.
- `vanta/ui/ui_app_actions.py`: `set_brawler_style`, `cycle_brawler_style`
  and `_effective_playstyle`; the session card shows the effective style.
- `vanta/ui/ui_session.py`: sandbox and live starts use the picked brawler's
  effective style and log `style for <brawler>: <file>` when it is an
  override; the learned row keeps that style name.
- `vanta/ui/i18n.py`: new copy in English, Spanish and Portuguese.
- `tests/test_round201.py`: 26 checks.
- `tests/test_round198.py`: the release version pin now reads 0.9.0.
- `docs/RESEARCH-0.9.0.md`: sources and design rules.

## Sample rules

- `playstyle-options.json` holds `{playstyle id: {option key: value}}`.
- Only values that differ from the header default are stored.
- Order in `options`: declared defaults, header parameters, saved values,
  caller options.
- `brawler_playstyles` holds `{brawler id: "file.pyla"}`; an empty or missing
  entry means the global playstyle.
- The Brawlers page button cycles `use global`, then every file name sorted,
  then back to `use global`.
- Full auto logs `style   <brawler> -> <file>` on a switch; a file that does
  not load keeps the current style and logs why.

## Sources

1. PylaAI home: "A playstyle for every brawler. Give each brawler in the queue its own playstyle, or keep the global one. Pyla switches playstyle with the brawler and remembers each choice for the next run." https://pyla-ai.angelfirela.dev/
2. PylaAI pricing: "One playstyle, your options. Playstyles come with options you switch right on the Dashboard... Saved per playstyle." https://pyla-ai.angelfirela.dev/premium
3. PylaAI FAQ: "Since v1.1, each brawler in the queue can have its own playstyle. Open a brawler in the queue and pick one under Playstyle, or keep Use global playstyle." https://pyla-ai.angelfirela.dev/faq
4. sonREvenge/Alyp: "In Playstyles, choose a default for the queue... give individual brawlers their own styles. Choose Default again to make a brawler follow the queue setting." https://git.832008.xyz/sonREvenge/Alyp
5. GOV.UK Design System, text input and toggle switch research: toggles for on/off, steppers for known steps. https://design-system.service.gov.uk/components/text-input/ and https://github.com/alphagov/govuk-design-system/issues/5843
6. UX Patterns Guide, spinbutton: a default value and a known step. https://uxpatternsguide.com/patterns/spinbutton/
7. FelipeCagnin2007/borabrawl: Brawl Stars bot with per-brawler settings and remote control. https://github.com/FelipeCagnin2007/borabrawl
