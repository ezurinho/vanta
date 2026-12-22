# Round 202: wounded enemy bars, harness names, dead code

## What changed

- `vanta/core/screenvision.py`: the half-scale grouping now lets a wider row
  continue a group when the other edge stays put (the health number covers
  one end of a bar on some rows). The group's own spread still has to stay
  inside `SPAN_TOLERANCE`, so a wide row that would break the spread starts
  its own group instead of killing the bar. `_confirm` looks one pixel
  further for the dark track when the candidate's edge pixel is not already
  the track, so a wounded bar whose fill ends on the antialiased pixel is
  still measured by its track. The top-left HUD red bar is no longer read as
  an enemy body.
- `scripts/fire_bench.py`: a shared `SceneDetector` is reset before each
  saved frame, so a frame's reading no longer depends on the file before it.
- `vanta/harness/check_env.py`: `SAFE_GLOBALS` is built from
  `sandbox.SAFE_BUILTINS` plus the engine's own helpers. A playstyle that
  uses `bool`, `sorted`, `list`, `enumerate`, `any` or `all` now runs in the
  harness the same way it runs in the live sandbox.
- Removed `vanta/core/vision_onnx.py` and `tests/test_vision_onnx.py`: the
  module was not called by the app; `vanta/core/model.py` owns the model
  loading path.
- Tests: `tests/test_screenvision.py` gains the grouping cases, the real
  frame 040 enemy bar, the detector body and the top-left HUD check;
  `tests/test_fire_bench.py` gains the shared-detector check;
  `tests/test_pyla_check_env_summary.py` gains the sandbox-names checks.

## Measured on the saved frames

`python scripts/fire_bench.py` on 23 frames:

- `captures/match`: 8 `enemy_not_detected` (was 9), 2 `out_of_range` (was 1),
  1 `no_enemy_visible`. Frame 040 now finds the enemy bar (71x8, fill 0.35)
  and reports `out_of_range` instead of `enemy_not_detected`.
- The 7 remaining `enemy_not_detected` frames in `captures/match` show the
  Heist safe's red bar, not an enemy body; the wide pass still sees it.
- The 720p real fixture now finds 1 bar (the player's), not 2: the old
  second bar was a green bush blob at the top of the frame.

## Sample rules

- A run continues a group when the rows are adjacent and either both edges
  stay within `ROW_TOLERANCE`, or one edge stays within 1 px while the other
  grows, as long as the group's left and right spreads stay within
  `SPAN_TOLERANCE`.
- A wounded bar's track is looked up one pixel past the candidate edge only
  when that edge pixel is not already track-like.
- The harness and the live sandbox expose the same builtin names.

## Sources

1. `docs/QUALITY.md` live perception lead: frame 040, a 27 px wounded fill
   with the health number over the track.
2. A Novel Connected-Components Algorithm for 2D Binarized Images, Algorithms
   2025, 18(6), 344: runs are merged across adjacent rows by overlap
   connectivity. https://www.mdpi.com/1999-4893/18/6/344
3. Coverage, inkvec: an anti-aliased edge pixel is a blend of foreground and
   background, and the coverage fraction is the projection onto the
   foreground-background axis. https://logolabs.github.io/inkvec/algorithm/02-coverage.html
4. `vanta/core/sandbox.py` `SAFE_BUILTINS`: the builtin names the live
   playstyle sandbox exposes.
