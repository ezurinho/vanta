"""The brawler faces, pre-scaled so the packaged app never needs Pillow.

The source art is kept at assets/brawlers/<id>.png; the folders 26, 34, 38 and
50 hold Lanczos-resized copies for each place the UI draws a face. Tk's own
PhotoImage reads PNG with alpha, which keeps the exe lean and the portraits
crisp without a runtime image library.
"""
from __future__ import annotations

import os
import tkinter as tk

from ..core.resources import asset_path

SIZES = (26, 34, 38, 50)


def path_for(brawler_id: str, size: int) -> str:
    return asset_path("assets", "brawlers", str(size), "%s.png" % brawler_id)


def load(master, brawler_id: str, size: int):
    """One PhotoImage, or None when the asset is missing or unreadable."""
    path = path_for(brawler_id, size)
    if not os.path.isfile(path):
        return None
    try:
        return tk.PhotoImage(master=master, file=path)
    except tk.TclError:
        return None


def load_map(master, map_id: str, height: int = 40):
    """The map's own render, at the exact size the UI will draw it.

    The UI shows a map in a square tile, so a portrait render is displayed
    whole and a square Showdown render still fits. The importer writes 30 px
    and 44 px copies; a height with no copy (an old call site, a test) falls
    back to the source and a whole subsample step, so a missing folder is a
    little slower and never blank.
    """
    height = max(8, int(height))
    path = asset_path("assets", "maps", str(height), "%s.png" % map_id)
    exact = os.path.isfile(path)
    if not exact:
        path = asset_path("assets", "maps", "%s.png" % map_id)
        if not os.path.isfile(path):
            return None
    try:
        image = tk.PhotoImage(master=master, file=path)
    except tk.TclError:
        return None
    if exact:
        return image
    step = max(1, int(round(image.height() / float(height))))
    return image.subsample(step, step)
