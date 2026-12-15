"""Write the 1920x1080 and 1366x768 renders of the Home page into docs/renders.

The app runs on a private Windows desktop: the window is mapped and painted
there, the frame is read back with BitBlt, and the desktop is never switched
to, so nothing reaches the monitor and no console stays open. Each size gets
a fresh window so PrintWindow/BitBlt never leaves the previous layout in the
bitmap.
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

SIZES = ((1920, 1080), (1366, 768))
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


def pump(app, times: int = 6, pause: float = 0.0) -> None:
    for _ in range(times):
        app.update_idletasks()
        app.update()
        if pause:
            time.sleep(pause)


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

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    rgb = "--rgb" in sys.argv
    prefix = "vanta-rgb" if rgb else "vanta"

    def chosen_settings():
        data = shipped_settings()
        if rgb:
            data["theme"] = "rgb"
        return data

    ui.load_settings = chosen_settings
    out_dir = os.path.join(ROOT, "docs", "renders")
    os.makedirs(out_dir, exist_ok=True)
    for width, height in SIZES:
        app = ui.App(None, persist=False, hidden=True, language="en")
        try:
            app.overrideredirect(True)
            app.attributes("-alpha", 0.0)
            app.minsize(1, 1)
            app.geometry("%dx%d+0+0" % (width, height))
            app.deiconify()
            pump(app)
            hwnd = user32.GetAncestor(int(app.winfo_id()), GA_ROOT)
            app.show_page("home")
            pump(app, 30, 0.01)
            got_w, got_h = app.winfo_width(), app.winfo_height()
            if abs(got_w - width) > 2 or abs(got_h - height) > 2:
                raise OSError("window took %dx%d instead of %dx%d" % (got_w, got_h, width, height))
            raw = capture(hwnd, user32, gdi32, width, height)
            image = Image.frombuffer("RGB", (width, height), raw, "raw", "BGRX", 0, 1)
            colors = image.resize((66, 43)).getcolors(66 * 43)
            if not colors or len(colors) < 8:
                raise OSError("the %dx%d capture is blank" % (width, height))
            path = os.path.join(out_dir, "%s-%dx%d.png" % (prefix, width, height))
            image.save(path)
            print("OK: %s" % path)
        finally:
            app.destroy()
    return 0


def on_private_desktop(extra=()) -> int:
    user32 = ctypes.windll.user32
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    ]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    name = "VantaRender%d" % os.getpid()
    desktop = user32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
    if not desktop:
        print("could not create the render desktop (error %d)" % ctypes.get_last_error())
        return 1
    startup = subprocess.STARTUPINFO()
    startup.lpDesktop = name
    startup.dwFlags |= STARTF_USESHOWWINDOW
    startup.wShowWindow = SW_HIDE
    try:
        child = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--capture", *extra],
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
        print("the renders are captured on Windows")
        return 1
    if "--capture" in sys.argv:
        return capture_pages()
    code = on_private_desktop()
    if code == 0:
        code = on_private_desktop(("--rgb",))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
