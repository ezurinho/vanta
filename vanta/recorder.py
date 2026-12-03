"""Dataset recorder: frames from the emulator, or from a screen recording.

The models do not exist yet, so the scarce resource is time: every match
watched now is data later. This grabs frames at a chosen rate, drops the ones
that look like the previous saved frame, and writes a manifest plus an empty
labels file using the class names the detector expects.

    python -m vanta.recorder --out dataset/run01 --window "BlueStacks"
    python -m vanta.recorder --out dataset/run02 --video match.mp4 --fps 2

No emulator? The simulator window works the same way. Nothing here touches
ADB or the game: it only reads pixels.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
import zlib

from .vision import (
    AMMO,
    BALL,
    BUSH,
    ENEMY,
    ENEMY_HP,
    GEM,
    PLAYER,
    PLAYER_HP,
    SAFE,
    TEAMMATE,
    TROPHY,
    WALL,
    ZONE,
)

LABELS = (PLAYER, ENEMY, TEAMMATE, WALL, BUSH, BALL, GEM, SAFE, ZONE,
          TROPHY, AMMO, PLAYER_HP, ENEMY_HP)

BOXES = "x1,y1,x2,y2 in pixels, origin top-left"


# ---------- png ----------
def _bgr_to_rgb(data: bytes) -> bytes:
    """Swap red and blue in place: PNG stores RGB, capture gives BGR."""
    out = bytearray(data)
    out[0::3] = data[2::3]
    out[2::3] = data[0::3]
    return bytes(out)


def write_png(path: str, rows, width: int, height: int) -> None:
    """Write 8-bit RGB rows as a PNG, with no image library."""
    raw = bytearray()
    for row in rows:
        raw += b"\x00"          # filter type 0: none
        raw += row

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    blob = (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(blob)


# ---------- frame normalising ----------
def _rows(frame, width: int | None = None, height: int | None = None):
    """Any frame -> RGB bytes per row, width, height.

    Accepts a numpy BGR/BGRA array (mss, OpenCV), a flat BGR buffer with its
    size, or a list of rows of (b, g, r) pixels.
    """
    shape = getattr(frame, "shape", None)
    if shape is not None and len(shape) >= 2:
        height, width = int(shape[0]), int(shape[1])
        if len(shape) != 3 or shape[2] < 3:
            raise ValueError("frames need at least three channels")
        # 2::-1 is RGB whether the array is BGR or BGRA.
        return [frame[y, :, 2::-1].tobytes() for y in range(height)], width, height

    if isinstance(frame, (bytes, bytearray, memoryview)):
        if width is None or height is None:
            raise ValueError("a flat frame needs width and height")
        raw = bytes(frame)
        stride = len(raw) // height
        return ([_bgr_to_rgb(raw[y * stride:(y + 1) * stride]) for y in range(height)],
                width, height)

    height = len(frame)
    width = len(frame[0]) if height else 0
    rows = []
    for row in frame:
        rgb = bytearray()
        for pixel in row:
            rgb += bytes((pixel[2], pixel[1], pixel[0]))
        rows.append(bytes(rgb))
    return rows, width, height


def _thumbnail(rows, width: int, height: int, cols: int = 64, lines: int = 36):
    out = bytearray(cols * lines)
    for gy in range(lines):
        row = rows[min(height - 1, gy * height // lines)]
        for gx in range(cols):
            i = min(width - 1, gx * width // cols) * 3
            out[gy * cols + gx] = (row[i] + row[i + 1] + row[i + 2]) // 3
    return out


def _difference(a, b) -> float:
    """Fraction of cells that changed noticeably.

    A mean over the whole frame would erase a brawler walking across a mostly
    static map: the square is small, so its pixels barely move the average.
    Counting changed cells keeps small moving objects visible.
    """
    changed = sum(1 for x, y in zip(a, b, strict=True) if abs(x - y) > 8)
    return changed / float(len(a))


# ---------- sources ----------
class ScreenFrames:
    """The monitor, or one region of it."""

    def __init__(self, region: dict | None = None):
        import mss
        self._mss = mss.mss()
        self.region = region or self._mss.monitors[1]

    def grab(self):
        import numpy as np
        shot = self._mss.grab(self.region)
        return np.array(shot)[:, :, :3]


class VideoFrames:
    """A screen recording: decode it as fast as it plays, sample `fps`."""

    def __init__(self, path: str, fps: float = 2.0):
        import cv2
        self.cv2 = cv2
        self.capture = cv2.VideoCapture(path)
        if not self.capture.isOpened():
            raise SystemExit("cannot open video: %s" % path)
        native = self.capture.get(cv2.CAP_PROP_FPS) or 30.0
        self.step = max(1, int(round(native / max(0.01, fps))))

    def grab(self):
        ok, frame = self.capture.read()
        if not ok:
            return None
        for _ in range(self.step - 1):
            self.capture.read()
        return frame

    def close(self):
        self.capture.release()


def window_region(title: str) -> dict:
    """Client area of a window, in screen pixels (Windows)."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        raise SystemExit("window not found: %r (is it open and visible?)" % title)

    if user32.IsIconic(hwnd):
        raise SystemExit("window %r is minimised; restore it before recording" % title)
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise SystemExit("cannot measure window: %r" % title)
    if rect.right <= 0 or rect.bottom <= 0:
        raise SystemExit("window %r has no visible area; restore it" % title)
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return {"left": origin.x, "top": origin.y,
            "width": rect.right, "height": rect.bottom}


def parse_region(text: str) -> dict:
    try:
        left, top, width, height = (int(v) for v in text.split(","))
    except ValueError:
        raise SystemExit("--region wants left,top,width,height") from None
    return {"left": left, "top": top, "width": width, "height": height}


# ---------- recorder ----------
class Recorder:
    """Saves frames plus the two files a dataset needs: manifest and labels."""

    def __init__(self, out_dir: str, source_name: str = "screen", fps: float = 2.0,
                 dedup: float = 0.005, clock=time.monotonic):
        self.dir = out_dir
        self.frames_dir = os.path.join(out_dir, "frames")
        os.makedirs(self.frames_dir, exist_ok=True)
        if any(name.endswith(".png") for name in os.listdir(self.frames_dir)):
            raise SystemExit("%s already has frames; use a new --out" % self.frames_dir)
        self.fps = fps
        self.dedup = dedup
        self.clock = clock
        self.saved = 0
        self.skipped = 0
        self.last = None
        self.source_name = source_name
        self._manifest = open(os.path.join(out_dir, "manifest.jsonl"), "w", encoding="utf-8")
        self._labels = open(os.path.join(out_dir, "labels.jsonl"), "w", encoding="utf-8")
        with open(os.path.join(out_dir, "session.json"), "w", encoding="utf-8") as fh:
            json.dump({"created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                       "source": source_name, "fps": fps, "dedup": dedup,
                       "classes": list(LABELS), "boxes": BOXES}, fh, indent=2)

    def capture(self, frame, width: int | None = None, height: int | None = None,
                t: float | None = None) -> str | None:
        rows, w, h = _rows(frame, width, height)
        thumb = _thumbnail(rows, w, h)
        if self.last is not None and _difference(thumb, self.last) < self.dedup:
            self.skipped += 1
            return None

        name = "%06d.png" % (self.saved + 1)
        path = os.path.join(self.frames_dir, name)
        write_png(path, rows, w, h)

        self.saved += 1
        record = {
            "file": "frames/" + name,
            "index": self.saved,
            "t": round(t if t is not None else time.time(), 3),
            "width": w,
            "height": h,
            "source": self.source_name,
            "skipped_before": self.skipped,
        }
        self._manifest.write(json.dumps(record) + "\n")
        self._manifest.flush()
        self._labels.write(json.dumps({"file": "frames/" + name, "width": w,
                                       "height": h, "objects": []}) + "\n")
        self._labels.flush()
        self.skipped = 0
        self.last = thumb
        return path

    def run(self, source, seconds: float | None = None, max_frames: int | None = None) -> int:
        period = 1.0 / max(0.01, self.fps)
        end = None if seconds is None else self.clock() + seconds
        next_at = self.clock()
        while True:
            if end is not None and self.clock() >= end:
                break
            if max_frames is not None and self.saved >= max_frames:
                break
            frame = source.grab()
            if frame is None:
                break
            self.capture(frame)
            next_at += period
            delay = next_at - self.clock()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = self.clock()
        return self.saved

    def close(self) -> None:
        self._manifest.close()
        self._labels.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# ---------- cli ----------
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta.recorder",
        description="Save frames from the emulator or a screen recording, ready to label.")
    parser.add_argument("--out", required=True, help="dataset folder to create")
    parser.add_argument("--fps", type=float, default=2.0, help="frames per second to keep")
    parser.add_argument("--seconds", type=float, default=None, help="stop after N seconds")
    parser.add_argument("--max", type=int, default=None, help="stop after N saved frames")
    parser.add_argument("--dedup", type=float, default=0.005,
                        help="skip a frame when fewer than this fraction of the grid changed"
                             " (0 saves everything)")
    parser.add_argument("--region", default=None, help="left,top,width,height")
    parser.add_argument("--window", default=None, help="capture this window's client area")
    parser.add_argument("--video", default=None, help="read from a recording instead of the screen")
    args = parser.parse_args(argv)

    if args.video:
        source = VideoFrames(args.video, args.fps)
        name = os.path.basename(args.video)
    else:
        region = parse_region(args.region) if args.region else None
        if region is None and args.window:
            region = window_region(args.window)
        source = ScreenFrames(region)
        name = args.window or "screen"

    with Recorder(args.out, source_name=name, fps=args.fps, dedup=args.dedup) as recorder:
        try:
            recorder.run(source, seconds=args.seconds, max_frames=args.max)
        except KeyboardInterrupt:
            pass

    print("saved: %d frames -> %s" % (recorder.saved, recorder.frames_dir))
    if recorder.skipped:
        print("last run skipped %d near-duplicates" % recorder.skipped)
    print("label: edit labels.jsonl; classes in session.json; boxes are %s" % BOXES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
