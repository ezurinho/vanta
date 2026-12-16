# Round 61: all-time records and a withdraw threshold

Date: 2026-12-15

## Sources

1. BrawlTools, **Brawl Stars stats tracker**: players expect a record book
   beside the window charts (best session, best day, most damage).
   <https://brawltools.gg/>
2. PylaAI, **playstyles and parameters**: a playstyle header can declare
   validated parameters the engine passes to the file as options.
   <https://github.com/PylaAI/PylaAI>
3. Supercell, **Brawl Stars health and damage** (public game rules): health is
   a 0..1 fraction the HUD already reports, so a retreat threshold is a
   fraction, not a pixel count.

## What changed

- `vanta/core/pyla.py`: `parameters.withdraw_hp` (0.05..0.95) validates as a
  number, flows through `apply_playstyle_options` as `options["withdraw_hp"]`
  with the caller winning, and `set_field` accepts the `withdraw_hp` alias.
- `vanta/pyla.py`: `export` keeps `withdraw_hp` when the template declares it.
- `playstyles/universal.pyla` v1.5: reads `options.get("withdraw_hp")` and
  disengages below that fraction when present; omitted, the computed mode,
  solo and pressure thresholds stay. `index.json` and `playstyles/README.md`
  name v1.5.
- `vanta/core/records.py`: `record_stats(entries)` — longest session, fastest
  win, most kills, most damage, biggest day and best win-rate day (minimum
  three decided matches), skipping draws, failed runs, zero-second clocks and
  damaged rows. `history_week.week_records()` reads the cached index rows.
- `vanta/ui/pages/history_cards.py`, `vanta/ui/pages/history.py`: the
  `RecordsCard` in the History stack, fed in `_show`.
- `vanta/ui/i18n.py`: ten `history.records.*` keys in en, es and pt.
- Tests: `tests/test_withdraw_param.py` (12) and `tests/test_records.py` (10).

## Not done

- No real-device session was run; the retreat is measured on the sandbox
  detector, not on a live match.
- The records are over decided matches only: a session that failed or drew has
  no record, though its minutes still count in the History totals.
