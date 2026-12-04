"""The brawler faces, pre-scaled so the packaged app never needs Pillow.

The source art is kept at assets/brawlers/<id>.png; the folders 26, 34, 38 and
50 hold Lanczos-resized copies for each place the UI draws a face. Tk's own
PhotoImage reads PNG with alpha, which keeps the exe lean and the portraits
crisp without a runtime image library.
"""
from __future__ import annotations

import os
import tkinter as tk

from .resources import asset_path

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
