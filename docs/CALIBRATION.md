# HUD calibration

Reference capture: `docs/calibration/mumu-default.webp` — MuMu Player, default
controls and default game settings, 1297x780. The copy that travelled through
chat may have been rescaled; the pixels below were measured on this file.

## What the game actually draws

| Thing | Where it is |
|---|---|
| Health bar | a 6 px strip, as wide as the brawler, about 0.8 sprite heights above its feet |
| Ammo pips | three segments under the bar, same width, gap 4 px |
| Super button | (1208, 589), charge ring at r ≈ 65 |

Measured on the capture:

- brawler box `(623, 389, 693, 459)` → 70x70
- health bar `x 621..691, y 331..336` (71 px wide, 6 px tall)
- ammo pips `y 340..347`, three runs of 22–23 px under that same span

This is why the reader changed: health and ammo are **not** in fixed screen
corners in the real game. They float above the brawler, so the sprite is the
anchor and the resolution stops mattering.

`read_overhead` finds the pair: a thin strip plus a row of three segments of a
third of its width. The strip is anchored to the bar's own dark track (navy,
BGR 98/48/49 on a real 1080p frame): the fill starts at the sprite's left
edge and only the fill shrinks, so a wounded bar is measured against its
track and not against itself. The trophy counter printed over the bar is not
mistaken for health, and a bush, a gem or a name tag is not followed by the
track or by pips.

## What it reads

    python -m vanta.hudprobe docs/calibration/mumu-default.webp --box 623,389,693,459

    frame 1297x780
    hp    100%
    ammo  3/3
    super 25%
    clock n/a

- **hp and ammo: correct.** The screenshot shows a full bar and three pips.
- **super: not calibrated.** The ring on this capture is not a bright arc, so
  25% is noise. One capture with the super charged and one with it empty are
  needed before trusting `super_charge`.
- **clock: n/a.** This mode (Showdown/duo) has no clock; the zone stays the
  16:9 default and is only used when a clock is on screen.

## Real capture

[`calibration/real/`](calibration/real/) has a 1920x1080 ADB capture from a
live MuMu instance, its geometry and what `--shot`/`--replay` reported on it.
It is the launcher, not a match: Brawl Stars was not open. Use it to check the
capture path; the HUD numbers still need a real match frame.

## Before trusting any of this

`docs/calibration/mumu-default.webp` is a MuMu window, not the game viewport:
its title bar ("Android Device / Brawl Stars") and the on-screen key overlay
(W A S D, Space, E, Q, Ctrl, R, F) are inside the frame. Every zone that is a
fraction of the whole capture is displaced by that chrome, and the super is
the visible casualty: the zone centre (1209, 589) sits about 50 px right of
the button (the one under the "E" label, near 1158, 588), and the reader
samples at r = 0.42 x min(zone) = 65 px while the ring is closer to 50 px, so
a full ring reads 25% and `Bot`'s `super_charge >= 0.95` never arms.

Recalibrate, and record the dataset, from a viewport-only capture with the key
overlay hidden. The super needs one frame charged and one empty, the clock a
mode that draws one, and the tap targets a frame per action.

## A 1080p screencap, not a window

`docs/calibration/showdown-duo-1080p.webp` is a `screencap` from a live Duo
Showdown match on this machine (1920x1080, no window chrome, captured with
`python -m vanta.live --shot --source adb`). It is the frame that fixed two
detector errors no drawn frame could show:

| What the frame shows | BGR measured | What it means |
|---|---|---|
| the player's bar, 112x12 | (54, 219, 71), green | the player is the green bar at the camera anchor |
| the teammate's bar, 95x8 | (253, 224, 2), cyan | a second body on this side is cyan, not green |
| the "Teams left" band | (161, 48, 86), desaturated pink | not a bar: a real bar's red is >120 above both other channels |
| the pink ground | (97, 59, 132) | not a bar, for the same reason |

The detector now masks cyan as `mate` and the red test is strict enough that
the pink band is not a health bar. Both are pinned by
`tests/test_screenvision.py::RealDuoCaptureTest`.

`docs/calibration/showdown-duo-damaged-1080p.webp` is the same viewport with
the player at 77%: the 111 px bar has 86 px lit, the trophy counter "4975" is
printed in white over it, and the three pips are full. It is the frame that
broke the old HUD: scanning down from 160 px above the body found the
counter's bright outline and read 13% for a player at 77%. The bar is now
found by its dark track, and `RealDamagedCaptureTest` pins the real frame plus
a repaint at 60/50/45/40/35/30/20/15%, where the player must still be found
with the right health. Below that the fill is 4 px at half scale and the
scan's floor drops it, so 10% is the documented edge.

The same frame has the score panel in the top-right corner: the two players'
trophy totals ("6680"/"9770") are drawn on cyan strips 90 px wide, and the
scan read them as two extra teammates at 81% width and 12% height. A
`mate` bar in that corner box (right of 70% width, above 22% height) is the
panel, not a body, and is skipped. A teammate that really stands in that
corner is lost, which is the cheaper mistake: a phantom teammate walks the
brain toward the HUD.

## Notes

- The super and clock zones are fractions of the whole captured window. If the
  capture is only the game viewport, they shift; health and ammo do not.
- Pyla-style HUDs that draw the pips in a corner still work: when no pips are
  found above the brawler, the reader falls back to the layout zones.
- Defaults for touch targets live in `Bot.buttons` and can be overridden with
  `arena={"buttons": {...}}`; they are not calibrated by this capture.
