# Result and combat coverage

Measured from the saved frames under `captures/`, not from a live game.

## Screen detection

`ScreenVision` now checks the VICTORY/DEFEAT title before MATCHMAKING and
OFFER, and keeps the matched name as `outcome`. The old order returned a
result panel as OFFER or as a result with no outcome. The 1080p panels in
`captures/audit/tanda*/results/` measured 0/8 outcomes before this change and
8/8 after it. A titleless 720p panel still passes through `result_buttons` as
`Screen.RESULT`; its outcome stays `None` unless the title strip prints a
word (`VICTORY`, `DEFEAT`, `DRAW`, through the OCR fallback) or the printed
trophy sign is clear.

A Showdown rank panel has no title word, but it prints a trophy change under
the rank. `_result_trophy_sign` reads the white plus or minus glyph in the
`RESULT_DELTA` band (`0.060, 0.160, 0.170, 0.230`) and the digit beside it
with no OCR. A plus sets `outcome: victory`, a minus sets `outcome: defeat`,
with `outcome_reason: trophy_sign` and `trophy_sign: 1` or `-1`. The real
`result-rank3.png` capture reads `victory` (+3) and `result-rank4.png` reads
`defeat` (-1). A title or a rank delta read first keeps its own verdict, and
an unclear glyph leaves the outcome unknown.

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
row even when its title is gone.  The row must sit on the panel's dark bar:
the live respawn frame `result-live-20261209-010245-01.png` scored bright
0.966 and dark 0.001 at the bottom, and only its yellow goal passed the old
two-part test.  That frame shares the Showdown rank-panel geometry, so the
raw label is `result`, but its panel is not confirmed (no title, no head, no
buttons) and the cycle holds `MATCH`.

The titleless panels carry the reason in their JSON sidecar:

| frame | what it is | outcome | `outcome_reason` |
| --- | --- | --- | --- |
| `result-live-20261209-150436-02.png` | merged result panel | none | `title_missing` |
| `result-live-20261209-150056-01.png` | Game Highlight panel | none | `title_missing` |
| `result-live-20261209-010245-01.png` | live respawn (`Back in: 5`) | none | panel not confirmed |
| `result-rank3.png` | Showdown rank 3 panel | victory | `trophy_sign` |
| `result-rank4.png` | Showdown rank 4 panel | defeat | `trophy_sign` |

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

The whole-card read is the first path.  When it drops one glyph, the three
cells inside the card are read on their own; a token made only of ring glyphs
(`。`, `o`, `O`) is the zero the card printed.  The 1080p panel
`tanda38/results/result-match2.png` used to stay `n/d` on a deaths `0` and now
reads `(4, 0, 12573)`.

On the eight saved result panels, 6/8 cards read:

| capture | kills | deaths | damage |
| --- | ---: | ---: | ---: |
| `tanda25/results/result-match0.png` | 4 | 1 | 20470 |
| `tanda36/results/result-match0.png` | 5 | 3 | 39875 |
| `tanda37/results/result-match1.png` | 1 | 3 | 13125 |
| `panel-01-victory.png` | 6 | 1 | 53156 |
| `panel-02-defeat.png` | 2 | 1 | 31017 |
| `tanda38/results/result-match2.png` | 4 | 0 | 12573 |

The 720p real result `result-live-20261209-150436-02.png` reads `(2, 4, 8612)`.
Nine result frames were measured.  Seven of them have a combat row and all
seven now read it.  The other two are honest misses:
`tanda23/results/result-match2.png` and `result-match3.png` are
waiting-for-others panels with no combat row to read.

## Brawler trophies and mastery

The account total is the pill next to the trophy icon at the top left of the
lobby.  `NumberOCR.read_total` reads it at `(0.130, 0.010, 0.300, 0.100)`,
with two images that must agree: 15,710 on `profile3.png`, 15,661 on
`_lobby2.jpg` and 15,661 on `tanda38/trophies/trophy-before-manual.png`.  The
old lobby crop at `(0.610, 0.018, 0.720, 0.060)` read 12,410 on the same
frame: that is the power-point counter, not the trophy total.  The result
panel only prints the change (`+10`, `-6`).

The session's trophy count is one subtraction: the total at the start of the
process and the total now.  A fall prints as a negative number.  Per-match
deltas are not added up for this field.

The brawler grid (`brawler_grid.png`, and the pick grid at
`captures/states/state-20261209-092726-001-brawler_select.png`) prints each
card's count on the plate left of its name.  `NumberOCR.read_brawler_grid`
pairs the name box with that number and confirms it with a tight recognizer
read of the same box.  Measured on the 1920 grid: 7 of 12 visible cards read
(BULL 163, 8-BIT 201, BOLT 334, BARLEY 273, BERRY 203, BO 95, BROCK 72).  On
the 1280 pick grid: 8 of 12 (BULL 119, CARL 170, BROCK 198, ...).  A brawler
that the tight read does not confirm stays out of the map; BEA's `115` is
one: the cup glyph touches the first digit.  The brawler detail card
(`state-20261209-093519-010-brawler_select.png`) yields no map.

`NumberOCR.read_pick_brawler` names the brawler on its detail card (the
large name at the left; measured `bull` on
`state-20261209-093519-010-brawler_select.png`).  The cycle sets the pick's
brawler from that name, so a fresh run no longer keeps an empty name and a
restart does not lend a count to the wrong brawler.

`FarmSession` writes the map to `logs/farm-stats.json` as
`brawler_trophies_map` and the current brawler's count as `brawler_trophies`.
The overlay shows `Brawler Trophies` when that count exists, and
`Starting Mastery` / `Mastery` only when it does not.  The two fields are
never mixed.  A map entry stays until a later grid read confirms a new value
for that brawler; it is a real reading, not an estimate.

The selected brawler's mastery is on the pick card, not on the result panel.
`NumberOCR.read_mastery` reads the printed `N / 1000` there.

## Draw

No saved frame shows a DRAW result. `result_outcome_from_text` maps a real
`DRAW` title to `draw` when the result-button path runs its title OCR. A DRAW
with no visible PLAY AGAIN/PROCEED row has no evidence this code can read, so
it stays `unknown`.
