"""Where bundled files live, in development and inside the .exe."""
from __future__ import annotations

import os
import sys


def base_dir() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def asset_path(*parts) -> str:
    return os.path.join(base_dir(), *parts)


def playstyle_path(name: str = "universal.pyla") -> str:
    return asset_path("playstyles", name)
