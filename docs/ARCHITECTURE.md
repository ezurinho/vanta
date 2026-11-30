# Architecture

```
screen ──► capture ──► detector ──► build_world ──► PlaystyleAPI ──► playstyle
                                                        │
                                                        ▼
                                              movement (joystick)
                                                        │
                                              humanize ──► ADB
```

## Modules

- `geometry.py` — rects, Liang-Barsky segment/rect tests, line of sight. No game
  knowledge.
- `world.py` — one frame: player, enemies, teammates, walls, bushes, ball, plus
  the new health/ammo fields. Everything in pixels of the captured frame; the
  tile size scales with height.
- `nav.py` — wall raster with the body radius inflated, A* with no corner
  cutting, walk distance in tiles, collision check for a direction.
- `api.py` — the playstyle contract. Same names and units as the paid client
  (`get_brawler_range` answers tiles, `move_towards` answers joystick units),
  plus `find_path`, `player_hp`, `ammo`.
- `sandbox.py` — compiles and runs a playstyle with a whitelisted builtin set,
  validates `movement` (finite, clamped, two numbers).
- `humanize.py` — reaction delay, tremor, curved swipes.
- `vision.py` — detection dataclass, class-wise NMS, YOLO decoder, world
  assembly.
- `input.py` — ADB channel: one persistent shell, coalesced joystick, ordered taps and aims, latency stats.
- `loop.py` — the wiring; everything injectable, so it runs against a screen, a
  video or a simulator.

## Units

- Pixels: everything in `World`.
- Tiles: everything a playstyle asks for. `get_brawler_range` divides the config
  pixels by 60 (the authoring tile), never by the captured tile size.
- Joystick: -75..75, like the paid client.

## Design rules

1. The engine never trusts a playstyle: a broken frame returns `(0, 0)`.
2. The engine never trusts a detector: a missing box is a missing box, not a
   crash.
3. Anything that can be tested without a game is tested without a game.
