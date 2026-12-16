# Round 65: a weave-angle playstyle parameter and a diagnostics report file

Date: 2026-12-16

## Sources

1. PylaAI, **PylaAI** (screen-only Brawl Stars bot with scriptable
   playstyles and a local dashboard): the playstyle file is where a user
   tunes behaviour without a new brain, and the dashboard is where the
   state is read back.
   <https://github.com/PylaAI/PylaAI>
2. Alyp, **brawlindustry** (screen-read Brawl Stars bot): its Debug page
   shows the engine's view during a session beside a copyable report.
   <https://github.com/myddxyz/brawlindustry>
3. brawlfarm, **as9p/brawlfarm** (computer-vision farm tool): its panel
   carries live stats and settings, and the tool is judged by what a user
   can inspect after a run.
   <https://github.com/as9p/brawlfarm>
4. Apple Human Interface Guidelines, **Feedback**: a state reads as the
   value that is in effect; a diagnostic names the failure instead of
   leaving a blank.
   <https://developer.apple.com/design/human-interface-guidelines/feedback>

## What changed

- `vanta/core/pyla.py`: `parameters.strafe` (0.0..1.0 rad) validates as a
  number beside `aggression` and the three health fractions
  (`SCALAR_PARAMETERS`, `PARAMETER_KEYS`), flows through
  `apply_playstyle_options` as `options["strafe"]` with the caller winning,
  and `set_field` accepts the `strafe` alias and names it in the error
  line. Both ends of the range are legal: 0 turns the weave off, 1.0 is
  the widest weave.
- `vanta/pyla.py`: `export` keeps a declared `strafe` beside `aggression`
  and the health fractions, so an exported snapshot states what was in
  effect.
- `playstyles/universal.pyla` v1.8: reads `options.get("strafe")` and
  keeps 0.45 rad when it is omitted or unreadable; the fighting walk's
  `rotate_movement` step uses the value instead of the fixed constant.
  `index.json` and `playstyles/README.md` name v1.8.
- `vanta/ui/pages/debug.py`: the `playstyle` card gains a `strafe` row
  (the declared value or `default`, dash on a file that does not
  validate) and a **save** button beside **copy**; `report_lines()` is now
  one builder for both, **copy** keeps the clipboard and **save** writes
  `diagnostics-YYYYMMDD-HHMMSS.txt` under the logs folder. A failed write
  is a one-line receipt in the header, never an uncaught exception.
- `vanta/ui/i18n.py`: `debug.save`, `debug.saved`, `debug.save_failed`
  and `debug.strafe` in es/en/pt.
- Tests: `tests/test_strafe_param.py` (16: validation, bounds, editor,
  export round-trip, the brain's weave at default / 0 / 1.0 and the
  fallback on a garbage or out-of-range option), two debug-save cases in
  `tests/test_debug_brain.py` and the `strafe` row assertion there,
  `tests/test_playstyle_combat.py` pins the v1.8 header.

## Verification

- `python scripts/headless_suite.py` (2777 headless), ruff, `check_english`,
  `check_readme_cli`, `check_commit_trailers`, docs number and release-doc
  tests.
- The windowed suite with `VANTA_TK=1` and the render script
  `scripts/render_pages.py` (1920x1080 and 1366x768, dark and rgb).

## Not done

- No real-device session was run; `strafe` is exercised on the sandbox API
  and the bench only. Omitted, the value is the same 0.45 rad, so the bench
  numbers are unchanged.
- The diagnostics file is text only, like the copy report; it carries no
  frames or screenshots.
