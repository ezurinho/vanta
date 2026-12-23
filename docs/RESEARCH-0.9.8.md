# Research for round 0.9.8

Date: 2026-12-23. Scope: what the farm still misses after 0.9.7.

Sources read: Pyla-RL notes on trophy tracking (1st-4th place) and farm plan
import/export, PylaAI farm plan notes, borabrawl and brawlfarm state notes,
the VANTA farm logs under `%LOCALAPPDATA%\Vanta\logs`, and the real captures
in `captures/audit` (`result-rank3.png`, `result-rank4.png`,
`result-01-final.png`, `result_proceed_720.png`, `m3_result.png`,
`brock_end.png`, `m2_live2.png`).

## What the other bots and the captures showed

| Gap | What the sources or captures show | What VANTA did before this round |
| --- | --- | --- |
| Titleless result outcome | Pyla-RL tracks 1st-4th place on Showdown panels. The real `result-rank3.png` panel prints `+3` and `result-rank4.png` prints `-1` under the rank. | `ScreenVision` accepted the rank panel as `result`, but the outcome stayed `None` (`title_missing`), so the ledger row said `unknown` and History / Dashboard lost the result. |
| Farm plan sharing | Pyla-RL and PylaAI let a player keep and move a farm plan. The plan is a short list of brawler names with a trophy target. | The plan lived only in `settings.json`; the Brawlers page could cycle one brawler at a time and there was no text form, no copy or paste, and no CLI to set, export or import it. |

## What we implemented

1. **Trophy sign reader** (`vanta/core/fullauto.py`): new `RESULT_DELTA`
   band (`0.060, 0.160, 0.170, 0.230`) and `_result_trophy_sign`. It finds
   white connected components in the band, accepts a plus (aspect 0.65 to
   1.45, at least 0.20 of the band height) or a minus (aspect at least 2.2,
   at most 0.22 of the band height, at least 0.25 of the band height wide)
   only when a digit component sits to its right on the same row. It returns
   `+1`, `-1` or `None`; no OCR and no guessed outcome. In the `result_buttons`
   branch it runs after the title and rank delta checks, sets `outcome`,
   `outcome_reason: "trophy_sign"` and `trophy_sign`. Real captures:
   `result-rank3.png` reads `victory` (+1), `result-rank4.png` reads `defeat`
   (-1), the titled panels keep `outcome_reason: "title"`, and `m2_live2.png`
   stays unknown.
2. **Plan text and CLI** (`vanta/core/farmplan.py`, `vanta/core/plan_cli.py`,
   `vanta/__main__.py`): `plan_text` writes `bull=500, piper=1000`;
   `parse_plan_text` reads ids or display names with `=`, `:` or one space,
   updates a repeated brawler, and raises `ValueError` on a bad row, unknown
   brawler, bad target or a full queue (12). `python -m vanta plan` shows the
   saved plan, `--set PLAN` replaces it, `--clear` empties it, `--export PATH`
   writes the text file and `--import PATH` reads it. It uses the same
   `load_settings` / `save_settings` path as the app, so `VANTA_CONFIG`
   isolates it.
3. **Brawlers page copy and paste** (`vanta/ui/pages/brawlers.py`,
   `vanta/ui/i18n.py`): the pick card gains `copy plan` and `paste plan`
   ghost buttons beside `plan`. Copy puts the plan line on the clipboard and
   logs `plan copied · N brawlers` or `no plan to copy`. Paste reads the
   clipboard, saves the plan and refreshes the card, or logs `bad plan · ...`
   / `the clipboard has no plan` and keeps the old plan. Labels and log lines
   are in Spanish, English and Portuguese.
4. **Tests** (`tests/test_round209.py`, 14 checks): the synthetic plus and
   minus frames, a sign without digits and a wrong shape, the real rank 3 and
   rank 4 captures, a titled panel keeping its title verdict, the plan text
   round trip, separators and display names, bad rows and a full queue, the
   CLI set / show / export / clear / import flow, a bad plan keeping the old
   one, missing files and a failed save, an empty `--set`, the main
   entrypoint routing `plan`, and the windowed copy / paste buttons.

## What we did not do

- **OCR for the trophy number**: the sign gives the verdict without OCR;
  the number itself stays unread and is not guessed.
- **Automatic emulator start**: MuMu stays closed on the owner's PC while
  the crew works.
- **Multi-instance farms**: one MuMu instance and a low CPU are the owner
  rule.
- **Cloud sync or a web UI**: VANTA stays local and sends nothing.

## Sources

- https://github.com/PylaAI/Pyla-RL
- https://github.com/PylaAI/PylaAI
- https://github.com/FelipeCagnin2007/borabrawl
- https://github.com/myddxyz/brawlindustry
