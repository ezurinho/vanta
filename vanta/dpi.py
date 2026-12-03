"""Windows DPI: one awareness policy for the whole process.

Tk asks Windows for the display's DPI when its interpreter starts and keeps
that number for every window it ever makes, so a process made aware after
the root exists has already read 96: Windows then stretches the whole window
on a scaled desktop, and every hairline, card edge and letter comes out soft.
The call has to land before the first Tk window.

It is system-aware, not per-monitor, on purpose. Tk 8.6 has no per-monitor
layout, and a per-monitor process answers the *system* DPI to GetDeviceCaps
while Windows stops stretching its windows, so Tk would size its type for 96
on a 150% monitor and the text would come out small. System-aware makes Tk
read the real DPI and keeps its windows physical on the primary monitor.
"""
from __future__ import annotations

import ctypes

_SET = False


def _shcore(value: int) -> None:
    """The per-monitor-capable API (Windows 8.1 and 10)."""
    ctypes.windll.shcore.SetProcessDpiAwareness(value)


def _user32() -> None:
    """The legacy call, for a Windows without shcore."""
    ctypes.windll.user32.SetProcessDPIAware()


def aware() -> None:
    """Tell Windows the process can see the display's real DPI, once."""
    global _SET
    if _SET:
        return
    _SET = True
    try:
        _shcore(1)
        return
    except Exception:
        pass
    try:
        _user32()
    except Exception:
        pass
