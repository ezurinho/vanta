"""The brawler faces, pre-scaled so the packaged app never needs Pillow.

The source art is kept at assets/brawlers/<id>.png; the folders 26, 34, 38 and
50 hold Lanczos-resized copies for each place the UI draws a face. Tk's own
PhotoImage reads PNG with alpha, which keeps the exe lean and the portraits
crisp without a runtime image library.
"""
from __future__ import annotations

import os
import threading
import tkinter as tk

from .resources import asset_path

SIZES = (26, 34, 38, 50)

# Every face ever loaded. A Tk image whose __del__ runs on a worker thread
# calls Tcl from the GC and can abort the interpreter with Tcl_AsyncDelete;
# pinning them until the window says goodbye means the finalizer only runs
# after `forget()` has orphaned them (see `ui.App.destroy`).
_CREATED: list = []


class _FaceImage(tk.PhotoImage):
    """A PhotoImage whose finalizer never calls Tcl from a worker thread.

    CPython's `tkinter.Image.__del__` deletes the image through Tk. When the
    garbage collector runs on one of the app's worker threads and collects a
    face from a window that is already gone, that call is a cross-thread Tcl
    call and Tcl aborts the interpreter with `Tcl_AsyncDelete`. The faces are
    deleted explicitly by `forget()` while the interpreter is alive, so the
    finalizer only has to do nothing unsafe.
    """

    def __del__(self):
        try:
            if threading.current_thread() is not threading.main_thread():
                return
            self.tk.call("image", "delete", self.name)
        except Exception:
            pass


def path_for(brawler_id: str, size: int) -> str:
    return asset_path("assets", "brawlers", str(size), "%s.png" % brawler_id)


def load(master, brawler_id: str, size: int):
    """One PhotoImage, or None when the asset is missing or unreadable."""
    path = path_for(brawler_id, size)
    if not os.path.isfile(path):
        return None
    try:
        image = _FaceImage(master=master, file=path)
    except tk.TclError:
        return None
    _CREATED.append(image)
    return image


def forget(orphan_tk) -> None:
    """Delete and detach every loaded face, on the thread that owns Tk."""
    for image in _CREATED:
        try:
            image.tk.call("image", "delete", image.name)
        except Exception:
            pass
        image.tk = orphan_tk
    _CREATED.clear()
