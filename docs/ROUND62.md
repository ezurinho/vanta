# Round 62: a gadget threshold and the combat answer on Debug

Date: 2026-12-15

## Sources

1. Supercell, **Brawl Stars gadgets** (public game rules): a brawler carries
   one gadget charge per life, so when to spend it is a threshold on the same
   health bar `player_hp` already reports.
   <https://supercell.com/en/games/brawlstars/>
2. PylaAI, **playstyles and parameters**: a playstyle header can declare
   validated parameters the engine passes to the file as options.
   <https://github.com/PylaAI/PylaAI>
3. Nielsen Norman Group, **Diagnostics and error messages**: a diagnostic
   screen names the decision and its reason, not only the numbers it read.
   <https://www.nngroup.com/articles/error-message-guidelines/>

## What changed

- `vanta/core/pyla.py`: `parameters.gadget_hp` (0.05..0.95) validates as a
  number beside `withdraw_hp` (`HP_PARAMETERS`), flows through
  `apply_playstyle_options` as `options["gadget_hp"]` with the caller winning,
  and `set_field` accepts the `gadget_hp` alias. The unknown-key message names
  all four parameters.
- `vanta/pyla.py`: `export` keeps `gadget_hp` when the template declares it.
- `playstyles/universal.pyla` v1.6: reads `options.get("gadget_hp")`. Declared,
  the one gadget charge is spent below that fraction and re-arms above
  `min(0.95, max(0.62, line + 0.10))`; omitted, the gadget keeps the withdraw
  threshold it always used. `index.json` and `playstyles/README.md` name v1.6.
- `vanta/core/api.py`: `PlaystyleAPI.last_view` keeps the combat answer the
  playstyle saw on the last frame, so a reader does not recompute it.
- `vanta/core/runner.py`: `decision_snapshot(bot)` turns that view into the
  `decision` block of the frame message: target distance in tiles and health,
  the super gate (`fire`, `chance`, `reason`), the shells in the air and the
  reloading bodies. A frame with no view reports `None`, never a zero.
- `vanta/ui/pages/debug.py`, `vanta/ui/i18n.py`: the `last frame` card gains
  `target`, `super` and `shells` rows (nine keys in en, es and pt); the copy
  report keeps each row's full line, reason included.
- Tests: `tests/test_gadget_param.py` (15) and
  `tests/test_debug_decision.py` (8).

## Not done

- No real-device session was run; the gadget threshold is measured on the
  sandbox detector, not on a live match.
- The Debug rows read the sandbox's own frame: the live route fills the same
  block only when its runner emits it, and no live session has been recorded.
