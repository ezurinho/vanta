"""The Pyla playstyle harness, moved into VANTA.

The upstream repository ``ezurinho/pyla-playstyles`` is archived: its checks,
fuzzer, log replay and flat reports live here now, next to the playstyles they
exercise. The bundled playstyle is ``playstyles/pyla_ball_hawk.pyla``.

Nothing in this package opens a window, a device or the game. ``check_env``
runs the playstyle the way Pyla does, ``fuzz_env`` throws hostile states at it,
``replay_logs`` grades real match logs and ``doctor`` reads the setup.
"""
from __future__ import annotations

import os

from .. import __version__

VERSION = __version__


def bundled_playstyle() -> str:
    """The playstyle the harness checks when no file is named."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "playstyles", "pyla_ball_hawk.pyla")


def roster_path() -> str:
    """The brawler kits the fuzzer and the replay read."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, "assets", "roster.json")


def playstyles_dir() -> str:
    """The folder that holds every bundled .pyla file."""
    return os.path.dirname(bundled_playstyle())


def bundled_playstyles() -> list:
    """Every bundled .pyla file, sorted by name."""
    folder = playstyles_dir()
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(".pyla"))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names]
