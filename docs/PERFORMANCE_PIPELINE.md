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
budget 33.3 ms: 150/150 frames over; frame p95 46.5 ms (max 66.4 ms);
worst bars 15.3 ms (33% of p95)
detail: bars 15.3, model 12.9, map 11.9, screen 7.0 (ms p95)
```

The exit code stays 0: over-budget is a measurement, not a broken fixture. A
missing/unreadable fixture is a skip with a warning; no readable fixture is
exit code 6. The JSON `budget` object has `measured`, `over`, `over_frames`,
`p95_over`, `max_over`, `worst_stage`, `detail` and the same `warning`.

## What this says about playing

- The synthetic 1280x720 match misses the 30 fps budget even at p50
  (34.64 ms; 120/150 frames over, p95 38.96 ms). Its `step` alone is 29.64 ms,
  so the command path is close; the screen read is what pushes the whole
  frame over.
- The real Duo window at the same canvas is 39.90 ms p50 and 150/150 frames
  over; the extra foliage is in `bars`, not in the model.
- 1920x1080 does not fit on this machine with this model and these rules:
  58-67 ms per whole frame. The budget reports it, and `bars`/`map` are the
  stages to attack next. Do not read the 1080p numbers as 30 fps.
- The inference stage alone is 10-12 ms on DirectML, so the model is no
  longer the frame budget; the rule-based bar scan and map reader are. That
  is the opposite of the pre-optimization state, where the model + decode
  could exceed 30 ms by itself.

The durable numbers are in `models/bench-pipeline.json` (ignored by git); the
`cases` array keeps every size and fixture, and `providers` keeps the actual
DML/CPU choice so a CPU fallback is visible rather than averaged away.
