"""Import a .pyla file into the user's playstyles folder.

A playstyle shared in a chat arrives as a file somewhere in Downloads. The
Playstyles page's import button picks it, checks it with the same parser the
engine uses, and copies it into the user folder the app already reads. A
name already taken (in the user folder or in the bundled one) gets a number,
so an import never overwrites a file and never shadows a bundled playstyle.
"""
from __future__ import annotations

import os

from . import pyla
from .resources import playstyles_dirs


def _bundled_names():
    try:
        folder = playstyles_dirs()[0]
        return {name.lower() for name in os.listdir(folder)
                if name.lower().endswith(".pyla")}
    except OSError:
        return set()


def free_name(folder, name, bundled=None):
    """A .pyla name not used in the folder or by a bundled playstyle."""
    base = os.path.basename(str(name or ""))
    stem = base[:-5] if base.lower().endswith(".pyla") else base
    stem = stem or "playstyle"
    taken = {item.lower() for item in (
        bundled if bundled is not None else _bundled_names())}
    try:
        taken.update(item.lower() for item in os.listdir(folder))
    except OSError:
        pass
    candidate = stem + ".pyla"
    index = 2
    while candidate.lower() in taken:
        candidate = "%s-%d.pyla" % (stem, index)
        index += 1
    return candidate


def import_playstyle(source, folder=None):
    """Check one .pyla file and copy it into the user folder.

    Returns `{"ok": True, "path", "name", "id", "renamed"}` or
    `{"ok": False, "error"}` with the parser's own sentence.
    """
    source = str(source or "")
    if not source or not os.path.isfile(source):
        return {"ok": False, "error": "no file selected"}
    base = os.path.basename(source)
    if not base.lower().endswith(".pyla"):
        return {"ok": False, "error": "not a .pyla file"}
    try:
        document = pyla.parse_file(source)
    except pyla.PylaError as error:
        return {"ok": False, "error": str(error)}
    target_folder = folder or playstyles_dirs()[1]
    try:
        os.makedirs(target_folder, exist_ok=True)
    except OSError as error:
        return {"ok": False, "error": str(error)}
    if os.path.abspath(os.path.dirname(source)) == os.path.abspath(
            target_folder):
        return {"ok": False, "error": "already in the playstyles folder"}
    name = free_name(target_folder, base)
    target = os.path.join(target_folder, name)
    try:
        pyla.save_document(target, document)
    except pyla.PylaError as error:
        return {"ok": False, "error": str(error)}
    return {"ok": True, "path": target, "name": document.name,
            "id": document.id, "renamed": name != base}
