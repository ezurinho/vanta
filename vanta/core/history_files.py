"""Read the log folder without parsing any log."""
from __future__ import annotations

import os


def log_names(directory: str) -> set | None:
    """The log names in the folder, without stat-ing any of them."""
    try:
        with os.scandir(directory) as entries:
            return {item.name for item in entries
                    if item.name.endswith(".jsonl")}
    except OSError:
        return None


def log_files(directory: str) -> tuple:
    """Newest first, with one stat per file for the whole scan."""
    try:
        folder = os.stat(directory)
    except OSError:
        return None, []
    found = []
    try:
        entries = os.scandir(directory)
    except OSError:
        return folder.st_mtime_ns, []
    with entries:
        for item in entries:
            if not item.name.endswith(".jsonl"):
                continue
            try:
                stat = item.stat(follow_symlinks=False)
            except OSError:
                continue
            found.append((stat.st_mtime_ns, item.path, stat))
    found.sort(reverse=True)
    newest = found[0] if found else None
    state = (folder.st_mtime_ns,
             os.path.basename(newest[1]) if newest else None,
             newest[2].st_mtime_ns if newest else 0,
             newest[2].st_size if newest else 0)
    return state, [(path, stat) for _stamp, path, stat in found]
