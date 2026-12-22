# Round 203: panic key, session time limit, playstyle import

## What changed

- `vanta/core/panic.py`: `PANIC_KEY = "ctrl+alt+s"`, `parse`, `normalise`,
  `label`, `stop_file`, `write_stop_file`, `clear_stop_file`,
  `PanicListener` and the Windows `RegisterHotKey` backend. A bare letter,
  digit or named key is refused; a function key alone is allowed. The
  listener reports a taken key as `False` with `error` set instead of
  raising. `write_stop_file` writes the same `%TEMP%\vanta.stop` file the
  live engine already watches; `clear_stop_file` removes a request the
  window's own runner never read, so a later live run never sees a stale
  stop.
- `vanta/core/limit.py`: `LIMIT_STEPS = (0, 30, 60, 120, 240)`,
  `normalise_limit`, `next_limit`, `limit_state` and `limit_reached`. A
  missing or damaged elapsed value reads as zero, never as reached.
- `vanta/core/playstyle_import.py`: `free_name` and `import_playstyle`. The
  file is parsed with `pyla.parse_file`, copied under a free name (against
  the user folder and the bundled folder) and written with
  `pyla.save_document`, so it is validated, atomic and id-unique. A file
  already in the user folder is refused with `already in the playstyles
  folder`.
- `vanta/core/resources.py`: `session_limit` defaults to 0 and is cleaned on
  load (`0, 30, 60, 120, 240`).
- `vanta/ui/pages/home.py`: the goal line's second row gains a `limit`
  button (cycles and saves `session_limit`) and the `Ctrl+Alt+S` keycap with
  `stop`. `_stop_layout` now also cancels the pending `_size_strip` job on
  destroy.
- `vanta/ui/pages/playstyles.py`: the header gains an `import` button.
- `vanta/ui/theme.py`: new `plus` icon.
- `vanta/ui/ui_app_actions.py`: `import_playstyle`, `start_panic_key`,
  `stop_panic_key`, `_panic_fired` and `panic_stop`.
- `vanta/ui/app.py`: `_panic_pending` and `panic_listener` start empty;
  `run_ui` calls `start_panic_key` for a real launch only.
- `vanta/ui/ui_app_lifecycle.py`: the tick consumes `_panic_pending`;
  `_close` stops the listener.
- `vanta/ui/ui_session.py`: `_limit_at` deadline, `_limit_stop`, the check in
  `_poll`, and the deadline cleared on stop, goal stop, finished chain,
  finished live route and stall.
- `vanta/ui/i18n.py`: new copy in English, Spanish and Portuguese.
- `tests/test_round203.py`: 28 checks.
- `tests/test_round198.py`: the release version pin now reads 0.9.2.
- `tests/test_round201.py`: the fake page app gains the `import_playstyle`
  stub the Playstyles page now asks for.
- `docs/RESEARCH-0.9.2.md`: sources and design rules.

## Sample rules

- A panic chord needs a modifier unless it is a function key (`F1` to `F12`).
- The panic callback never touches Tk: it writes the stop file and sets a
  flag; the tick stops the session on Tk's thread.
- The panic key is registered only by `run_ui`; tests and the selftest build
  the window directly and never take a system key.
- The session limit belongs to one sitting: the deadline is set on the first
  start and kept across auto-next matches; Stop, a finished chain, a finished
  live route or a stall clears it.
- An import never overwrites: a taken name gets `-2`, `-3`, and a bundled
  name gets the same suffix so the bundled file is never shadowed.
- A used playstyle id is refused with the parser's sentence; nothing is
  written.

## Sources

1. DeskUse, "Staying in control: emergency stop, human yield and takeover":
   global hotkey, tray menu and stop button; the kill switch runs at the
   action layer. https://huuufu.github.io/deskuse/concepts/human-control/
2. KeyRoutines getting started: tray app, panic stop cancels every run at
   once, panic hotkey from anywhere. https://keyroutines.com/guides/getting-started
3. MCEC, "Emergency stop and provisioning": one keystroke from any focused
   window, a chord no app uses, loud feedback. https://tig.github.io/mcec/safety-emergency-stop-and-provisioning.html
4. Agentic UX Patterns, "Kill Switch, Pause & Resume": consistent labels,
   pause is not destructive. https://agenticuxpatterns.com/patterns/kill-switch-pause-resume
5. PylaAI home, pricing and FAQ: playstyles are `.pyla` files in a folder,
   shared in a Discord channel; per-playstyle options. https://pyla-ai.angelfirela.dev/ and https://pyla-ai.angelfirela.dev/faq
6. Microsoft, "Notifications (Design basics)": a notification is for events
   unrelated to the user's activity and must not be critical. https://learn.microsoft.com/en-us/windows/win32/uxguide/mess-notif
7. Official Brawl Stars API overview: trophy sync needs an account token;
   VANTA stays screen-only. https://developer.brawlstars.com/
