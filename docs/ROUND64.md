# Round 64: a super threshold and the active playstyle on Debug

Date: 2026-12-16

## Sources

1. Supercell, **Brawl Stars supers** (public game rules): a super charges once
   per life and is spent on the tap, so *when* to spend it is a threshold on
   the same `player_hp` bar the gadget and the withdraw rule already read.
   <https://supercell.com/en/games/brawlstars/>
2. Apple Human Interface Guidelines, **Feedback**: a state reads as the value
   that is in effect; a blank cell makes the reader guess whether it is zero,
   missing, or the default.
   <https://developer.apple.com/design/human-interface-guidelines/feedback>
3. Nielsen Norman Group, **Error message guidelines**: a diagnostic names the
   file, the field and the expected value instead of only failing.
   <https://www.nngroup.com/articles/error-message-guidelines/>

## What changed

- `vanta/core/pyla.py`: `parameters.super_hp` (0.05..0.95) validates as a
  number beside `withdraw_hp` and `gadget_hp` (`HP_PARAMETERS`,
  `PARAMETER_KEYS`), flows through `apply_playstyle_options` as
  `options["super_hp"]` with the caller winning, and `set_field` accepts the
  `super_hp` alias. `describe_file(path)` validates one header without running
  the body and returns `{ok, error, id, name, parameters}`; a missing path or
  a broken field is a reason string, never an exception.
- `vanta/pyla.py`: `export` keeps `super_hp` (and the other two health
  fractions) when the template declares it.
- `playstyles/universal.pyla` v1.7: reads `options.get("super_hp")`. Declared,
  the super is held above that health fraction and spent at or below it on
  both super paths (the engine's `super_shot` gate and the fallback
  `super_charged` gate); the held reason (`held: hp above super_hp`) goes to
  `persistent_data["super_reason"]` with the engine's own reason. Omitted, the
  engine's hit-chance gate alone decides. A frame with `player_hp = None`
  never vetoes the super. `index.json` and `playstyles/README.md` name v1.7.
- `vanta/ui/pages/debug.py`, `vanta/ui/i18n.py`: the Debug page gains a
  `playstyle` card in the left column under `files`: six rows in two columns
  (file, `aggression`, `withdraw_hp`, `gadget_hp`, `super_hp`, `dodge`), the
  declared value or `default` where the engine's own value applies. A file
  that does not validate shows its own error line under the card and the rows
  print a dash. The copy report gains the same heading between `files` and
  `engine` (five groups). The card is re-read on every show.
- Tests: `tests/test_super_param.py` (18: validation, editor, export, the
  engine-gated and fallback super paths, unknown health, garbage option) and
  `tests/test_debug_brain.py` (8: `describe_file` and the Debug rows, valid,
  broken, re-read on switch).

## Not done

- No real-device session was run; the super threshold is exercised on the
  sandbox detector and the API's combat view, not on a live match.
- `super_hp` holds the super above the line; it does not change the engine's
  hit-chance gate itself, so a low-health super is still only fired when the
  gate says the shot lands.
