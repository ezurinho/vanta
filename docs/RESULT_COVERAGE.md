# Result and combat coverage

Measured from the saved frames under `captures/`, not from a live game.

## Screen detection

`ScreenVision` now checks the VICTORY/DEFEAT title before MATCHMAKING and
OFFER, and keeps the matched name as `outcome`. The old order returned a
result panel as OFFER or as a result with no outcome. The 1080p panels in
`captures/audit/tanda*/results/` measured 0/8 outcomes before this change and
8/8 after it. A titleless 720p panel still passes through `result_buttons` as
`Screen.RESULT`, but its outcome stays `None` unless the title strip prints a
word (`VICTORY`, `DEFEAT`, `DRAW`, through the OCR fallback).

The saved `result-live-*.png` set has 36 frames:

| category | frames |
| --- | ---: |
| result with an outcome | 9 |
| result without an outcome | 3 |
| unknown / loading / highlight | 6 |
| offer, pick, matchmaking or other transition | 16 |
| disconnect modal over a match | 2 |

The sizes were 26 at 1280x720, 8 at 1920x1080 and 2 at 800x450. The 16
transition frames are why a `result-live` name alone is not a clean positive
set: the old button rule could save a frame from the next screen while the
cycle still called it a result.

`NodeHysteresis` accepts a result panel with the measured PLAY AGAIN/PROCEED
row even when its title is gone. That lets a live match end on a titleless
panel; it does not invent an outcome.

`FarmCycle` polls the captured frames for up to `result_probe_frames` (12)
when the outcome is not readable. It sends the result action immediately when
the outcome is known, and after the probe window when it is not. The row then
stays `unknown` and the next match continues.

Unread frames are written to `captures/debug/unknown/` with a timestamped PNG
and a JSON sidecar (phase, screen, reason, signals, frame number). The raw
label is saved before the respawn hold changes UNKNOWN to MATCH, so the debug
file is the frame the reader actually saw. The cap is 120 files per run, one
per second.

## Combat card

`NumberOCR.read_result_stats` reads the first player card as one crop at two
scales. Both passes must return the same three numbers. The 1080p layout uses
the card at `(0.015, 0.735, 0.190, 0.900)`; the 720p layout uses
`(0.010, 0.750, 0.190, 0.925)`.

On the eight saved result panels, 5/8 cards read:

| capture | kills | deaths | damage |
| --- | ---: | ---: | ---: |
| `tanda25/results/result-match0.png` | 4 | 1 | 20470 |
| `tanda36/results/result-match0.png` | 5 | 3 | 39875 |
| `tanda37/results/result-match1.png` | 1 | 3 | 13125 |
| `panel-01-victory.png` | 6 | 1 | 53156 |
| `panel-02-defeat.png` | 2 | 1 | 31017 |

The 720p real result `result-live-20261209-150436-02.png` reads `(2, 4, 8612)`.
The three misses are honest: `tanda23/results/result-match2.png` and
`result-match3.png` are waiting-for-others panels without a combat row, and
`tanda38/results/result-match2.png` has a deaths `0` that OCR reads as the
letter `o`; it stays `n/d` rather than becoming a guessed zero.

## Brawler trophies and mastery

`captures/audit/brawler_grid.png` is a real brawler collection screen. Each
brawler card prints its individual trophy count under the portrait (for
example `816`, `848`, `1,003`). `profile*.png` and `troph3.png` print the
account total (for example `12610`, `12410`), not the selected brawler.

The selected brawler's mastery is on the pick screen, not on the result
panel. `NumberOCR.read_mastery` already reads the printed `N / 1000` there.
No captured brawler-detail page shows a separate mastery screen. The result
panel itself only prints the trophy change (`+10`, `-6`), never a brawler
total. The farm does not open the collection page or write a brawler-trophy
field; those per-brawler numbers are inspectable, not part of the live
session record.

## Draw

No saved frame shows a DRAW result. `result_outcome_from_text` maps a real
`DRAW` title to `draw` when the result-button path runs its title OCR. A DRAW
with no visible PLAY AGAIN/PROCEED row has no evidence this code can read, so
it stays `unknown`.
