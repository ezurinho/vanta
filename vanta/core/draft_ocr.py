"""Draft screen read: find the brawler names on a draft screenshot.

First pixel step of the live draft route. The draft screen has a fixed
layout: ban slots and pick slots, each holding a brawler name (or a number,
for the pick order). A layout file (`draft-layout.json`) names the slots as
normalized rectangles; a template bank (`draft-templates/<id>.png`, one small
grayscale image per brawler name) is compared with each slot crop by
normalized mean-squared error after both are resized to a fixed thumbnail.

Nothing is guessed: with no layout or no templates the reply is an explicit
status and the ids stay empty. The template bank ships empty and
`tools/make_draft_templates.py` crops a bank from a screenshot the player
supplies (one rectangle per brawler, coordinates on the command line).

The matcher is numpy + Pillow, both already part of the live extras; without
them `read_draft` answers `status: "unavailable"`.
"""
from __future__ import annotations

import json
import os

from . import draft_reader
from .brawlers import BY_ID

LAYOUT_NAME = "draft-layout.json"
TEMPLATES_DIR = "draft-templates"
THUMB = (24, 24)        # thumbnail both the slot and the template become
MAX_ERROR = 0.06        # mean squared error on a 0..1 scale above this is "no match"
MIN_BANK = 1

LAYOUT_TEMPLATE = {
    "schema": 1,
    "note": "normalized rectangles (x, y, w, h) in 0..1 of the screenshot "
            "size; each slot carries the side it belongs to and its index",
    "slots": [
        {"side": "bans", "index": 0, "rect": [0.05, 0.10, 0.08, 0.06]},
        {"side": "allies", "index": 0, "rect": [0.05, 0.80, 0.08, 0.06]},
        {"side": "foes", "index": 0, "rect": [0.87, 0.80, 0.08, 0.06]},
    ],
}


def empty_layout() -> dict:
    return {"schema": 1, "slots": []}


def load_layout(path: str | None = None, directory: str | None = None) -> tuple:
    """The layout from `path`, or `<directory>/draft-layout.json` when present.

    Returns `(layout, error)`: an empty layout and a short reason when there
    is none or it is unreadable, so the caller can say why.
    """
    target = path
    if not target and directory:
        candidate = os.path.join(directory, LAYOUT_NAME)
        if os.path.isfile(candidate):
            target = candidate
    if not target:
        return empty_layout(), "no layout file"
    if not os.path.isfile(target):
        return empty_layout(), "layout file not found: %s" % target
    try:
        with open(target, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as error:
        return empty_layout(), "layout unreadable: %s" % error
    return normalise_layout(raw), ""


def normalise_layout(raw) -> dict:
    slots = []
    if isinstance(raw, dict) and isinstance(raw.get("slots"), list):
        for item in raw["slots"]:
            if not isinstance(item, dict):
                continue
            side = str(item.get("side") or "").strip().lower()
            if side not in ("bans", "allies", "foes"):
                continue
            rect = item.get("rect")
            if not isinstance(rect, (list, tuple)) or len(rect) != 4:
                continue
            try:
                x, y, w, h = [float(value) for value in rect]
            except (TypeError, ValueError):
                continue
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and w > 0.0 and h > 0.0):
                continue
            try:
                index = int(item.get("index", 0))
            except (TypeError, ValueError):
                index = 0
            slots.append({"side": side, "index": index,
                          "rect": [x, y, min(w, 1.0 - x), min(h, 1.0 - y)]})
    return {"schema": 1, "slots": slots}


def load_bank(directory: str | None = None) -> tuple:
    """The template bank from `directory`: `{brawler_id: grayscale thumbnail}`."""
    if not directory or not os.path.isdir(directory):
        return {}, "no template folder: %s" % (directory or "(empty)")
    try:
        import numpy as np  # type: ignore
        from PIL import Image  # type: ignore
    except ImportError:
        return {}, "Pillow and numpy are needed to read a template bank"
    bank = {}
    for name in sorted(os.listdir(directory)):
        if not name.lower().endswith(".png"):
            continue
        bid = name[:-4].strip().lower()
        if bid not in BY_ID:
            continue
        try:
            with Image.open(os.path.join(directory, name)) as image:
                bank[bid] = _thumb(image.convert("L"), np)
        except OSError:
            continue
    if not bank:
        return {}, "no templates in %s (run tools/make_draft_templates.py)" % directory
    return bank, ""


def _thumb(image, np):
    from PIL import Image  # type: ignore
    small = image.resize(THUMB, Image.BILINEAR)
    return np.asarray(small, dtype=np.float32) / 255.0


def _slot_crop(image, rect):
    width, height = image.size
    x0 = int(round(rect[0] * width))
    y0 = int(round(rect[1] * height))
    x1 = int(round((rect[0] + rect[2]) * width))
    y1 = int(round((rect[1] + rect[3]) * height))
    x0, y0 = max(0, min(width, x0)), max(0, min(height, y0))
    x1, y1 = max(x0, min(width, x1)), max(y0, min(height, y1))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    return image.crop((x0, y0, x1, y1))


def match_slot(crop, bank) -> tuple:
    """Best `(brawler_id, error)` for a grayscale slot crop, or `("", None)`."""
    import numpy as np  # type: ignore

    if crop is None or not bank:
        return "", None
    probe = _thumb(crop.convert("L"), np)
    best_id, best_err = "", None
    for bid, tmpl in bank.items():
        err = float(((probe - tmpl) ** 2).mean())
        if best_err is None or err < best_err:
            best_id, best_err = bid, err
    if best_err is None or best_err > MAX_ERROR:
        return "", best_err
    return best_id, best_err


def read_image(path: str):
    """Open a screenshot for reading; `(image, error)`."""
    if not path or not os.path.isfile(path):
        return None, "screenshot not found: %s" % (path or "(empty)")
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return None, "Pillow is needed to read a screenshot"
    try:
        with Image.open(path) as handle:
            return handle.convert("L").copy(), ""
    except OSError as error:
        return None, "screenshot unreadable: %s" % error


def read_draft(path: str, layout_path: str | None = None,
               templates_dir: str | None = None) -> dict:
    """Read the named draft slots from a screenshot.

    Returns a dict with `status` (`ok`, `no-layout`, `no-templates`,
    `unavailable`, `unreadable`), `slots` (each: side, index, rect, id,
    error, matched), `state` (`draft_reader.draft_state` shape) and `text`
    (the same state as text lines for `draft_reader.draft_state`).
    """
    out = {"status": "ok", "detail": "", "slots": [],
           "state": draft_reader.draft_state(""), "text": "", "count": 0}
    layout, layout_error = load_layout(layout_path, os.path.dirname(path) if path else None)
    if layout_error:
        out["status"] = "no-layout" if "no layout" in layout_error or "not found" in layout_error else "unreadable"
        out["detail"] = layout_error
        return out
    if not layout["slots"]:
        out["status"] = "no-layout"
        out["detail"] = "layout has no slots"
        return out
    try:
        import numpy  # noqa: F401  # type: ignore
        import PIL  # noqa: F401  # type: ignore
    except ImportError:
        out["status"] = "unavailable"
        out["detail"] = "Pillow and numpy are needed to read a screenshot"
        return out
    bank, bank_error = load_bank(templates_dir)
    if bank_error:
        out["status"] = "no-templates"
        out["detail"] = bank_error
        return out
    image, image_error = read_image(path)
    if image_error:
        out["status"] = "unreadable"
        out["detail"] = image_error
        return out
    lines = {side: [] for side in ("bans", "allies", "foes")}
    for slot in layout["slots"]:
        crop = _slot_crop(image, slot["rect"])
        bid, err = match_slot(crop, bank)
        entry = {"side": slot["side"], "index": slot["index"],
                 "rect": slot["rect"], "id": bid,
                 "error": None if err is None else round(err, 4),
                 "matched": bool(bid)}
        out["slots"].append(entry)
        if bid and bid in BY_ID:
            if BY_ID[bid].name not in lines[slot["side"]]:
                lines[slot["side"]].append(BY_ID[bid].name)
            out["count"] += 1
    text_lines = ["%s: %s" % (side, ", ".join(names))
                  for side, names in lines.items() if names]
    out["text"] = "\n".join(text_lines)
    out["state"] = draft_reader.draft_state(out["text"])
    return out


def format_read(result: dict) -> str:
    """The read result as short lines: the status, the slots and the state."""
    status = result.get("status", "")
    lines = ["draft read \u00b7 %s" % status]
    if result.get("detail"):
        lines.append(result["detail"])
    if status != "ok":
        return "\n".join(lines) + "\n"
    for slot in result.get("slots") or []:
        lines.append("%s %d: %s" % (slot["side"], slot["index"] + 1,
                                    BY_ID[slot["id"]].name if slot.get("id") in BY_ID
                                    else "not matched"))
    if result.get("text"):
        lines.append(result["text"].replace("\n", " \u00b7 "))
    return "\n".join(lines) + "\n"
