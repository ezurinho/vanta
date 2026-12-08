"""Write the three README screenshots, with no window on the screen.

The app is built from the shipped settings, not this machine's profile: the
saved pin and playstyle are the capturer's, and a public image would say
"pinned by you" to a reader. The capture runs on a private Windows desktop:
the app is mapped and painted there, ``BitBlt`` reads its window, and the
desktop is never switched to, so nothing reaches the monitor. At 100% the
three screens are 1320x860; a scaled display captures the size the app opens,
capped to the screen, so the image shows a window the app can show.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core import resources  # noqa: E402

WIDTH, HEIGHT = 1320, 860
PAGES = ("home", "dashboard", "queue", "brawlers", "playstyles",
         "profile", "settings", "updates")
GA_ROOT = 2
GENERIC_ALL = 0x10000000
STARTF_USESHOWWINDOW = 0x00000001
SW_HIDE = 0
CREATE_NO_WINDOW = 0x08000000
SRCCOPY = 0x00CC0020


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


def capture_size(scale: float, screen_width: int,
                 screen_height: int) -> tuple[int, int]:
    """The size the app opens at, capped to the screen it is on."""
    return (min(round(WIDTH * scale), screen_width - 80),
            min(round(HEIGHT * scale), screen_height - 120))


def capture(hwnd: int, user32, gdi32, width: int, height: int) -> bytes:
    window = user32.GetWindowDC(hwnd)
    memory = gdi32.CreateCompatibleDC(window)
    bitmap = gdi32.CreateCompatibleBitmap(window, width, height)
    gdi32.SelectObject(memory, bitmap)
    copied = gdi32.BitBlt(memory, 0, 0, width, height, window, 0, 0, SRCCOPY)
    data = ctypes.create_string_buffer(width * height * 4)
    info = BitmapInfoHeader()
    info.biSize = ctypes.sizeof(BitmapInfoHeader)
    info.biWidth = width
    info.biHeight = -height
    info.biPlanes = 1
    info.biBitCount = 32
    lines = gdi32.GetDIBits(memory, bitmap, 0, height, data,
                            ctypes.byref(info), 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(hwnd, window)
    if not copied:
        raise OSError("BitBlt did not copy the window")
    if lines != height:
        raise OSError("GetDIBits returned %d of %d lines" % (lines, height))
    return data.raw


def capture_pages() -> int:
    from PIL import Image

    from vanta.ui import app as ui
    from vanta.ui import theme

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    ui.load_settings = shipped_settings
    app = ui.App(None, persist=False, hidden=True, language="en")
    app.overrideredirect(True)
    scale = app.winfo_fpixels("1i") / 96.0
    width, height = capture_size(scale, app.winfo_screenwidth(),
                                 app.winfo_screenheight())
    app.geometry("%dx%d+0+0" % (width, height))
    app.deiconify()
    pump(app)
    hwnd = user32.GetAncestor(int(app.winfo_id()), GA_ROOT)
    pump(app, 4, 0.05)
    docs = os.path.join(ROOT, "docs")
    staged = []
    try:
        for page in PAGES:
            app.show_page(page)
            pump(app)
            pump(app, 30, 0.01)
            raw = capture(hwnd, user32, gdi32, width, height)
            image = Image.frombuffer("RGB", (width, height), raw, "raw",
                                     "BGRX", 0, 1)
            colors = image.resize((66, 43)).getcolors(66 * 43)
            if not colors or len(colors) < 8:
                raise OSError("the %s capture is blank" % page)
            rail = tuple(int(theme.RAIL[i:i + 2], 16) for i in (1, 3, 5))
            corner = image.getpixel((3, 3))
            if any(abs(a - b) > 2 for a, b in zip(corner, rail, strict=True)):
                raise OSError("the %s capture has no rail" % page)
            tmp = os.path.join(docs, ".tmp-%s.webp" % page)
            image.save(tmp, "WEBP", quality=92, method=6)
            staged.append((tmp, os.path.join(docs, page + ".webp")))
        for tmp, path in staged:
            os.replace(tmp, path)
            print("OK: %s" % path)
    finally:
        for tmp, _path in staged:
            if os.path.exists(tmp):
                os.remove(tmp)
        app.destroy()
    return 0


def on_private_desktop() -> int:
    user32 = ctypes.windll.user32
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    ]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    name = "VantaCapture%d" % os.getpid()
    desktop = user32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
    if not desktop:
        print("could not create the capture desktop (error %d)"
              % ctypes.get_last_error())
        return 1
    startup = subprocess.STARTUPINFO()
    startup.lpDesktop = name
    startup.dwFlags |= STARTF_USESHOWWINDOW
    startup.wShowWindow = SW_HIDE
    try:
        child = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--capture"],
            startupinfo=startup, creationflags=CREATE_NO_WINDOW,
            capture_output=True, text=True, timeout=180,
        )
    finally:
        user32.CloseDesktop(desktop)
    if child.stdout:
        print(child.stdout, end="")
    if child.returncode != 0 and child.stderr:
        print(child.stderr, end="", file=sys.stderr)
    return child.returncode


def main() -> int:
    if sys.platform != "win32":
        print("the README screens are captured on Windows")
        return 1
    if "--capture" in sys.argv:
        return capture_pages()
    return on_private_desktop()


if __name__ == "__main__":
    raise SystemExit(main())
