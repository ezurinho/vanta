"""What each mode asks the play file to be.

The picker already reads the mode and picks the brawler. This is the same idea
for the other half of the auto choice: the playstyle. Brawl Ball is a ball
mode with a kick plan, Trio Showdown shares a team, and everything else runs
the universal file. A missing file is not fatal: the universal one plays.
"""
from __future__ import annotations

import os

from .resources import playstyles_dirs

DEFAULT_PLAYSTYLE = "universal.pyla"
PLAYSTYLE_BY_MODE = {
    "brawl_ball": "ball_hawk.pyla",
    "showdown_trio": "trio_showdown_v4.pyla",
}


def playstyle_name(mode_id: str) -> str:
    """The bundled file this mode wants, whether or not it is on disk."""
    return PLAYSTYLE_BY_MODE.get(mode_id, DEFAULT_PLAYSTYLE)


def playstyle_path_for(mode_id: str) -> str:
    """The recommended file if it exists, then universal, then any file."""
    wanted = playstyle_name(mode_id)
    folders = playstyles_dirs()
    for folder in folders:
        candidate = os.path.join(folder, wanted)
        if os.path.isfile(candidate):
            return candidate
    for folder in folders:
        candidate = os.path.join(folder, DEFAULT_PLAYSTYLE)
        if os.path.isfile(candidate):
            return candidate
    for folder in folders:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if name.endswith(".pyla"):
                return os.path.join(folder, name)
    return ""
