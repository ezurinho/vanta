"""Keep MuMu's player window off-screen, unfocused and out of the taskbar.

The owner must never see MuMu.  The guard installs a WinEvent hook before the
launch, then scans once a second for new ``MuMuNxDevice.exe`` windows.  A
window is moved to -30000,-30000 and marked ``WS_EX_NOACTIVATE``.  It is shown
with ``SW_SHOWNOACTIVATE`` instead of hidden: MuMu stops rendering a hidden
guest, and a paused match never ends.

Run this before ``MuMuManager control --vmindex 0 launch``.  It runs until it
is killed and writes one line per window it moves.

    pythonw scripts/mumu_guard.py --log logs/mumu-guard.log
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

OFF = -30000
EVENT_CREATE = 0x8000
EVENT_SHOW = 0x8002
OUT_OF_CONTEXT = 0x0000
NOACTIVATE = 0x0010
NOSIZE = 0x0001
NOZORDER = 0x0004
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
QUERY = 0x1000
IMAGE = "mumunxdevice.exe"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
user32.SetWinEventHook.restype = wintypes.HANDLE
user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD,
                                   wintypes.HMODULE, ctypes.c_void_p,
                                   wintypes.DWORD, wintypes.DWORD,
                                   wintypes.DWORD]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                wintypes.UINT]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                             ctypes.POINTER(wintypes.DWORD)]
user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
user32.GetWindowLongPtrW.restype = ctypes.c_longlong
user32.SetWindowLongPtrW.restype = ctypes.c_longlong
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int,
                                     ctypes.c_longlong]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

seen: set[int] = set()
lock = threading.Lock()
log_path = ""


def log(message: str) -> None:
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), message)
    print(line, flush=True)
    if log_path:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass


def image_of(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    handle = kernel32.OpenProcess(QUERY, False, pid.value)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf,
                                               ctypes.byref(size)):
            return buf.value
    finally:
        kernel32.CloseHandle(handle)
    return ""


def move(hwnd, why: str) -> None:
    if not user32.IsWindow(hwnd):
        return
    if os.path.basename(image_of(hwnd)).lower() != IMAGE:
        return
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE,
                             style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    user32.SetWindowPos(hwnd, None, OFF, OFF, 0, 0,
                        NOACTIVATE | NOSIZE | NOZORDER)
    # 4 = SW_SHOWNOACTIVATE: mapped, never foreground, never in the taskbar.
    user32.ShowWindow(hwnd, 4)
    with lock:
        first = hwnd not in seen
        seen.add(hwnd)
    if first:
        log("moved %s hwnd=%d" % (why, int(hwnd)))


def callback(_hook, event, hwnd, _id, _thread, _ms):
    move(hwnd, "event:%x" % event)


CALLBACK = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD,
                              wintypes.HWND, wintypes.LONG, wintypes.LONG,
                              wintypes.DWORD, wintypes.DWORD)(callback)


def hook_loop(hook) -> None:
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def scan() -> None:
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        move(hwnd, "scan")
        return True

    user32.EnumWindows(each, 0)


def main(argv=None) -> int:
    global log_path
    parser = argparse.ArgumentParser(prog="mumu_guard")
    parser.add_argument("--log", default=os.path.join("logs", "mumu-guard.log"))
    args = parser.parse_args(argv)
    log_path = args.log
    hook = user32.SetWinEventHook(EVENT_CREATE, EVENT_SHOW, None, CALLBACK,
                                  0, 0, OUT_OF_CONTEXT)
    if not hook:
        log("hook failed")
        return 1
    threading.Thread(target=hook_loop, args=(hook,), daemon=True).start()
    scan()
    log("guard armed")
    while True:
        time.sleep(1.0)
        scan()


if __name__ == "__main__":
    sys.exit(main())
