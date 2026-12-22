"""Per-brawler playstyle overrides.

The global playstyle is the one selected in the app. A brawler can carry its
own file instead: full auto switches to it when it picks that brawler, and a
single-brawler run starts with it. An empty entry means "use the global one".

The mapping lives in the settings file as `brawler_playstyles`:
`{"bull": "bush_camper.pyla"}`. Only known brawler ids and plain `.pyla`
file names are kept. Nothing here imports Tk or runs a playstyle.
"""
from __future__ import annotations

import os

from .brawlers import BY_ID


def normalise(value, known=None) -> dict:
    """A clean `{brawler id: file name}` map; bad rows are dropped."""
    ids = BY_ID if known is None else known
    if not isinstance(value, dict):
        return {}
    out = {}
    for key, raw in value.items():
        if not isinstance(key, str) or not isinstance(raw, str):
            continue
        brawler = key.strip().lower()
        name = raw.strip()
        if brawler not in ids or not name:
            continue
        if os.path.basename(name) != name or not name.lower().endswith(".pyla"):
            continue
        out[brawler] = name
    return out


def style_for(mapping, brawler_id) -> str:
    """The file name saved for one brawler, or empty for the global one."""
    if not isinstance(mapping, dict):
        return ""
    key = str(brawler_id or "").strip().lower()
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


def available_names(dirs=None) -> list:
    """Every `.pyla` file name in the playstyle folders, sorted."""
    if dirs is None:
        from .resources import playstyles_dirs
        dirs = playstyles_dirs()
    names = []
    for folder in dirs:
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for entry in entries:
            if entry.lower().endswith(".pyla") and entry not in names:
                names.append(entry)
    return sorted(names)


def choices(names) -> list:
    """The cycle order: use global first, then every file name."""
    clean = sorted({str(name) for name in names or ()
                    if isinstance(name, str) and name.lower().endswith(".pyla")})
    return [""] + clean


def next_style(mapping, brawler_id, names) -> str:
    """The next choice in the cycle: global, file, file, ..., global."""
    options = choices(names)
    current = style_for(mapping, brawler_id)
    if current not in options:
        current = ""
    return options[(options.index(current) + 1) % len(options)]


def resolve_style(name, dirs=None) -> str:
    """The full path of a saved file name, or empty when it is not there."""
    if not isinstance(name, str) or not name:
        return ""
    base = name.strip()
    if os.path.basename(base) != base or not base.lower().endswith(".pyla"):
        return ""
    if dirs is None:
        from .resources import playstyles_dirs
        dirs = playstyles_dirs()
    for folder in dirs:
        candidate = os.path.join(folder, base)
        if os.path.isfile(candidate):
            return candidate
    return ""


def effective_playstyle(mapping, brawler_id, global_path, dirs=None) -> str:
    """The file a brawler runs: its own override, else the global one."""
    name = style_for(mapping, brawler_id)
    if name:
        found = resolve_style(name, dirs)
        if found:
            return found
    return global_path
