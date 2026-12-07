# Pipeline latency: frame to command

`vanta bench --pipeline` feeds one decoded frame through the real `Bot.step`,
from the grab to the command, and reports every stage separately. It does not
open MuMu, Brawl Stars or a window, and it never sends input: the frame comes
from memory and the device is a `ShadowDevice`.

This page records the measured path on the machine that owns the live setup:
NVIDIA RTX 4060 Ti, driver 621.47, MuMu Player 12 build 6.8.15.0, Windows,
Python 3.12.10, `onnxruntime-directml` 1.24.4, model
`PylaSpecificBrawlerDetectorV1.onnx` (13,538,791 bytes). The canvas is
1920x1080; the 1280x720 rows are the same fixtures resized with OpenCV, not a
second capture.

## What is measured, and what is not

Measured in the frame:

| Stage | What it covers |
|---|---|
| `capture` | `source.grab()`; here a decoded frame in memory |
| `geometry` | viewport gate and adoption |
| `bars` | the health-bar scan at half resolution plus its full-resolution confirmations |
| `map` | floor, walls, bushes and the objective reader |
| `model` | the ONNX pass (preprocess, inference, decode, NMS) when a model is on disk |
| `detect` | the whole detector; it contains `bars`, `map` and `model` |
| `world` | `build_world` and the field/map fields copied onto it |
| `clock_probe` | the clock-only HUD read while no player is visible |
| `stage` | `StageManager.observe` and the absence bookkeeping |
| `hud` | hp, ammo, super and clock |
| `decision` | trackers, API world and `playstyle.run` |
| `command` | humanizer, queue flush and the device call |
| `step` | **capture to command**; the command path, before the menu read |
| `screen` | the menu/full-auto screen read the live session does after the command |
| `total` | capture to screen end: the whole loop iteration |

`p50`, `p95` and `max` are milliseconds over the measured frames; `fps` is
`1000 / p50`. `step` is the latency the question asks for; `total` is what
sustains the loop because the next frame cannot start until the menu read
ends. `detect` is not a sum of its children to add to `step`: it already
contains them. Neither is `total` a sum of every row.

Not measured, because it needs a device or a real match:

- **capture latency of a real window or ADB channel.** `capture` is a memory
  read here. The live `WindowSource`/`AdbDevice` round trips are what the
  `--bench` capture provider rows measure separately; this bench does not
  pretend a decoded array is a window grab.
- **match-only screens.** There is no real lobby, brawler-select or result
  frame in `docs/calibration/`: the real launcher frame stays in `lobby`, so
  its HUD and decision rows are absent, and the two match fixtures are a
  real Duo window and a synthetic match. A frame that is not in a match does
  not get HUD or decision numbers invented for it.
- **input delivery.** The `ShadowDevice` records the command. ADB/scrcpy
  delivery is outside this measurement and is reported by the input bench.

## Command

```bat
.venv\Scripts\python.exe -m vanta bench --pipeline ^
  --seconds 5 --warmup 10 ^
  --sizes 1920x1080,1280x720 ^
  --budget-ms 33.3 ^
  --out models\bench-pipeline.json
```

`--fixture PATH` (repeatable) replaces the default set. `--sizes native`
measures each fixture at its own size. `--device auto|cpu|dml|cuda` and
`--model` are the same switches the live route uses. `--seconds` is a count
of frames at 30 fps (5 s = 150 frames), not a wall-clock sleep: the loop runs
as fast as it can so the result is throughput, not a schedule.

`models/*.json` is ignored by git; the JSON is a local artifact. It follows
`schema: 1`, `kind: "pipeline"`, with the same `capture`, `inference`,
`input` and `providers` shape as `bench-auto.json` / `bench-dml.json`, plus
`stages`, `budget`, `cases` and `warnings`. `ms_max` is added to every metric;
`load_bench` still accepts the older files.

## Final result

These are the fourth-pass numbers. The fifth pass below (map and model)
supersedes them; this table stays as history.

December 2026 run, 150 measured frames per row after 10 warm-up frames.
`step` is capture to command; `total` adds the screen read.

| Fixture | Canvas | Stage | `step` p50 | `step` p95 | `step` max | `total` p50 | sustained fps | Budget 33.3 ms |
|---|---|---:|---:|---:|---:|---:|---:|---|
| launcher-real | 1920x1080 | lobby | 10.97 | 14.20 | 17.48 | 19.68 | 47.8 | under |
| launcher-real | 1280x720 | lobby | 6.09 | 7.80 | 9.48 | 11.04 | 87.7 | under |
| match-real | 1920x1080 | match | 55.94 | 68.62 | 83.92 | 66.81 | 14.6 | **over, 150/150** |
| match-real | 1280x720 | match | 34.84 | 40.59 | 60.65 | 39.90 | 24.4 | **over, 150/150** |
| match-drawn | 1920x1080 | match | 48.00 | 52.57 | 55.64 | 58.24 | 17.0 | **over, 150/150** |
| match-drawn | 1280x720 | match | 29.64 | 33.67 | 35.99 | 34.64 | 28.4 | **over, 120/150** |

Sustained fps is `frames / wall time` for the whole case, so it includes the
screen read and the loop's own bookkeeping. The p50 `total` is the per-frame
cost; at 1280x720 the synthetic match is 34.64 ms (28.9 fps from p50) and the
real Duo frame is 39.90 ms (25.1 fps). The 1920x1080 rows are 14.6-17.0 fps.
A single run on a desktop is noisy: the same 720p synthetic `step` measured
29.2-29.5 ms p50 and 33.2-33.7 ms p95 across runs, and the real 720p p95
moved by ~7 ms. Use the p50 and the budget count, not one frame.

### Per-stage detail

Synthetic match at 1280x720 (the cleanest full-match fixture):

| Stage | p50 | p95 | max |
|---|---:|---:|---:|
| capture | 0.00 | 0.00 | 0.00 |
| geometry | 0.00 | 0.01 | 0.01 |
| bars | 6.95 | 9.11 | 10.09 |
| map | 9.75 | 12.59 | 13.40 |
| model | 10.67 | 11.48 | 11.84 |
| detect | 27.51 | 31.71 | 33.73 |
| world | 0.02 | 0.03 | 0.03 |
| hud | 1.45 | 2.16 | 2.96 |
| decision | 0.24 | 0.33 | 0.38 |
| command | 0.01 | 0.02 | 0.04 |
| **step** | **29.64** | **33.67** | **35.99** |
| screen | 4.94 | 7.11 | 7.58 |
| **total** | **34.64** | **38.96** | **42.24** |

The real Duo window at 1280x720, where the extra foliage costs mostly in
`bars`:

| Stage | p50 | p95 | max |
|---|---:|---:|---:|
| bars | 11.50 | 15.27 | 35.80 |
| map | 9.41 | 11.89 | 12.60 |
| model | 11.42 | 12.92 | 14.38 |
| detect | 33.64 | 39.11 | 59.13 |
| hud | 0.78 | 1.43 | 2.12 |
| decision | 0.30 | 0.41 | 0.45 |
| **step** | **34.84** | **40.59** | **60.65** |
| screen | 4.99 | 6.99 | 8.19 |
| **total** | **39.90** | **46.53** | **66.39** |

At 1920x1080 the real Duo frame spends 22.55 ms in `bars`, 17.92 in `map`,
11.46 in `model` and 1.22 in `hud`; the synthetic map fixture spends 14.18,
20.26, 10.50 and 2.23. The map reader scales with the sampled pixels (960 px
wide at 1080p versus 640 at 720p); the model does not, because its input stays
640x640. That is why 1080p is ~20 ms above 720p on the same fixture.

### Second pass: `screen`, `bars` and `map`

The same command, same fixtures, after 10 warm-up frames and 150 measured
frames per match row. The `World` counts (what the bench records after
`build_world`) and every HUD value are unchanged: `walls` 52/45 and `bushes`
120/98 on the real frame at 1080/720, and 1/3 and 1/2 on the synthetic one;
`bars` 3/2/3/3; `hp` 1.0, `ammo` 1.0, `super` 0.2916666666666667, stage
`MATCH`. `SceneReader` itself still returns 44/115 and 37/92 on the real
frame; the larger `World` counts are its post-assembly view, not a second
reading.

| Fixture | Canvas | Before `total` p50 | After `total` p50 | After `total` p95 | Change |
|---|---:|---:|---:|---:|---:|
| match-real | 1920x1080 | 66.81 | 58.73 | 71.41 | -8.08 ms |
| match-real | 1280x720 | 39.90 | 35.60 | 40.83 | -4.30 ms |
| match-drawn | 1920x1080 | 58.24 | 45.15 | 50.31 | -13.09 ms |
| match-drawn | 1280x720 | 34.64 | 28.51 | 32.15 | -6.13 ms |

| Stage (real 1080p) | Before p50 | After p50 | After p95 | What changed |
|---|---:|---:|---:|---|
| `bars` | 22.55 | 23.15 | 32.88 | unchanged scan; 23.15 vs 22.55 is run-to-run noise, not a regression (a union-of-masks variant saved ~2 ms but merged two adjacent bars of different colours; reverted) |
| `map` | 17.92 | 15.37 | 20.58 | `_dominant` reads a 1/8 view of the already-subsampled frame; the floor is identical on every fixture |
| `model` | 11.46 | 11.46 | 13.12 | unchanged |
| `detect` | 52.0 | 52.30 | 65.25 | sum of the three leaves |
| `screen` | 10.39 | 4.32 | 6.26 | a player bar plus no dimmed dialog now returns `MATCH` before the bottom/grid/texture/control regions are read |
| **total** | **66.81** | **58.73** | **71.41** | still over budget at 1080p |

At 720p the same build measures `bars` 11.58/14.20, `map` 8.38/10.16,
`model` 11.26/12.36, `detect` 32.33/37.43 and `screen` 1.95/2.89, for a
`total` of **35.60/40.83 ms** (27.6 fps sustained).

The first goal, **`total` p50 below 33 ms at 1080p with a real match, was not
met**. `bars` and `map` together are 38.5 ms at p50, already over the whole
frame budget; the model is another 11.5 ms, and the stage machine/HUD/command
add ~4 ms. The 1080p capture has four times the sampled pixels of 720p in
`map` and twice the rows in `bars`, so the same code cannot close the gap
without a different algorithm for the bar scan. Two concurrency attempts
(model beside the rule pass, and the map beside the bar scan) measured
34-40 ms in the best run but 42-51 ms in the repeated run: the GIL and the
DML queue made both passes slower, and the latency was not reproducible.
They were reverted rather than shipped as a noisy win. `screen` is no longer
a bottleneck at 4 ms; the remaining 1080p bottleneck is `bars`. The MATCH
fast path deliberately omits the menu-only signal keys (`bottom_*`, `tiles`,
`tile_cells`, the textures and `bottom_run`); DISCONNECT and the menu paths
still carry the full set. No match consumer reads those keys, and `live.py`
uses a defensive `.get("tile_cells", 0)`.

### Fourth pass: stripes and bands (`bars` only)

The third-pass layout cache was the p95: it scanned the whole frame every
third frame (23.2 ms of `bars` at 1080p, 12.6 at 720p) and fell back to the
same scan whenever a bar left its band, which a moving frame does often
(60/150 and 90/150 frames in the old stress replay). Replacing it was the
only way to kill the peak; making the cache smarter would still have paid
the scan at every miss.

The scan now seeds once per frame shape. After that, every frame scans one of
six horizontal stripes at half scale plus the bands around the bars already
known; together the six stripes cover the frame, so there is **no periodic
full scan and no full scan when a bar moves, vanishes or changes band**. The
stripe overlap is 18 half-scale rows, more than `MAX_ROWS` (16), so a bar
cannot be cut by a stripe boundary. Bands of the same colour that overlap are
merged before confirming, so two stacked allies keep their context and stay
two; when the stripe and a band see the same body the stripe reading wins. A
candidate is always re-derived from the current frame with the same masks,
groups and `_confirm` a full scan uses; no old window is re-confirmed. The
frame is reduced only where it is scanned: rows are cropped before the
stride, and one int16 conversion serves the three colour passes.

The trade is latency, not a stale value: a bar that is new, or that left its
band, is visible at most six frames later (~200 ms at 30 fps). The player bar
was present in all 150 stress frames at both canvases, and known bars are
re-read on every frame. The old design promised same-frame recovery for a
moved bar and paid a full scan for it; this one keeps the frame flat and
accepts the stripe delay.

Static bench, five seconds per fixture after ten warm-up frames (150 measured
frames); `p50/p95/max` in ms:

| Fixture | Canvas | `bars` | `total` | frames over 33.3 |
|---|---:|---:|---:|---:|
| match-real | 1280x720 | 4.11 / 5.18 / 5.71 | **27.54 / 30.78 / 34.59** | 1/150 |
| match-drawn | 1280x720 | 3.12 / 4.18 / 5.08 | **25.02 / 28.18 / 31.82** | 0/150 |
| match-real | 1920x1080 | 6.51 / 8.17 / 10.40 | **39.98 / 45.30 / 49.76** | 150/150 |
| match-drawn | 1920x1080 | 4.85 / 6.90 / 7.65 | **36.50 / 40.61 / 44.17** | 150/150 |

The 1080p `bars` p95 fell from 23.2 to 8.17 ms and the 720p one from 12.6 to
5.18. Those maxima (10.40 and 5.71) do **not** include the seeding scan: the
bench warms up before measuring. The first `detect` on a new frame shape is
**22.6 ms at 1080p and 10.0 at 720p**, once per shape, and that is the rare
predictable full scan the design kept. The launcher row (no bars) is 6.4/6.9
total at 720p and 12.5/13.3 at 1080p, so an empty menu no longer pays a full
scan per frame either. The 720p real p95 is not stable across runs: this run
30.78 ms (1/150 over), the previous 31.71, the one before 33.01; it sits on
the line rather than reliably below it.

Cost of the two phases on the real frame, half-scale stripe and cached
bands, measured apart (p50/p95/max, ms):

| Canvas | seed (once) | stripe | bands | detect |
|---|---:|---:|---:|---:|
| 1280x720 | 10.00 | 2.65 / 2.86 / 3.03 | 1.05 / 1.10 / 1.16 | 3.71 / 4.37 / 6.41 |
| 1920x1080 | 22.58 | 4.16 / 4.49 / 4.89 | 1.33 / 1.50 / 2.26 | 5.77 / 6.45 / 7.07 |

A quarter-scale discovery pass was prototyped first and rejected: with the
current thresholds it proposed 28 bands covering 476 of 540 half-scale rows
and the full-resolution refine cost 22.8 ms at 1080p; adding aspect bar
components produced 409 rectangles and 57.8 ms, and it failed at 720p. The
half-scale stripe keeps the exact candidate and costs the 4-5 ms above, so
the cheap phase is the stripe, not a coarser frame.

A moving replay uses ten shifted variants (1-5 px horizontal, vertical and
diagonal) cycled through `BarDetector.detect`; the `leave` replay removes the
enemy bar for four frames every thirty. Full pipeline, 150 frames each:

| Replay | Canvas | `bars` | `total` |
|---|---:|---:|---:|
| shift | 1280x720 | 3.33 / 4.46 / 5.40 | **25.93 / 29.31 / 32.28** |
| leave | 1280x720 | 3.89 / 5.29 / 6.29 | **29.25 / 34.52 / 37.24** |
| shift | 1920x1080 | 7.27 / 9.57 / 10.89 | **42.99 / 50.91 / 86.71** |
| leave | 1920x1080 | 6.74 / 8.66 / 10.45 | **39.87 / 44.03 / 50.89** |

Across the replays there were **zero wrong bar readings** against a fresh
`find_bars`; the bars absent from a frame are ones the stripe had not reached
yet, not stale or invented values. The large 1080p max is one scheduler/map
outlier, not the bar scan: `bars` max on those replays was 10.89 ms (shift)
and 10.45 (leave). The `total` max is not a bound either: a repeated static
run on this machine caught a **127 ms** scheduler/map outlier while `bars`
stayed at 8.31 ms. p95 is the stable number here; the single max is not.

**The honest result.** At 720p the static synthetic frame is below 33 ms p95
(28.18), but the static real frame is **30.78 ms p95 here, 31.71 in the
previous run and 33.01 before that** (1-5/150 frames over), and the moving
replays are **29.31 and 34.52 ms p95 here** (35.96 and 33.07 in the previous
run). So the p95 goal is **not met reliably in motion**, and this is not a
stable 30 fps at 720p: p50 is 25.9-29.3 ms, p95 29.3-34.5 ms depending on
the run. What changed is that the peak is no longer a 20+ ms bar scan; the
remaining overruns are `map` (~10 ms p95) and `model` (~12.5 ms p95) plus
run-to-run noise. At 1080p the `total` p50 is **39.98 ms (real) and 36.50 ms
(drawn)**, so the 33 ms p50 goal is **not met**: `map` is 16-18 ms p95 and
`model` 11-13 ms, with `bars` at 7-8 ms. Bars are no longer the first
bottleneck at 1080p; the map reader is.

Every reading is unchanged on all six fixture/size rows. On the two real
rows: `walls` 52/45, `bushes` 120/98, `bars` 3/2, `hp` 1.0, `ammo` 1.0,
`super` 0.2916666666666667 and stage `MATCH`. On the two synthetic rows:
`walls` 1/1, `bushes` 3/2, `bars` 3/3, `hp` 1.0 and stage `MATCH`; they have
no ammo or super read (`None`), which is the pre-existing behaviour, not a
value this change touched. The wall/bush counts are the local OpenCV build's:
the Windows/Linux runners decode the same fixture differently (52/120 became
44 on Windows, and the drawn frame's single wall became 0), so those counts
are not claimed as cross-platform. Both launcher rows stay lobby with no
bars. The `super` ring and the match clock still read `no_ring`/`unreadable`:
this pass did not change those readers, and the identical-readings rule
covers `super`.

**Resolution note for MuMu:** use **1280x720**. It is the largest canvas in
this bench where the bar/scene rules still read a real match (`960x540` drops
the player bar and reports a lobby, so it is not a valid lower setting). At
720p this machine is 27.5 ms p50 / 30.8 ms p95 static and 25.9-29.3 /
29.3-34.5 ms on the moving replays: the p50 fits 30 fps, the p95 (and the
30.8-33.0 ms real-frame run-to-run tail) do not, so it is **not a stable
30 fps** with this model. 1080p is 40.0 ms p50 / 45.3 ms p95 and is not a
30 fps setting on this hardware.

## Before / after

Baseline is the same checkout at `38e359e` with only the stage hooks added;
fixtures, sizes, `seconds 1.5` and `warmup 4` are identical. The `total`
column is the full frame (capture to screen end); `after step` is the
capture-to-command number from the same optimized build.

| Fixture | Canvas | Before `total` p50 | After `total` p50 | After `step` p50 | Change |
|---|---|---:|---:|---:|---:|
| match-real | 1920x1080 | 96.51 | 64.62 | 54.60 | -31.89 ms |
| match-real | 1280x720 | 73.44 | 39.60 | 34.62 | -33.84 ms |
| match-drawn | 1920x1080 | 83.26 | 59.40 | 48.09 | -23.86 ms |
| match-drawn | 1280x720 | 56.13 | 34.41 | 29.15 | -21.72 ms |

The model stage was the largest single win:

| Fixture | Canvas | Before `model` p50 | After `model` p50 | Change |
|---|---|---:|---:|---:|
| match-real | 1920x1080 | 32.05 | 11.17 | -20.88 ms |
| match-real | 1280x720 | 35.17 | 11.54 | -23.63 ms |
| match-drawn | 1920x1080 | 31.36 | 10.62 | -20.74 ms |
| match-drawn | 1280x720 | 29.94 | 10.26 | -19.68 ms |

What was optimized, all without changing a reading value:

- **`decode_yolo` no longer argmaxes 8.4k anchors in Python.** A 640x640
  export produces 8,400 score rows; the old loop called `np.argmax` once per
  anchor. One vectorised argmax and only the boxes above `conf` are walked.
  Measured with `cProfile` on 50 frames: 26.0 ms -> 1.4 ms per frame.
- **NMS is a matrix, not an O(n^2) Python loop with `pop(0)`.** A busy real
  frame reaches ~135 boxes; `merge` spent 16 ms re-testing pairs. The greedy
  order, the strict `< threshold` rule and the class order are unchanged.
  `model` fell as shown above; `merge` measured 16.0 -> 2.1 ms under the
  profiler.
- **The detector reuses its float32 input buffer.** The old path built a
  transposed copy and then a second scaled copy of the 640x640x3 image every
  frame. `np.copyto` fills one cached buffer; `vision.detect` measured
  27.6 -> 25.1 ms before the decode/NMS wins were included.
- **The letterbox index arrays are cached per frame shape.** A live match
  repeats one resolution; rebuilding `arange`/`minimum` every frame was pure
  overhead. A resize recomputes and replaces the one-slot-per-shape cache.
- **The map luminance is still float64.** A float32 version saved ~2-3 ms
  but changed the `LIFT` comparison by one ULP on some pixels; it was
  reverted. The only remaining buffer changes are bit-exact: `blob /=
  255.0` matches the old `astype(float32) / 255.0`, and the preprocess index
  form returns the same pixels. The fixture counts are identical before and
  after (bars 3/3, walls 1, bushes 2/3 on `match-drawn`; walls 52/45, bushes
  120/98 on `match-real`), and the reader tests read the same values.
- **The map floor samples a view, packs its key once and shifts uint8
  directly.** `_dominant` no longer casts to int16 and no longer builds the
  same three-shift key twice.
- **`_shares` and `_tiles` avoid fancy-index and int16 copies.** `_shares`
  uses uint8 with the explicit `green < red` / `blue < red` guards that make
  the warning subtraction safe; `_tiles` slices contiguous cells instead of
  `np.ix_` copies. The resulting shares and tile counts are identical.
- **The bar grouping no longer slices the run list per row and uses a set for
  matched groups.** `bars` is still the dominant stage and was not changed
  algorithmically; its result is the same (3 bars on 1080p, 2 on the resized
  720p real frame, 3 on the synthetic frame).

`capture` here is a memory read and rounds to 0.00 ms; it is not evidence about
a real window or ADB capture. `geometry`, `world`, `clock_probe`, `stage`,
`command` and `decision` are sub-millisecond and are not the bottleneck.

## Budget

The default is 33.3 ms per **whole frame** (30 fps), measured on `total`:
the grab, the command and the menu read after it. Set `--budget-ms` to move
it. The summary prints a warning when any measured frame crosses it and names
the worst leaf stage by p95, plus the top four (`screen` included):

```text
budget 33.3 ms: 150/150 frames over; frame p95 71.4 ms (max 80.0 ms);
worst bars 32.9 ms (46% of p95)
detail: bars 32.9, map 20.6, model 13.1, screen 6.3 (ms p95)
```

The exit code stays 0: over-budget is a measurement, not a broken fixture. A
missing/unreadable fixture is a skip with a warning; no readable fixture is
exit code 6. The JSON `budget` object has `measured`, `over`, `over_frames`,
`p95_over`, `max_over`, `worst_stage`, `detail` and the same `warning`.

## What this says about playing

These bullets are the fourth-pass measurement, kept as history. The fifth
pass below supersedes them; do not use these as the current numbers.

- The synthetic 1280x720 match is under the 30 fps budget at p50 (24.98 ms)
  and at p95 (29.16 ms).
- The real Duo window at the same canvas is 27.54 ms p50 and 30.78 ms p95 in
  the last run, 31.71 and 33.01 in the two before: it sits on the line, not
  reliably below it. The moving replays are 29.3-34.5 ms p95, so it is not a
  stable 30 fps. The extra foliage is in `bars`, not in the model.
- 1920x1080 still does not fit on this machine with this model and these
  rules: 40.0 ms p50 / 45.3 ms p95 per whole frame (36.5 / 40.6 synthetic).
  The bar scan is no longer the biggest leaf (6.5 ms p50, 8.2 p95); `map`
  (16-18 ms p95) is. Do not read the 1080p numbers as 30 fps.
- The inference stage alone is 11-13 ms on DirectML, so the model is no
  longer the frame budget; the rule-based bar scan and map reader are. That
  is the opposite of the pre-optimization state, where the model + decode
  could exceed 30 ms by itself.
- For MuMu, 1280x720 is the recommended canvas: 960x540 no longer finds the
  player bar in this fixture and reports a lobby. 720p is close to 30 fps but
  is not a stable 30 fps on this machine; 1080p is not a 30 fps setting.

The durable numbers are in `models/bench-pipeline.json` (ignored by git); the
`cases` array keeps every size and fixture, and `providers` keeps the actual
DML/CPU choice so a CPU fallback is visible rather than averaged away.

## Fifth pass: map and model

This pass attacks the two leaves that were left after the bar work: `map`
(16-18 ms p95 at 1080p) and `model` (11-13 ms p50). It also adds the moving
replay generator to the repository, so the stress table can be regenerated
with one command instead of a local script.

### Map inside

Measured on `match-real` with a profile dictionary around the real reader,
80 frames after 10 warm-up frames. `p50/p95` in milliseconds; the objective
is not included because `LIVE_MODE=auto` does not ask for it.

| Map piece | 1080p before | 1080p after | 720p before | 720p after |
|---|---:|---:|---:|---:|
| `_dominant` floor | 0.45 / 0.50 | **0.01 / 0.01** | 0.32 / 0.38 | **0.01 / 0.02** |
| luminance (channels, float64) | 5.80 / 6.17 | **3.16 / 3.47** | 2.52 / 3.19 | **1.40 / 1.60** |
| green/teal/bright masks | 4.52 / 5.11 | **2.43 / 2.77** | 1.55 / 1.92 | **1.06 / 1.20** |
| HUD/play-area mask + bar clears | 0.17 / 0.31 | **0.08 / 0.10** | 0.07 / 0.10 | **0.04 / 0.05** |
| wall/bush cells + components | 2.11 / 2.38 | **1.88 / 2.04** | 1.50 / 2.21 | **1.37 / 1.50** |
| wall/bush rectangles | 1.54 / 1.66 | **0.50 / 0.58** | 1.42 / 2.40 | **0.42 / 0.46** |
| **sum of the pieces** | **14.59 / 16.13** | **8.06 / 8.97** | **7.38 / 10.20** | **4.30 / 4.83** |

The bench's own `map` stage, which includes the reader's wrapper, measures
**8.40-8.72 ms p50 / 11.92-13.25 p95** for the real 1080p frame and
**4.42-4.53 / 6.99-7.28** for the real 720p frame over the three final runs.
The floor is read once on the first match frame (0.3-0.5 ms) and reused until
a menu/result frame or a resize; it is not in the per-frame table.

What changed, without moving a single wall, bush or ball:

- **Per-canvas `_Geometry` cache.** The HUD/play-area mask and the scratch
  bool/int16/float64 buffers depend on the canvas, not on the pixels. Rotation
  or resize clears them; a new frame writes into them. This removes the HUD
  allocation and several 960x540 temporaries per frame.
- **The floor is cached until the match signal ends.** `SceneReader` computes
  `_dominant` once, and `SceneDetector` calls `forget_floor()` whenever the
  player bar says this is not a match, plus `reset()` on a rescale. This
  covers the usual menu/result transition; a direct match-to-match cut with
  the player bar continuously present has no signal here, so it is the one
  case that can inherit the previous floor. Do not read the cache as a map
  identity check.
- **The luminance multiply/add sequence is unchanged; only its destination is
  reused.** It is still float64 and the `LIFT` comparison is bit-identical.
  The one-ULP float32 experiment from the previous pass remains rejected.
- **The foliage expression writes into reusable bool buffers.** The two
  integer differences use int16 scratch, and `red < 0.7 * green` keeps the
  same float64 multiplication and comparison as before. Nothing was rewritten
  as a different fixed-point rule.
- **`_counts` replaces `_shares`.** Cell decisions are now integer count
  comparisons (`count * 100 >= 35 * cell_pixels`), the exact form of the old
  `mean >= 0.35`; no division and no float64 mean per cell.
- **`_rects` reads the grid once as Python ints and uses a set for matching
  spans.** It builds the same rectangles in the same order; only the per-cell
  NumPy scalar indexing and list membership are gone.
- **A 1/3 downsample was tested and rejected.** It keeps the wall/bush counts
  but changes their rectangles, so it violates the identical-readings rule.
  `SAMPLE_WIDTH` stays at 960.

The objective (`ball`/`gems`) is a separate phase and still costs **6.03 ms
p50** at 1080p and **2.69 ms** at 720p when the mode names one. It is not in
the `auto` bench totals above, and this pass did not change its algorithm.

### Model inside

The same 640x640 export, DirectML, 23 boxes on the real frame. `p50` of 30
frames after warm-up, 1080p:

| Model piece | Before | After |
|---|---:|---:|
| letterbox/preprocess | 2.56 | **0.99** |
| blob copy + scale | 0.80 | 0.63 |
| `session.run` | 4.65 | 4.23 |
| decode + NMS | 2.19 | **0.90** |
| **sum** | **10.23** | **6.76** |

The bench's `model` stage is **6.89-6.99 ms p50 / 8.14-8.25 p95** on the real
1080p frame, **6.77-7.05 / 8.05-8.45** on the real 720p frame,
**6.46-6.58 / 7.31-7.60** on the synthetic 1080p frame and
**6.25-6.34 / 7.07-7.28** on the synthetic 720p frame. The session is the
floor of this export; the pipeline saved what was around it.

- **The letterbox has an exact fast path.** When the scale lands on the source
  grid (1920x1080 and 1280x720 both do: 640x360 or 640x640 source pixels), a
  nearest OpenCV resize visits exactly the same pixels as the cached index
  arrays, verified with `np.array_equal` on the preprocessed tensor. The old
  advanced-index path remains for arbitrary sizes, so 1366x768 stays
  bit-identical too. This is 2.56 -> 0.99 ms; it is not a lower-resolution
  input.
- **Decode only considers the classes `build_world` consumes.** That is the
  seven live classes plus optional `safe`, `zone`, `projectile`, `super_area`
  and `pet`; the current export has only the seven, so its nine brawler-name
  boxes are dropped. The 14 live boxes are exactly the old decode's live
  boxes; the brawler-name ones had no consumer. This is 2.19 -> 0.90 ms.
- **512 was tested and is refused by the export.** The ONNX input is declared
  `[1, 3, 640, 640]`; feeding a 512 tensor fails with `INVALID_ARGUMENT: Got:
  512 Expected: 640`. It is not a runtime knob: a 512 test needs a model
  re-exported/retrained at 512, and none exists in this checkout. No quality
  claim is made for 512.
- The final NMS still runs on the classes `build_world` consumes, class-wise
  and in the same greedy order. `merge` remains the rule boxes plus the
  model's.

### Final three runs

Command: `vanta bench --pipeline --seconds 5 --warmup 10 --sizes
1280x720,1920x1080`; 150 measured frames per row. These are three separate
runs, not three selected rows from one run.

| Fixture | Canvas | `total` p50 r1 / r2 / r3 | `total` p95 r1 / r2 / r3 | `total` max r1 / r2 / r3 |
|---|---:|---:|---:|---:|
| match-real | 1920x1080 | **28.07 / 28.49 / 28.31** | **39.46 / 38.27 / 36.56** | 42.78 / 42.52 / 40.81 |
| match-drawn | 1920x1080 | **25.42 / 25.32 / 25.41** | **35.59 / 31.93 / 33.29** | 39.98 / 37.19 / 37.00 |
| match-real | 1280x720 | **18.65 / 19.76 / 19.24** | **24.62 / 27.39 / 26.61** | 27.35 / 29.34 / 28.70 |
| match-drawn | 1280x720 | **16.79 / 16.50 / 16.84** | **23.61 / 20.96 / 21.49** | 67.48 / 67.69 / 56.12 |

The honest verdict:

- **1080p p50 < 33 ms: yes, repeatably.** Worst of the three runs is 28.49 ms
  (real) and 25.42 ms (synthetic).
- **720p p95 < 33 ms: yes, repeatably.** Worst is 27.39 ms (real) and 23.61 ms
  (synthetic).
- The 1080p p95 did **not** stay under 33 ms in this final set: 36.56-39.46 ms
  real and 31.93-35.59 ms synthetic. That is not the claim (the claim is p50
  at 1080p, p95 at 720p), and it should not be reported as a 1080p p95 pass.
  The per-frame max reaches 42.8 ms on the real 1080p frame and 67.7 ms on the
  synthetic 720p frame from scheduler outliers; do not turn the p95 into
  "33 ms every frame".
- The bar stage is still in the total; this pass did not touch its algorithm.
  The map and model work is what moved the total.

### Reproducible moving replays

The generator is now part of the bench, not a local script:

```bat
.venv\Scripts\python.exe -m vanta bench --pipeline --moving ^
  --seconds 5 --warmup 10 ^
  --sizes 1280x720,1920x1080 ^
  --out models\bench-moving.json
```

`--moving` uses `MovingSource` in `vanta/core/pipeline_bench.py` and writes
`kind: "moving"` JSON. `--scenarios shift,leave,band` selects a subset;
`--fixture` and `--sizes` work as in the static bench. The source is
deterministic and in memory: no game, window, device or input. `shift` moves
the frame by a sub-pixel horizontal sine, `band` moves it vertically across
the scanner's bands, and `leave` paints one non-player bar out after 45
frames. `run_case` records `bar_misses` and `bar_extras` against the bars the
generator moved; a miss is not counted as a wrong value.

`leave` needs a non-player bar with an 8 px margin. A fixture that contains
only the player's bar skips that scenario with a warning; it is not reported
as a clean `leave` run.

One full run (150 measured frames per case, 12 cases):

| Fixture | Canvas | Scenario | `total` p50 / p95 / max | `map` p50 / p95 | `model` p50 / p95 |
|---|---:|---|---:|---:|---:|
| match-real | 1920x1080 | shift | 29.01 / 35.33 / 51.94 | 8.52 / 12.14 | 6.95 / 7.67 |
| match-real | 1920x1080 | leave | 28.29 / 37.13 / 40.61 | 8.56 / 13.12 | 6.94 / 8.02 |
| match-real | 1920x1080 | band | 29.47 / 36.04 / 41.24 | 8.37 / 11.32 | 6.95 / 8.41 |
| match-drawn | 1920x1080 | shift | 27.30 / 36.22 / 123.08 | 8.06 / 11.98 | 6.65 / 7.71 |
| match-drawn | 1920x1080 | leave | 25.67 / 32.73 / 37.15 | 7.62 / 11.18 | 6.52 / 7.30 |
| match-drawn | 1920x1080 | band | 27.26 / 35.69 / 36.90 | 8.02 / 12.00 | 6.59 / 7.67 |
| match-real | 1280x720 | shift | 20.29 / 26.69 / 28.77 | 4.73 / 7.34 | 6.95 / 8.37 |
| match-real | 1280x720 | leave | 18.75 / 22.61 / 24.42 | 4.45 / 6.31 | 6.98 / 7.91 |
| match-real | 1280x720 | band | 21.02 / 28.30 / 63.22 | 4.73 / 7.51 | 6.99 / 8.14 |
| match-drawn | 1280x720 | shift | 17.79 / 21.60 / 24.34 | 3.82 / 5.84 | 6.41 / 7.02 |
| match-drawn | 1280x720 | leave | 16.81 / 20.74 / 24.76 | 3.80 / 5.24 | 6.48 / 7.28 |
| match-drawn | 1280x720 | band | 18.14 / 23.57 / 24.28 | 3.92 / 5.95 | 6.49 / 7.62 |

The generator found a detector limitation, not a stale-value bug: on the real
720p fixture the thin top bar is missed on 107/150 `shift` frames and 62/150
`band` frames after interpolation changes its fractional phase; on 1080p
`shift` there are 7 edge partials (`extras`) and on `band` 8 misses / 8
extras. The synthetic rows have zero mismatches, and `leave` has **0 misses
and 0 extras** at both sizes, so no bar survived after being painted out.
The harness prints the counts and does not turn a miss into a pass. The 48 px
band movement deliberately exceeds `2 * BAND_PAD * DETECT_SCALE` (40 px), so
the scanner must re-acquire bars through its stripe cycle; this is why the
moving p95 at 1080p is 32.7-37.1 ms and one max outlier is 123 ms. Those are
the stress numbers, not the static target: the three-run table above is the
one that must stay under 33 ms.

The whole loop is measured with `ShadowDevice`; no input is sent and no
Brawl Stars, login or window is opened by these commands.
