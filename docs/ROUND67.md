# Round 67: a hold-line playstyle parameter and a diagnostics bundle

Date: 2026-12-16

## Sources

1. PylaAI, **PylaAI** (screen-only Brawl Stars bot with scriptable
   playstyles and a local dashboard): a playstyle carries its own tunable
   options and the dashboard is where they are read back.
   <https://github.com/PylaAI/PylaAI>
2. PylaAI pricing page, **Early Access v1.2.2**: distance and detection
   size are user-facing knobs ("keeps out of the range of shorter-range
   brawlers"), and one action produces the diagnostics a player attaches to
   a report ("find out what slows your bot down").
   <https://pyla-ai.angelfirela.dev/premium>
3. Alyp / brawlindustry, **Debug view** (screen-read bot): its Debug page
   shows the engine's view during a session beside a copyable report.
   <https://github.com/myddxyz/brawlindustry>
4. brawlfarm, **as9p/brawlfarm** (computer-vision farm tool): its panel
   keeps live settings and the state a user can inspect after a run.
   <https://github.com/as9p/brawlfarm>

## What changed

- `vanta/core/pyla.py`: `parameters.engage` (0.25..1.0) validates as a
  number beside `strafe` (`SCALAR_PARAMETERS`, `PARAMETER_KEYS`), flows
  through `apply_playstyle_options` as `options["engage"]` with the caller
  winning, and `set_field` accepts the `engage` alias and names it in the
  error line.
- `vanta/pyla.py`: `export` keeps a declared `engage` beside `strafe`, so
  an exported snapshot states the hold line that was in effect.
- `playstyles/universal.pyla` v1.9: reads `options.get("engage")`. Declared,
  `engage_px` is the attack range times that share and `_fight_point` holds
  that line instead of the pressure/zone share; omitted or unreadable it
  keeps the 0.85 line, `AGGRESSION` and the share it always used.
  `index.json` and `playstyles/README.md` name v1.9.
- `vanta/ui/pages/debug.py`: the `playstyle` card gains an `engage` row (the
  declared value or `default`, dash on a file that does not validate), and a
  **bundle** button in the header beside **copy** and **save**:
  `bundle_report()` writes `bundle-YYYYMMDD-HHMMSS.zip` under the logs folder
  with `diagnostics.txt` (one `report_lines()` builder), `console.txt` (the
  console's last 12,000 characters) and `settings.json` (version, active
  playstyle basename, saved settings). A failed write is a receipt line.
- `vanta/ui/i18n.py`: `debug.engage`, `debug.bundle`, `debug.bundled` and
  `debug.bundle_failed` in es/en/pt.
- Tests: `tests/test_engage_param.py` (16: validation, bounds, editor,
  export round-trip, the brain's hold line at default / 0.5 / 1.0 and the
  fallback on a garbage or out-of-range option),
  `tests/test_debug_brain.py` (2 new bundle cases and the `engage` row),
  `tests/test_playstyle_combat.py` pins the v1.9 header.

## Limits

- No real-device session was run; the hold line is measured on the drawn
  sandbox frames, not on a live match.
- The bundle carries the visible console tail, not the per-session JSONL
  match logs (those stay under the logs folder).
