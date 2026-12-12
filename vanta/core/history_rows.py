"""Turn one parsed log into one History row."""
from __future__ import annotations

import os
import time

from .modes import get


def history_entry(path: str, data: dict) -> dict:
    """One History row: the file and what its end record says it did."""
    when = time.localtime(data["mtime"])
    mode = data["mode"]
    if not mode:
        stem = os.path.basename(path)[:-6]
        parts = stem.split("_", 3)
        mode = parts[3] if len(parts) > 3 else stem
    return {
        "path": path,
        "mode": get(str(mode)).name,
        "when": when,
        "time": time.strftime("%H:%M", when),
        "seconds": data["seconds"],
        "size": data["size"],
        "result": data["result"],
        "brawler": data["brawler"],
        "goals": data["goals"],
        "kills": data["kills"],
        "deaths": data["deaths"],
        "failed": data["failed"],
        "damage": data["damage"],
        "frames": data["frames_real"],
    }
