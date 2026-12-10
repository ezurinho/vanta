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
in the arena; the model detector does not emit shells on its own. A contour
must pass four gates before it is a candidate:

- **shape**: `classical.circularity`, `classical.min_fill` (a ring or a slash
  occupies little of its own disc) and `classical.first_fill` for a blob seen
  only once;
- **size**: `classical.min_radius` / `classical.max_radius`;
- **motion**: `classical.min_speed` against its own history, and
  `classical.min_motion` / `classical.motion_threshold` against the previous
  frame, so a barrel top or a painted mark does not move;
- **arena**: the top bar and the joystick strip are excluded by
  `classical.arena_top` / `classical.arena_bottom`.

Each contour is associated with the nearest point from an earlier frame
inside `classical.match_radius`; one history entry is consumed by one
contour, so several shells in one frame each get their own track.
`ProjectileTracker` keeps a track for `tracker.max_track_ms`, refuses a turn
wider than `direction_tolerance_deg`, and predicts with `tracker.predict_ms`,
reflecting off walls when the caller supplies them. Every value is in the
config; none is a guess in code.

## Dodge

`dodge_from_config` samples `dodge.samples` directions at one `dodge.step`
and keeps the clearest step that:

1. leaves the line of every shell by `body_radius + clearance`; the worst
   shell decides, not the nearest;
2. does not cross a wall, a HUD band or the frame edge (`_blocked_path`
   samples the whole step, not only its end);
3. stays as close as possible to the direction of the chosen target, passed
   as `preferred`, so a dodge does not turn its back on the fight.

A shell inside `tracker.reaction_ms` still enters the judge. It used to be
excluded as `too_late`, which could clear the far shells and leave the body
on the line of the one about to hit. `too_late` now only labels the report.
The harness judges a shell at its **current** position: it undoes the
predictor's `tracker.predict_ms` lead with the track velocity, because the
dodge projects the future itself and a double lead would mark a live shell
as already past.

## Target and super

`rank_targets` scores each enemy by four measured facts: in range
(`combat.max_range`), health fraction (`combat.low_hp`), distance, and a
shell in flight from that enemy that passes near the body. A wall removes the
line of sight: the segment-rectangle test is exact (Liang-Barsky), so a thin
wall cannot slip between two samples. Unknown health is neutral; it is never
invented.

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
match-20261208-080143.mp4`, 45.79 fps, 5.2 s), extracted to PNG. Same frames,
same run, before and after this change:

| Reading | Before | After |
|---|---|---|
| candidate contours | 2433 (10.13 / frame) | 292 (1.22 / frame) |
| tracks | 97 | 34 |
| predictions (fresh, speed) | 2163 | 212 |
| frames with a threat | 41 | 4 |
| dodge decisions | 37 | 4 |
| clear dodges (good) | 18 | 4 |
| late dodges | 18 | 0 |
| blocked dodges | 1 | 0 |
| good rate | 0.486 | 1.000 |
| clear dodges that lost HP | 7 | 0 |

The 41 "threats" before the shape and motion gates were mostly effects: the
segment shows little fighting, and after the gates only one shell is left in
flight. Four decisions is a thin sample; 1.000 there is not a claim about a
whole match. The policy change alone, run on the old noisy candidate set,
gave 48 decisions, 44 clear, 2 late, 2 blocked (0.917) and 6 clears with an
HP drop. The direction is consistent; the sample is small.

The same run also had 2 targets, 0 super-ready frames, 0 super proposals,
0 deaths and 0 avoidable deaths. The tape has no charged super and no death,
so the super gate and the avoidable-death count are proven by tests, not by
this run.

To reproduce the segment from the recorded match:

```
python -c "import cv2, os; c=cv2.VideoCapture('captures/video/tanda30/match-20261208-080143.mp4'); c.set(cv2.CAP_PROP_POS_FRAMES, int(30*c.get(cv2.CAP_PROP_FPS))); os.makedirs('logs/combat-frames/tanda30-30s', exist_ok=True); [cv2.imwrite('logs/combat-frames/tanda30-30s/f%04d.png' % i, c.read()[1]) for i in range(240)]"
```

The report is local JSON (`<out>.combat.json`): decisions, good and bad
dodges, supers used, targets, HP samples and avoidable deaths. No telemetry.

## In the live engine

`PlaystyleAPI` exposes `best_target` and `super_shot` (`fire`, `aim`,
`chance`, `reason`) from the same policy, normalized like every other API
value. The bundled `universal.pyla`, `ball_hawk.pyla` and
`trio_showdown_v4.pyla` now read them: they aim at the engine target and
press the super only when the engine says `fire`, and keep their own scoring
gates only as the fallback for a Pyla 1.1 engine without the keys. `dodge_vector`
uses the chosen target as its tie-break. The live API undoes the tracker lead
with the same `shells_now` helper as this harness, so the dodge measured here
is the one that plays. A body behind a wall is not offered as `best_target`,
so a playstyle cannot aim through cover.

## Tests

- `tests/test_combat.py`: target ranking, wall line of sight, super gate,
  retreat, config parse.
- `tests/test_combatframes.py`: blank frame, several shells, border shell,
  the real `captures/match` folder, deterministic counts.
- `tests/test_combat_report.py`: good, late and blocked dodges, the HP
  impact count, wasted supers, avoidable and non-avoidable deaths, the JSON
  report.
- `tests/test_api.py`: `best_target` and `super_shot` in the live API.
- `tests/test_playstyle_combat.py`: the bundled playstyles read the engine
  aim and the engine super gate, and keep the legacy path when the keys are
  absent.
- `tests/test_ui_home.py`: the neutral greeting carries no account name.
- `tests/test_classical.py`, `tests/test_projectiles.py`, `tests/test_dodge.py`:
  the detector, tracker and dodge contracts.

## What is not measured

- No live match. Every number comes from saved frames and a recorded match.
- Precision of the fallback detector (true shells vs moving effects): there
  is no label set, so the 1.22 candidates per frame is a count, not a score.
- A real super shot and a real death: the saved tape has neither.
