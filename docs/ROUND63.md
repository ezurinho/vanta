# Round 63: auto next as off, next match or rematch

Date: 2026-12-16

## Sources

1. Apple Human Interface Guidelines, **Toggles**: a toggle is for two opposing
   values; a set of more than two mutually exclusive options belongs on radio
   buttons or a labelled choice control.
   <https://developer.apple.com/design/human-interface-guidelines/toggles>
2. U.S. Web Design System, **Segmented button group**: avoid ambiguity of the
   current state; check every option is readable before shipping.
   <https://designsystem.digital.gov/button-group/button-group--segmented>
3. Nielsen Norman Group, **Toggle-Switch Guidelines**: match the control to the
   number of choices and state the consequence in the label.
   <https://www.nngroup.com/articles/toggle-switch-guidelines>
4. Supercell, **Brawl Stars**: the result panel offers `PLAY AGAIN` (rematch)
   and `PROCEED` (back to lobby); earlier live runs showed a rematch started
   outside the prewarm was followed by idle kicks.
   <https://supercell.com/en/games/brawlstars/>

## What changed

- `vanta/core/resources.py`: `AUTO_NEXT_MODES = ("off", "next", "rematch")`
  and `auto_next_mode` in the defaults. `load_settings` migrates old boolean
  files (`false` -> off, `true` -> next); `save_settings` keeps the boolean
  and the mode in sync even when a caller only passes the old flag.
- `vanta/core/farm.py`: `FarmCycle(rematch=False)`. Next match stays the
  default: `continue_result`, then lobby PLAY. Rematch taps `result_again`
  once, retries while the panel stays, falls back to `continue_result` when
  the tap is refused, keeps `_play_owned` across the new match frame and
  records `flow` in `summary()`.
- `vanta/core/live.py`: `--rematch` and `--no-fullauto` flags wired to the
  farm cycle. `vanta/ui/ui_live.py` maps the saved mode to the flags.
- `vanta/ui/pages/settings.py`: cycling ghost button (`off`, `next match`,
  `rematch`) with the hint changing per mode; `vanta/ui/i18n.py` strings in
  es/en/pt. `vanta/ui/ui_session.py` names the countdown by flow.
- `vanta/ui/app.py` + `ui_app_actions.py`: one setter
  (`set_auto_next_mode`) owns mode, boolean, save and timer cancel; the old
  `set_auto_next(bool)` remains as a compatibility wrapper.

## Verification

- `tests/test_farm_cycle.py:RematchFlowTest` (4): rematch taps PLAY AGAIN and
  owns the next match; retries on a staying panel; refused tap falls back;
  shadow rehearsal through `ShadowDevice` records two taps and sends nothing.
- `tests/test_ui_app.py`: mode round-trip, legacy migration and the button
  cycle saving each mode. `tests/test_ui_live_route.py`: live command flags.
- `python scripts/headless_suite.py`, ruff, `check_english`, docs number and
  release-doc tests, and the hidden-window Settings fit test.
- Shadow run uses a hidden Tk root (`VANTA_TK=1`); no window is shown, no
  emulator or game is opened, and no input is sent without `--arm`.
