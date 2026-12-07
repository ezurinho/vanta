"""Extract frames from a scrcpy recording or any video, with a fixed step.

Two ways to get data for the seven-class detector:

    python scripts/extract_frames.py --video match.mp4 --step 15 --out training/raw
    python scripts/extract_frames.py --scrcpy --seconds 300 --step 15 --out training/raw

`--scrcpy` starts scrcpy with `--no-window --no-playback --no-control`,
records to a temporary Matroska file, stops after `--seconds`, and then
extracts frames from it. Nothing is shown and nothing is sent to the game. `--video` reads a file
made by scrcpy, OBS, the Windows Game Bar or anything else OpenCV can decode.

`--step` is in decoded frames, not seconds: at 30 fps, step 15 keeps two frames
per second. `--start` skips an initial segment, `--limit` caps the saved set,
and `--crop` removes a title bar or notification strip from the top.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.input import hidden_kwargs  # noqa: E402
from vanta.core.scrcpy import scrcpy_argv  # noqa: E402

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
SCRCPY_SECONDS = 300.0


def _cv2():
    try:
        import cv2
    except ImportError as error:
        raise OSError(
            'frame extraction needs opencv-python: python -m pip install -e ".[live]"'
        ) from error
    return cv2


def find_scrcpy(explicit: str | None = None) -> str | None:
    return explicit or os.environ.get("VANTA_SCRCPY") or shutil.which("scrcpy")


def record_scrcpy(executable: str, seconds: float, serial: str | None = None,
                  adb: str | None = None) -> tuple[str, str]:
    """Record `seconds` of scrcpy video into a temporary folder.

    Returns `(recording, folder)`; the caller removes the folder after
    extraction. The error includes the tail of scrcpy's log, because "exited"
    without its reason is not actionable.
    """
    if seconds <= 0:
        raise ValueError("--seconds must be greater than zero")
    folder = tempfile.mkdtemp(prefix="vanta-frames-")
    record = os.path.join(folder, "capture.mkv")
    log_path = os.path.join(folder, "scrcpy.log")
    env = dict(os.environ)
    if adb:
        env["ADB"] = adb
    try:
        with open(log_path, "w+b") as log:
            process = subprocess.Popen(
                scrcpy_argv(executable, record, seconds, serial),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=log, env=env, **hidden_kwargs())
            try:
                process.wait(timeout=seconds + 30.0)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise OSError(
                    "scrcpy did not stop after %.0f seconds" % seconds) from None
        if process.returncode != 0:
            detail = _tail(log_path)
            raise OSError("scrcpy exited %s: %s"
                          % (process.returncode, detail or "no log"))
        if not os.path.isfile(record) or os.path.getsize(record) == 0:
            raise OSError("scrcpy wrote no video: %s" % (record,))
        return record, folder
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _tail(path: str, size: int = 600) -> str:
    try:
        with open(path, "rb") as handle:
            return handle.read()[-size:].decode("utf-8", "replace").strip()
    except OSError:
        return ""


def extract(video: str, out: str, step: int = 15, start: int = 0,
            limit: int | None = None, crop: int = 0, prefix: str = "frame",
            extension: str = "png", quality: int = 95) -> int:
    """Save every `step`-th decoded frame. Returns the number saved."""
    if step < 1:
        raise ValueError("--step must be at least 1")
    if start < 0:
        raise ValueError("--start cannot be negative")
    if limit is not None and limit < 1:
        raise ValueError("--limit must be at least 1")
    if crop < 0:
        raise ValueError("--crop cannot be negative")
    extension = extension.lower().lstrip(".")
    if extension not in ("png", "jpg", "jpeg"):
        raise ValueError("--ext must be png or jpg")
    if not 0 <= quality <= 100:
        raise ValueError("--quality must be between 0 and 100")
    if not os.path.isfile(video):
        raise OSError("no video at %s" % video)
    cv2 = _cv2()
    os.makedirs(out, exist_ok=True)
    existing = [name for name in os.listdir(out)
                if name.lower().endswith(IMAGE_EXTENSIONS)]
    if existing:
        raise OSError("%s already has frames; use a new --out" % out)

    capture = cv2.VideoCapture(video)
    if not capture.isOpened():
        raise OSError("OpenCV cannot open %s" % video)
    saved = 0
    index = 0
    try:
        while limit is None or saved < limit:
            ok, frame = capture.read()
            if not ok:
                break
            if index < start or (index - start) % step:
                index += 1
                continue
            if crop:
                frame = frame[crop:, :]
            if frame.size == 0:
                index += 1
                continue
            name = "%s-%06d.%s" % (prefix, saved + 1, extension)
            path = os.path.join(out, name)
            if extension in ("jpg", "jpeg"):
                params = [cv2.IMWRITE_JPEG_QUALITY, int(quality)]
            else:
                params = [cv2.IMWRITE_PNG_COMPRESSION, 3]
            if not cv2.imwrite(path, frame, params):
                raise OSError("OpenCV could not write %s" % path)
            saved += 1
            index += 1
    finally:
        capture.release()
    if saved == 0:
        raise OSError("no frames were saved; check --start, --step and the video")
    return saved


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="extract_frames.py",
        description="Save frames from a scrcpy recording or a video, with a fixed step.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", help="recording to decode")
    source.add_argument("--scrcpy", action="store_true",
                        help="record from the device with headless scrcpy")
    parser.add_argument("--out", required=True, help="folder for the frames")
    parser.add_argument("--step", type=int, default=15,
                        help="keep one frame every N decoded frames (default 15)")
    parser.add_argument("--start", type=int, default=0,
                        help="skip this many decoded frames first")
    parser.add_argument("--limit", type=int, default=None,
                        help="stop after this many saved frames")
    parser.add_argument("--crop", type=int, default=0,
                        help="remove this many rows from the top")
    parser.add_argument("--prefix", default="frame", help="saved filename prefix")
    parser.add_argument("--ext", default="png", choices=("png", "jpg"),
                        help="image format (default png)")
    parser.add_argument("--quality", type=int, default=95,
                        help="JPEG quality, 0-100")
    parser.add_argument("--seconds", type=float, default=SCRCPY_SECONDS,
                        help="scrcpy recording length (default %.0f)" % SCRCPY_SECONDS)
    parser.add_argument("--serial", default=None, help="adb serial for scrcpy")
    parser.add_argument("--adb", default=None, help="adb executable for scrcpy")
    parser.add_argument("--scrcpy-exe", default=None,
                        help="scrcpy.exe (default: VANTA_SCRCPY or PATH)")
    args = parser.parse_args(argv)

    temporary = None
    try:
        if args.video:
            video = args.video
            source_name = os.path.basename(video)
        else:
            executable = find_scrcpy(args.scrcpy_exe)
            if not executable:
                print("scrcpy was not found. Install it with:")
                print("  winget install --exact Genymobile.scrcpy")
                print("or set VANTA_SCRCPY to scrcpy.exe.")
                return 2
            print("recording %.0f s with %s (no window)" % (args.seconds, executable))
            video, temporary = record_scrcpy(
                executable, args.seconds, serial=args.serial, adb=args.adb)
            source_name = "scrcpy"
        saved = extract(video, args.out, step=args.step, start=args.start,
                        limit=args.limit, crop=args.crop, prefix=args.prefix,
                        extension=args.ext, quality=args.quality)
    except (OSError, ValueError) as error:
        print("extract_frames: %s" % error)
        return 1
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)
    print("saved: %d frames from %s -> %s" % (saved, source_name, args.out))
    print("next:  python scripts/label_helper.py --frames %s --out training/dataset" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
