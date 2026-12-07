# Measured dodging

The old dodge only produced a direction. This report answers the questions a
direction cannot: was the shell actually a threat, did the brain answer in
time, did the joystick carry that answer, and did damage land afterwards?
Nothing leaves the machine: events live in memory and, only when asked, go to
one local JSON file.

## Running it

A live or shadow session prints the summary when it closes. `--dodge-report`
also writes it:

```powershell
.venv\Scripts\python.exe -m vanta.live --shadow 20 --dodge-report logs/dodge-session.json
```

A saved image, a directory of frames or an animated WebP goes through the
full detector and brain, with no device and no input. It needs the local
model:

```powershell
.venv\Scripts\python.exe -m vanta.live --replay docs/calibration/mumu-default.webp --shadow 5 --dodge-report logs/dodge-image.json
```

A static image has no projectile velocity, so the expected result is usually
`no threats observed`. A directory is read in sorted filename order and an
animated WebP frame by frame; that is the image route that can produce moving
shells and actual decisions.

The model-free route is a frame trace. It runs the real `ProjectileTracker`
and the real `dodge_from_config`, but reads shell coordinates from the trace
instead of pixels:

```powershell
.venv\Scripts\python.exe -m vanta.live --dodge-replay docs/dodge-session.example.json --dodge-report logs/dodge-offline.json
```

`--dodge-replay` prints one line per new threat and the same session summary.
It never opens a window, starts an emulator, calls ADB or sends input.
Set `VANTA_PROJECTILES` to another TOML path to replay with different
thresholds; the live route reads the same environment variable.

The trace route measures game/frame time, so its `decision_ms` is usually
zero when the decision happens in the same frame as the observation. The live
route uses the wall clock between the captured frame and the API call; that is
the latency the summary reports in a real session.

## Trace format

A trace is one JSON object, a bare list of frames, or JSONL with one frame per
line. Positions and velocities are fractions of the frame, not pixels.
`shots` may be `[x, y]` pairs or objects with `x`, `y`, optional `radius`.
`walls` are normalized `[x1, y1, x2, y2]` rectangles. `hp` is the HUD fraction
(`0.0`..`1.0`). `movement` is optional; without it the replay treats the dodge
direction as the command that was executed, which is what a trace with no
playstyle override means.

```json
{
  "fps": 30,
  "walls": [[0.0, 0.62, 0.2, 0.64]],
  "frames": [
    {"t_ms": 0.0, "player": [0.5, 0.5], "hp": 1.0,
     "shots": [[0.10, 0.50], [0.90, 0.50]]},
    {"t_ms": 33.3, "player": [0.5, 0.5], "hp": 1.0,
     "shots": [[0.13, 0.50], [0.87, 0.50]]}
  ]
}
```

If a frame is missing `t_ms`, the trace's `fps` supplies it. Missing `hp`
means "not read", not full health: no damage can be inferred without a
baseline.

## What is an event

One event is one predicted shell that entered the dodge geometry: it is
inside the reaction horizon, its path comes within the body radius plus its
own radius plus clearance, and it is still ahead of the body. Shells flying
away, already past, or passing wide are not events. The event survives across
frames by the tracker's id.

This matters when reading the totals: `threats` is not "all shells on
screen"; it is the set the dodge could have acted on. A shell that never
entered that set cannot make the success rate worse.

## The report

```json
{
  "schema": "vanta.dodge-report",
  "version": 1,
  "generated_at": "2026-12-07T00:00:00+00:00",
  "config": {
    "body_radius": 0.024,
    "step": 0.07,
    "samples": 16,
    "horizon_ms": 450.0,
    "clearance": 0.008,
    "max_reaction_ms": 0.0,
    "distance_margin": 0.0,
    "threat_priority": "worst",
    "cooldown_ms": 0.0
  },
  "session": {"frames": 600, "duration_ms": 20000.0, "closed": true},
  "summary": {
    "threats": 12,
    "detected_threats": 12,
    "attempted": 9,
    "successful": 7,
    "failed": 2,
    "unresolved": 3,
    "not_attempted": 3,
    "unconfirmed": 0,
    "success_rate": 0.7778,
    "decision_ms_mean": 41.7,
    "decision_ms_p95": 83.3,
    "damage_events": 1,
    "executed": 8,
    "ignored_by_cooldown": 1,
    "failure_reasons": {
      "no_decision": 1,
      "late_decision": 1,
      "blocked_direction": 0,
      "movement_conflict": 0,
      "threat_missed": 0,
      "impact": 1
    }
  },
  "events": [
    {
      "id": 1,
      "threat_id": 7,
      "source_frame": 42,
      "source_ms": 1400.0,
      "detected_ms": 1400.0,
      "impact_ms": 180.0,
      "predicted_impact_ms": 0.0,
      "direction": [0.0, 1.0],
      "decision_ms": 33.3,
      "requested": true,
      "executed": true,
      "outcome": "dodged",
      "failure": null,
      "damage_taken": false,
      "damage_known": true,
      "suppressed": null,
      "detected": true,
      "track_age_ms": 0.0
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | This report's event number, starting at 1. |
| `threat_id` | The projectile tracker's id, so one shell keeps one event. `null` only for an undetected damage event. |
| `source_frame` | Frame in which this shell first entered the dodge geometry. It is not the frame the enemy pressed fire. |
| `source_ms` / `detected_ms` | Session-relative millisecond of that same moment. They are equal; both are kept so a reader does not have to know which name the producer used. |
| `impact_ms` | Estimated time from the detection frame to closest approach, reconstructed from the predicted position plus the tracker's prediction horizon. It is still an estimate, not a measured impact. |
| `predicted_impact_ms` | The same time from the tracker's predicted position, before the prediction horizon is added. It is kept separately because `(0, 0)` can mean "the predicted shell is already inside the tracker's reaction floor". |
| `direction` | Unit joystick direction returned by the decision. `null` means no decision; `[0, 0]` means standing still was the answer. |
| `decision_ms` | Time from the threat entering the geometry to the decision. This is the latency summarized below. |
| `requested` | Whether the playstyle asked for the dodge before the humanizer. This can be true while `executed` is false: a `ReactionBuffer` may replace the request before the device sees it. |
| `executed` | Whether the command actually handed to the device (or the command a no-device replay would hand it) pointed within 60 degrees of the dodge and had a non-zero magnitude. A delayed dodge that the humanizer eventually emits is executed; one that is replaced is not. |
| `outcome` | `dodged`, `hit`, `ignored`, `no_dodge`, or `unknown`. `ignored` is the cooldown-only case; `unknown` means HP was missing and no damage outcome can be claimed. |
| `failure` | One reason from the table below, or `null`. |
| `damage_taken` | `true` if the HP drop was attributed to this event, `false` if a known HP reading covered it without a drop, `null` while pending or when HP was unknown. |
| `damage_known` | Whether an HP reading covered the event. When false, `damage_taken` is `null` and the outcome is `unknown`; a missing HUD is not a successful dodge. |
| `suppressed` | `cooldown` when a new threat arrived during a configured cooldown. |
| `detected` | `false` on a synthetic event made from an HP drop with no tracked shell. |

`events` is ordered by when the threat entered the geometry, not by when it
resolved.

## Failure reasons

| Reason | What it means |
|---|---|
| `no_decision` | The shell was a threat but the playstyle never produced a dodge decision for it (or the API returned nothing). |
| `late_decision` | The decision took longer than `max_reaction_ms`, or the shell was already inside the tracker's `reaction_ms` when the answer was due. A late dodge that happened to miss still counts as failed. |
| `blocked_direction` | The decision was `(0, 0)`: every sampled step crossed a wall or stayed on a shell line. |
| `movement_conflict` | A direction was chosen but the final joystick command did not carry it (another movement branch overwrote it, it was zero, or no movement observation reached the reporter). |
| `threat_missed` | HP fell while no tracked shell could explain it. The report adds a synthetic `detected: false` event so the failure has a frame and a count. Gas, a shell the detector never saw, and a stale HUD can all land here. |
| `impact` | The shell was detected, the decision was timely, the joystick carried it, and damage still landed. This is the case the five requested causes could not honestly describe. |

`ignored_by_cooldown` is separate from the failure table: a threat suppressed
by `cooldown_ms` was deliberately not attempted, so it is not in the
denominator and did not fail.

## Reading the success rate

`attempted` counts events with a decision, including `(0, 0)`. `successful`
counts attempts that were executed, took no damage, and had no failure
reason. `not_attempted` counts threats with no decision, synthetic undetected
damage and cooldown suppressions; it is not part of the rate.

`unconfirmed` counts events with no HP reading covering them. `failed` is the
number of **confirmed attempts** that did not succeed; it is not every
unresolved threat. `unresolved = threats - successful - failed`, so a threat
with no decision, a cooldown suppression or an unknown HP outcome is visible
in the headline instead of being hidden by a zero. The rate is
`successful / (successful + failed)`. If the HUD never gave an
HP value, the rate is `null` rather than an invented 0% or 100%. For a normal
live session with a readable player bar, `successful + failed` equals
`attempted` and the rate is over attempts. The mean and p95 use the decision
latency of attempted events only. The p95 is nearest-rank, so with fewer than
20 attempts it is one of the observed values, not an interpolation.

This is a dodge quality rate, not a win rate:

* a late decision that got lucky is a failure, because the process was late;
* a blocked direction is a failure even when the shell missed;
* an ignored cooldown threat is not an attempt, so suppressing everything
  cannot make the rate look good;
* a damage event with no detected shell is outside the denominator but shows
  up in `failure_reasons.threat_missed` and in `threats`.

Read the counts with the rate. A 100% rate over two attempts is two events,
not a measured dodge. The report never invents a denominator to hide that.

## Damage attribution limits

The bot already reads `world.player_hp` from the HUD as a `0.0..1.0` fraction.
A drop of at least 0.5 percentage points is one hit. One drop is attributed to
one active event, the one with the earliest estimated impact. A crossfire that
takes two hits in the same frame can therefore credit only one; gas and other
non-projectile damage look like `threat_missed` unless a shell happened to be
  active. No hit is attributed after an event has been resolved for
`max(horizon_ms, reaction_window_ms) + 500 ms`.

These are deliberate limits of a local, screen-only measurement. They are
visible in the report instead of being smoothed away.

## Thresholds

`assets/projectiles.toml` owns the values. The defaults reproduce the
pre-report behaviour:

| Key | Default | Effect |
|---|---:|---|
| `max_reaction_ms` | `0.0` | Explicit decision window. `0` follows `horizon_ms` (the old behaviour); a positive value caps `horizon_ms` and marks a slower decision `late_decision`. |
| `distance_margin` | `0.0` | Extra body radius against a shell line. Zero keeps the old geometry; `clearance` remains the existing margin. |
| `threat_priority` | `worst` | `worst` keeps every shell vetoing a direction (old behaviour). `soonest` keeps the most urgent 50 ms group; `closest` keeps the nearest 0.10 group. |
| `cooldown_ms` | `0.0` | Time after a chosen dodge during which a new threat is recorded as `ignored` instead of attempted. Zero keeps the old behaviour. |

`body_radius`, `step`, `samples`, `horizon_ms`, `clearance` and the tracker's
`reaction_ms` are unchanged.

## Tests

`tests/test_dodge_report.py` covers one threat, two simultaneous threats, a
cooldown suppression, a decision outside the reaction window, every failure
reason, damage attribution, JSON round-trip validation and a full offline
trace. It also covers an unconfirmed HP read, wall-clock latency, a humanizer
that replaces the dodge, a device failure, an aligned command after impact,
JSONL, and image-sequence loading. `tests/test_dodge.py` covers the priority
and margin knobs;
`tests/test_projectiles.py` pins the defaults and rejects an unknown priority.
All of it is headless and needs no network, device or model.
