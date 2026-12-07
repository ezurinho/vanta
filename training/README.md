# Training the seven-class detector

VANTA's live route can read health bars, the map and the ball without weights,
but a brawler sprite, a wall that colour confuses and a gem need a trained
detector. This is the path to that detector.

No public model checked for this project passed both the licence and the
contract test. PylaAI's repository is CC BY-NC 4.0, several Pyla ONNX exports
declare AGPL-3.0 in their own metadata, `AngelFireLA/BrawlStarsBotMaking` has
no repository licence, and VvokAI's public source has no licence file. None of
those weights is committed here; `scripts/fetch_model.py` is deliberately a
generic, licence-gated downloader, not a shortcut around that.

## 1. Capture frames

The data has to be your own screen or a recording you have the right to use.
Do not download a third-party Brawl Stars dataset without checking its licence.

From a video or an existing scrcpy recording:

```powershell
python scripts/extract_frames.py --video match.mp4 --step 15 --out training/raw
```

From the device with headless scrcpy (no window, no input):

```powershell
python scripts/extract_frames.py --scrcpy --seconds 300 --step 15 --out training/raw
```

`--step 15` keeps roughly two frames a second at 30 fps. `--start` skips an
intro, `--limit` caps the set, and `--crop` removes a title bar from the top.
Aim for 3,000-10,000 frames, spread over several maps, modes, brawlers and
lighting conditions. Keep frames with no enemies or no objective too: a model
trained only on busy frames learns that something is always there.

## 2. Generate starter labels

```powershell
python scripts/label_helper.py --frames training/raw --out training/dataset --val 0.2
```

This writes:

```text
training/dataset/
  images/train/  images/val/
  labels/train/  labels/val/
  classes.txt    classes.json    data.yaml
```

The pre-label uses the same rule detectors as the live route: health-bar
colours for `player`, `enemy` and `teammate`, the scene reader for `wall` and
`bush`, its gem objective for `gem`, and the HSV fallback for `ball`, kept
only where the scene reader also finds a ball on the floor. It is a
starting point, not ground truth. Open the dataset in a YOLO labelling tool and
fix every box before training. A model taught the pre-label's mistakes will
repeat them at 30 frames a second.

The class order is fixed and is exactly the live contract:

```text
0 player
1 enemy
2 teammate
3 wall
4 bush
5 ball
6 gem
```

`classes.json` is the sidecar `vanta.core.model` looks for beside an `.onnx`.
`data.yaml` has the same order, so the export and the runtime cannot drift.

## 3. Train on the RTX 4060 Ti

Training on the CPU is not the path: it is slow enough that the iteration loop
dies. The 4060 Ti is the target.

- 8 GB VRAM: `yolo11n.pt`, `imgsz=640`, `batch=8`, start here.
- 16 GB VRAM: the same model at `batch=16` is comfortable.
- `device=0` is the GPU. Do not put `device=cpu` in the command.
- 100 epochs is a starting point; early stopping is on by default. Expect
  hours, not minutes, for a few thousand images. Measure the first run rather
  than trusting an estimate.

Install the trainer in the same environment:

```powershell
python -m pip install -U ultralytics
```

Then, from the repository root:

```powershell
yolo detect train model=yolo11n.pt data=training/dataset/data.yaml epochs=100 imgsz=640 batch=8 device=0 workers=4 project=runs/detect name=seven-class
```

If the 8 GB card runs out of memory, lower `batch` to 4 before lowering
`imgsz`; the live contract is 640x640. The validation split is the frames the
model did not train on, so do not "fix" a bad validation score by moving those
frames into train.

## 4. Export and install

```powershell
yolo export model=runs/detect/train/weights/best.pt format=onnx imgsz=640 opset=12 simplify=True dynamic=False
New-Item -ItemType Directory -Force models | Out-Null
copy runs\detect\train\weights\best.onnx models\entities.onnx
copy training\dataset\classes.json models\classes.json
```

`models/*.onnx` is ignored by git, so the weight does not enter the repository.
The sidecar must sit beside the model and must contain the seven names in the
export order. If it is missing, pass the order explicitly:

```powershell
python -m vanta.live --model models\entities.onnx --model-classes player,enemy,teammate,wall,bush,ball,gem
```

Check the wiring without opening a window:

```powershell
python -m vanta.live --check
python -m vanta.live --replay docs\calibration\showdown-duo-1080p.webp --model models\entities.onnx
```

`--check` should print an `OK` model line with seven classes. `--replay` runs
the real detector and HUD on the saved calibration frame and sends nothing
(`--shot` captures a new frame from the device, so it is not the offline
check). A model
that loads but sees nothing is a training or preprocessing problem, not a live
problem: verify the exported ONNX on a held-out frame before `--shadow`.

Ultralytics exports carry the AGPL-3.0 licence in their metadata. If you share
the exported weight or a build that contains it, comply with that licence or
get a commercial Ultralytics licence; VANTA's own MIT licence does not replace
it.

## 5. Fetching a third-party model

If you obtain a model and have the right to use it:

```powershell
python scripts/fetch_model.py --url https://example/model.onnx --sha256 <64-hex> --license "CC BY-NC 4.0" --accept-license
```

The one export inspected here that answers the seven classes and the 640x640
input is Pyla's specific-brawler YOLOv8 export. Its ONNX metadata says
AGPL-3.0 while PylaAI's repository says CC BY-NC 4.0; that is unresolved, so
the preset is local-only and still asks for acceptance:

```powershell
python scripts/fetch_model.py --preset pyla-specific --accept-license --classes
python -m vanta.live --check
python -m vanta.live --replay docs\calibration\showdown-duo-1080p.webp
```

`--classes` writes the 99-name export order from the ONNX metadata to a
per-model sidecar. The socket maps `player_position`, `enemy_position` and
`teammate_position` to the live entity names. Expect wall and bush boxes on
the calibration frame; a low-confidence player box is a model limit, not a
wiring failure.

The script prints the licence, requires an explicit acceptance, verifies the
SHA-256 when supplied, and writes only under `models/`. It does not commit,
launch or redistribute anything. A non-commercial model stays a local file:
do not put it in `assets/`, a release archive or a build.
