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

### Third pass: the bar layout cache (`bars` only)

The scan now runs once to locate the bars. The next two frames re-run the
same half-scale masks, groups and `_confirm` on the rows and columns around
each cached window, so the candidate is derived from the current frame and
not from the old one; only every third frame scans the whole frame. That
distinction matters: re-confirming an old window was measured to return
`fill 0.0` where a fresh scan read `0.931` when the bar moved one pixel, and
that is a different HUD value, not just a slower frame. The band path is
checked against `find_bars` after 1-5 px shifts and returns the same bar; a
bar that left its band, vanished or changed shape (a bar's colour pass comes
back short) forces a full scan in that same frame. A *new* bar outside every
band is found by the scheduled full scan, at most three frames later (~100 ms
at 30 fps); one that appears inside a band is found immediately. The cache is
off below 1280x720, so the small synthetic tests and the 960x540 canvas keep
the old behaviour, and `reset`/a new frame shape clears it.

The benchmark repeats one decoded frame. The band path still re-reads every
bar on every frame and still pays the scheduled full scan, but a frame that
actually moves can make a band come back short and add a fallback full scan,
so the numbers below are this bench's, not a promise for every live frame;
the 720p margin is small. `ms_mean` is the per-frame average and `p50` alone
describes the two band frames in three.

A moving stress replay (ten shifted variants of the real frame, 1-5 px
horizontal/vertical/diagonal, cycled 15 times through `BarDetector.detect`)
measures `bars` 1.59/22.88 ms p50/p95 at 1080p with 60 of 150 frames falling
back to a full scan, and **9.90/11.06 ms at 720p with 90 of 150** falling
back. The fallback is what keeps the readings current when a shifted bar no
longer matches its band. So the 720p `bars` p50 below 8 ms and the 720p
`total` below are the bench's band mix; on that stress replay the 720p bar
scan alone is already ~10 ms p50 and the total is not a moving-match total.
At 1080p the same replay still meets the `bars` p50 goal.

| Fixture | Canvas | `bars` before p50/p95 | `bars` after p50/p95 (mean) | `total` before p50 | `total` after p50/p95 (mean) |
|---|---:|---:|---:|---:|---:|
| match-real | 1920x1080 | 23.15 / 32.88 | **2.09 / 23.22** (8.63) | 58.73 | **36.66 / 59.09** (42.79) |
| match-real | 1280x720 | 11.58 / 14.20 | **1.58 / 12.60** (4.93) | 35.60 | **27.04 / 39.37** (29.82) |
| match-drawn | 1920x1080 | 13.58 / 16.32 | **2.34 / 14.55** (5.98) | 45.15 | **35.03 / 48.53** (37.76) |
| match-drawn | 1280x720 | 6.83 / 8.85 | **1.64 / 7.51** (3.33) | 28.51 | **24.20 / 30.88** (25.51) |

`bars` p50 is under 8 ms at both canvases; the goal is met. The p95 is the
full-scan frame, and it is the new `bars` cost to watch: 23.2 ms at 1080p and
12.6 ms at 720p. The p50 `total` at 720p is 27.04 ms in this run and also in
the median of three (27.04 / 26.26 / 28.01), so it is under 28 in two of
three; the margin is not comfortable. At 1080p the p50 `total` is 36.85 ms in
the median of three (36.66 / 36.85 / 37.25): the goal of 33 ms was **not**
met, and it is reported as measured. 30 fps is not stable at either size: the
720p average is 33.5 fps but its p95 is 39.4 ms, and the 1080p average is
23.4 fps. The full scan every third frame is the price of finding a bar that
entered the view; lowering that frequency buys p95 at the cost of a longer
blind window, and a background thread was already measured as unstable and
stays out.

Every reading is unchanged on all six fixture/size rows: `walls` 52/45 and
`bushes` 120/98 on the real frame, 1/3 and 1/2 on the synthetic one, `bars`
3/2/3/3, `hp` 1.0, `ammo` 1.0, `super` 0.2916666666666667, stage `MATCH`,
and the same for both launcher rows (lobby, no bars).

**Resolution note for MuMu:** use **1280x720**. It is the largest canvas in
this bench where the bar/scene rules still read a real match (`960x540` drops
the player bar and reports a lobby, so it is not a valid lower setting). At
720p this machine is 27.0 ms p50 / 39.4 ms p95 (median of three runs), 33.5
fps average on the bench's band mix: the p50 fits 30 fps, the full-scan frame
and the moving stress replay do not, so it is
**not a stable 30 fps** with this model. 1080p is 36.9 ms p50 / 59.1 ms p95
and is not a 30 fps setting on this hardware.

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

- The synthetic 1280x720 match is under the 30 fps budget at p50 (24.20 ms)
  and at p95 (30.88 ms).
- The real Duo window at the same canvas is 27.04 ms p50 and 39.37 ms p95:
  the p50 fits, the scheduled full bar scan does not, so it is not a stable
  30 fps. The extra foliage is in `bars`, not in the model.
- 1920x1080 still does not fit on this machine with this model and these
  rules: 36.9 ms p50 / 59.1 ms p95 per whole frame. The bar scan is no longer
  the p50 bottleneck (2.0 ms), but its full-scan frame is. Do not read the
  1080p numbers as 30 fps.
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
