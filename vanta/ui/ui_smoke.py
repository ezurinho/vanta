"""The packaged window check: open the real App, prove it maps, close it."""
from __future__ import annotations

import sys
import tkinter as tk


def smoke_ui(wait_ms: int = 1200) -> int:
    """Open the real window, prove it maps, then close it.

    The packaged `--version` check proves the file runs; it does not prove a
    window exists. This check builds the same App a user gets, waits for Tk
    to map it, reads its real size and returns 1 when it never appears. The
    release workflow runs it on Windows before it publishes the exe.
    """
    from .app import App

    app = App(persist=False, hidden=False, auto_update=False, language="en")
    seen = {"mapped": False, "width": 0, "height": 0}

    def inspect():
        try:
            app.update_idletasks()
            app.update()
            seen["width"] = int(app.winfo_width())
            seen["height"] = int(app.winfo_height())
            seen["mapped"] = bool(app.winfo_ismapped())
        except tk.TclError:
            pass
        try:
            app.destroy()
        except tk.TclError:
            pass

    app.after(max(200, int(wait_ms)), inspect)
    app.mainloop()
    stream = getattr(sys, "stdout", None)
    if stream is not None:
        stream.write("UI %s %dx%d\n" % (
            "OK" if seen["mapped"] else "FAIL",
            seen["width"], seen["height"]))
        stream.flush()
    return 0 if seen["mapped"] and seen["width"] > 100 else 1


__all__ = ["smoke_ui"]
