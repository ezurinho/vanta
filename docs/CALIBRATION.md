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
third of its width. A bush, a gem or a name tag is not followed by pips, so it
is not mistaken for health.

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

## Notes

- The super and clock zones are fractions of the whole captured window. If the
  capture is only the game viewport, they shift; health and ammo do not.
- Pyla-style HUDs that draw the pips in a corner still work: when no pips are
  found above the brawler, the reader falls back to the layout zones.
- Defaults for touch targets live in `Bot.buttons` and can be overridden with
  `arena={"buttons": {...}}`; they are not calibrated by this capture.
