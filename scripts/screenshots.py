"""Write the three README screenshots, with no window on the screen.

The app is built from the shipped settings, not this machine's profile: the
saved pin and playstyle are the capturer's, and a public image would say
"pinned by you" to a reader. It is then withdrawn, mapped at zero alpha,
made opaque and pushed behind the desktop in the same turn: the desktop
still composites it (so ``PrintWindow`` gets the whole page) but covers
it, and nothing on the monitor ever shows.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from vanta.core import resources  # noqa: E402
from vanta.ui import app as ui  # noqa: E402

WIDTH, HEIGHT = 1320, 860
PAGES = ("home", "dashboard", "brawlers")
HWND_BOTTOM = 1
GA_ROOT = 2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
PW_RENDERFULLCONTENT = 0x00000002


class BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def shipped_settings() -> dict:
    return dict(resources.SETTINGS_DEFAULTS)


def lower(app, user32, root: int) -> None:
    """Put the window behind the desktop, where it is not seen.

    ``winfo_id`` is Tk's client child, not the frame the screen stacks:
    the alpha change raises that frame, so the z order is set on the
    ancestor Windows actually stacks.
    """
    app.lower()
    user32.SetWindowPos(root, HWND_BOTTOM, 0, 0, 0, 0,
                        SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)


def pump(app, times: int = 4, pause: float = 0.0) -> None:
    """Drain Tk's loop, for the idle layout and the queued faces.

    The 109 roster faces are queued with ``after(8)``, six at a time, so a
    page needs about eighteen batches in the loop before every card has its
    photo instead of its letter.
    """
    for _ in range(times):
        app.update_idletasks()
        app.update()
        if pause:
            time.sleep(pause)


def capture(hwnd: int, user32, gdi32) -> bytes:
    window = user32.GetWindowDC(hwnd)
    memory = gdi32.CreateCompatibleDC(window)
    bitmap = gdi32.CreateCompatibleBitmap(window, WIDTH, HEIGHT)
    gdi32.SelectObject(memory, bitmap)
    printed = user32.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
    data = ctypes.create_string_buffer(WIDTH * HEIGHT * 4)
    info = BitmapInfoHeader()
    info.biSize = ctypes.sizeof(BitmapInfoHeader)
    info.biWidth = WIDTH
    info.biHeight = -HEIGHT
    info.biPlanes = 1
    info.biBitCount = 32
    gdi32.GetDIBits(memory, bitmap, 0, HEIGHT, data, ctypes.byref(info), 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(hwnd, window)
    if not printed:
        raise OSError("PrintWindow did not draw the window")
    return data.raw


def main() -> int:
    if sys.platform != "win32":
        print("the README screens are captured on Windows")
        return 1
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    ui.load_settings = shipped_settings
    app = ui.App(None, persist=False, hidden=True, language="en")
    app.overrideredirect(True)
    app.attributes("-alpha", 0.0)
    app.geometry("%dx%d+0+0" % (WIDTH, HEIGHT))
    app.deiconify()
    pump(app)
    hwnd = int(app.winfo_id())
    root = user32.GetAncestor(hwnd, GA_ROOT)
    # The alpha change raises the frame: lower it in the same turn, before
    # the loop can ever composite the opaque window on the screen.
    app.attributes("-alpha", 1.0)
    lower(app, user32, root)
    pump(app)
    docs = os.path.join(ROOT, "docs")
    for page in PAGES:
        app.show_page(page)
        pump(app)
        pump(app, 30, 0.01)
        lower(app, user32, root)
        raw = capture(hwnd, user32, gdi32)
        image = Image.frombuffer("RGB", (WIDTH, HEIGHT), raw, "raw", "BGRX",
                                 0, 1)
        path = os.path.join(docs, page + ".webp")
        image.save(path, "WEBP", quality=92, method=6)
        print("OK: %s" % path)
    app.destroy()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
