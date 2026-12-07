# Dataset

Frames now, models later. The recorder only reads pixels: no ADB, no input,
nothing written to the game.

For the seven-class YOLO path, `training/README.md` owns the whole flow:
`scripts/extract_frames.py` cuts frames from a video or headless scrcpy,
`scripts/label_helper.py` writes the seven-class starter labels, and the guide
has the RTX 4060 Ti training and ONNX export commands. The recorder below is
the older manifest/JSONL format and stays useful for raw capture.

## Record

The emulator window, while you play however you play:

```bash
python -m vanta.recorder --out dataset/ladder-01 --window "BlueStacks" --fps 2 --seconds 600
```

A recording instead of a live window:

```bash
python -m vanta.recorder --out dataset/match-01 --video match.mp4 --fps 2
```

- `--region left,top,width,height` replaces `--window` (any capture area).
- The window has to be visible: this captures the screen, so a minimised
  window is refused and anything covering the emulator ends up in the frame.
  Keep it in front, or record the screen and cut frames from the video.
- `--dedup 0.005` skips a frame when fewer than 0.5% of a 64x36 grid changed;
  `0` saves everything. The check is per cell, so a brawler moving across a
  static map is not thrown away.
- `--max N` stops after N saved frames.

Two frames a second is plenty: the game runs at 60 and consecutive frames
repeat.

## What you get

```
ladder-01/
  frames/000001.png
  manifest.jsonl   file, index, t, width, height, source, skipped_before
  labels.jsonl     one line per frame, same order
  session.json     classes and the box convention
```

`labels.jsonl` starts with an empty `objects` list per frame, so labelling is
only filling it:

```json
{"file": "frames/000001.png", "width": 1280, "height": 720,
 "objects": [{"label": "enemy", "box": [812, 410, 858, 470]}]}
```

Classes are the ones `vision.py` reads: player, enemy, teammate, wall, bush,
ball, gem, safe, zone, trophy, ammo, player_health_bar, enemy_health_bar.
Boxes are `x1,y1,x2,y2` in pixels, origin at the top-left.

## From labels to a detector

`python -m vanta.live --model models/entities.onnx` loads a YOLO export and
merges its boxes with the rule-based bars and scene (`vanta/core/model.py`). A set
recorded and labelled here is exactly what fine-tunes one: label with the
class names above and pass the export's order with `--model-classes` (or a
`classes.json` or a per-model `<name>.classes.json` beside the model). No
weights are committed: `models/*.onnx` is already in `.gitignore`, and the
public models have conflicting or missing licences (PylaAI's repository says
CC BY-NC while its exports say AGPL-3.0; AngelFire has no LICENSE).
