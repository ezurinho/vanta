# Research for round 0.9.2

Date: 2026-12-22. Scope: how automation tools let a user stop a run from any
window, how they cap a sitting, and how Brawl Stars bots handle playstyle
files shared by other users. Sources read: the DeskUse human-control page,
KeyRoutines' getting-started guide, the MCEC emergency-stop page, the
Agentic UX Patterns kill-switch page, the PylaAI home, pricing and FAQ pages,
the Microsoft notifications design guide and the official Brawl Stars API
overview.

## What the sources agree on

| Rule | What it means for VANTA |
| --- | --- |
| One key stops everything, from any window | DeskUse, KeyRoutines and MCEC all put a system-wide hotkey above the app window: the user is watching the game, not the bot's window. A Stop button inside the window is not reachable when another window has focus. |
| The chord must not be one apps use | MCEC picks a four-key chord no app uses; KeyRoutines uses Ctrl+Alt+Shift+Backspace. VANTA picks `Ctrl+Alt+S`: one hand, not used by Windows or common apps, and a bare letter is refused so typing is never stolen. |
| Stop is instant and latched | The kill switch runs below the planner and gives up the work at once; no confirm step. VANTA writes the stop file the live engine already watches and stops the run on the next tick (50 ms), with no confirm. |
| Say what happened | MCEC shows a loud banner and an audit line; KeyRoutines shows a tray status. VANTA logs `panic key · session stopped` (or `nothing running`) and shows the keycap on Home. |
| A taken key is not a crash | A global hotkey can already belong to another app. The app logs `panic key off · Ctrl+Alt+S · key is used by another app` and keeps running. |
| A sitting needs a clock, not only a count | The daily goal counts matches and the tilt guard counts losses. A fixed sitting (30, 60, 120 or 240 minutes) is the third way to stop: one button cycles it, the deadline is set when the sitting starts and kept across auto-next matches. |
| Do not pop a window for a routine event | Microsoft's notification guide: a notification is for events unrelated to the user's activity and must not be critical. VANTA keeps the limit and panic feedback in the log and on Home, never in a popup. |
| Playstyles travel as files | PylaAI's FAQ: playstyles are `.pyla` files in a folder, shared in a Discord channel. A user who downloads one should not have to find the app data folder by hand. |
| Never overwrite what is already there | An import that overwrites a file or shadows a bundled playstyle loses the user's edits. A free name (`demo-2.pyla`, `universal-2.pyla`) keeps both files, and the engine's own parser decides whether the file is valid. |
| No account, no API | PylaAI syncs trophies from the Brawl Stars API with an account token. VANTA is screen-only and has no account system, so this round adds no network call and no token. |

## What we implemented

1. **Panic key** (`vanta/core/panic.py`): `parse`, `normalise` and `label`
   are pure; `PanicListener` registers `Ctrl+Alt+S` with `RegisterHotKey` on a
   small message-loop thread (Windows only, injectable backend for tests) and
   calls back on `WM_HOTKEY`. The callback writes `%TEMP%\vanta.stop` and
   sets a flag; the window's tick stops the session on Tk's thread, so the
   listener never touches Tk. `run_ui` starts it for a real launch only; a
   test or the selftest never takes a system key. Home's goal line shows the
   keycap and `stop`.
2. **Session time limit** (`vanta/core/limit.py`): steps off, 30, 60, 120
   and 240 minutes, saved as `session_limit`. Home's goal line has a `limit`
   button that cycles and saves. `SessionController` sets the deadline when a
   sitting starts, keeps it across auto-next matches and stops the sitting at
   the limit (`session limit reached · 60 min · session stopped`), cancelling
   a waiting next match. Off by default; a damaged value or a limit of zero
   never stops anything.
3. **Playstyle import** (`vanta/core/playstyle_import.py`): checks the file
   with `pyla.parse_file`, picks a free name against the user folder and the
   bundled folder, and writes it with `pyla.save_document` (validated,
   atomic, unique id). The Playstyles page header has an `import` button that
   opens the file dialog; a broken file or a used id is logged with the
   parser's own sentence.
4. **Layout fix**: the Home page cancels its pending `_size_strip` job when
   it is destroyed, so a window closed right after opening no longer prints a
   Tcl error.
5. **Tests** (`tests/test_round203.py`, 28 checks): parsing, labels, the
   listener with a fake backend, the stop file, the window tick, the limit
   rules, settings round trip, the controller stop and auto-next cancel, the
   import rules and the UI button, and the copy in three languages.

No runtime dependency was added and no network call was added.
