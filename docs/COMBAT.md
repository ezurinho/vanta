# Combat: shells, dodge, target and super

One combat step answers three questions: where to step, whom to shoot, and
whether the super is worth spending. The code is pure state over normalized
frame coordinates; the thresholds live in `assets/projectiles.toml`.

```
python -m vanta.core.combatframes --frames logs/combat-frames/tanda30-30s \
    --fps 45.79 --out logs/combat-frames/summary.json
```

No window, no emulator and no input: saved frames go through the real
detector, tracker, dodge, target ranking and super gate.

## Shells

The fallback `ClassicalProjectileDetector` finds saturated, compact contours
in the arena; the model detector does not emit shells on its own. Each
contour is associated with the nearest point from an earlier frame inside
`classical.match_radius`; one history entry is consumed by one contour, so
several shells in one frame each get their own track. A static blob is
rejected by `classical.min_speed`. The top bar and the joystick strip are
excluded by `classical.arena_top` / `classical.arena_bottom`.

`ProjectileTracker` keeps a track for `tracker.max_track_ms`, refuses a turn
wider than `direction_tolerance_deg`, and predicts with `tracker.predict_ms`,
reflecting off walls when the caller supplies them. Every value is in the
config; none is a guess in code.

## Dodge

`dodge_from_config` samples `dodge.samples` directions at one `dodge.step`
and keeps the clearest step that:

1. leaves the line of every predicted shell by `body_radius + clearance`;
2. does not cross a wall or leave the frame (`_blocked_path` samples the
   whole step, not only its end);
3. stays as close as possible to the direction of the chosen target, passed
   as `preferred`, so a dodge does not turn its back on the fight.

A shell inside `tracker.reaction_ms` is `too_late`: the answer is `(0, 0)`,
not a pretend dodge. A step that clears one shell but sits on another one's
line is rejected: the worst shell decides.

## Target and super

`rank_targets` scores each enemy by four measured facts: in range
(`combat.max_range`), health fraction (`combat.low_hp`), distance, and a
shell in flight from that enemy that passes near the body. A wall removes the
line of sight and the score. Unknown health is neutral; it is never invented.

`super_shot` fires only when all of these hold:

- the super is charged (the caller reads `super_charge >= 0.95`);
- the target is inside `combat.super_range`;
- the line to the target has no wall;
- the target's sampled future position, led by `combat.lead_ms`, stays
  inside `combat.shell_radius` for at least `combat.super_min_chance` of the
  `combat.samples` samples.

Otherwise it says why in `reason` and does not fire.

## Measured on saved frames

A 240-frame segment of a real match video (`captures/video/tanda30/
match-20261208-080143.mp4`, 45.79 fps, 5.2 s), extracted to PNG:

| Reading | Count |
|---|---|
| frames with the player and HP | 240 / 240 |
| candidate shells (saturated contours) | 2433 |
| tracks | 97 |
| predictions (fresh, speed) | 2163 |
| frames with a threat | 41 |
| dodge decisions | 37 |
| clear dodges (good) | 18 |
| late dodges | 18 |
| blocked dodges | 1 |
| good rate | 0.486 |
| targets seen | 3 |
| super ready frames | 0 |
| super proposals | 0 |
| deaths | 0 |
| avoidable deaths | 0 |

These are real pixels from one saved match, not a synthetic bench. They also
show the limit: about ten candidate contours per frame, and the fallback
cannot tell a shell from a moving effect. The threat filter cuts most of
them, but precision is the open problem. The tape has no charged super and no
death, so the super gate and the avoidable-death count are proven by tests,
not by this run.

The report is local JSON (`<out>.combat.json`): decisions, good and bad
dodges, supers used, targets, HP samples and avoidable deaths. No telemetry.

## Tests

- `tests/test_combat.py`: target ranking, wall line of sight, super gate,
  retreat, config parse.
- `tests/test_combatframes.py`: blank frame, several shells, border shell,
  the real `captures/match` folder, deterministic counts.
- `tests/test_combat_report.py`: good, late and blocked dodges, wasted supers,
  avoidable and non-avoidable deaths, the JSON report.
- `tests/test_classical.py`, `tests/test_projectiles.py`, `tests/test_dodge.py`:
  the detector, tracker and dodge contracts.

## What is not measured

- No live match. Every number comes from saved frames and a recorded match.
- Precision of the fallback detector (true shells vs moving effects).
- A real super shot and a real death: the saved tape has neither.
