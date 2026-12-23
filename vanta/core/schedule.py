"""Farm hours: the night daemon only plays inside a chosen window.

brawlfarm schedules sessions through the day instead of playing around the
clock. VANTA's daemon starts at logon and keeps going; this lets the owner
keep it to the night hours. A window may wrap midnight (22-06). Off is empty
and means play at any hour.
"""
from __future__ import annotations

import time

WINDOWS = ("", "22-06", "23-07", "00-08", "01-09")
DEFAULT_HOURS = ""


def normalise_hours(value):
    """Return a supported window ("22-06"), or off (""). Never raise."""
    text = str(value or "").strip().lower().replace(" ", "")
    if text in ("", "off", "none", "0"):
        return ""
    if "-" not in text:
        return ""
    start, _, end = text.partition("-")
    start = start.split(":", 1)[0]
    end = end.split(":", 1)[0]
    try:
        start_h, end_h = int(start), int(end)
    except ValueError:
        return ""
    if not (0 <= start_h <= 23 and 0 <= end_h <= 23) or start_h == end_h:
        return ""
    return "%02d-%02d" % (start_h, end_h)


def next_hours(value):
    """The next window in the one-button cycle: off, 22-06, 23-07, 00-08, 01-09, off."""
    current = normalise_hours(value)
    if current not in WINDOWS:
        current = ""
    index = WINDOWS.index(current)
    return WINDOWS[(index + 1) % len(WINDOWS)]


def parse_hours(value):
    """(start_hour, end_hour) for a window, or None when off."""
    text = normalise_hours(value)
    if not text:
        return None
    start, _, end = text.partition("-")
    return int(start), int(end)


def in_window(now, hours):
    """True when local time `now` is inside the window; off is always."""
    window = parse_hours(hours)
    if window is None:
        return True
    start, end = window
    hour = time.localtime(now).tm_hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def _at_hour(now, hour):
    local = time.localtime(now)
    return time.mktime((local.tm_year, local.tm_mon, local.tm_mday,
                        int(hour), 0, 0, 0, 0, -1))


def next_start(now, hours):
    """Epoch seconds of the next window start, or None when off or inside."""
    window = parse_hours(hours)
    if window is None or in_window(now, hours):
        return None
    start, _end = window
    candidate = _at_hour(now, start)
    if candidate <= now:
        candidate += 86400
    return candidate


def window_end(now, hours):
    """Epoch seconds of the current window's end, or None when off."""
    window = parse_hours(hours)
    if window is None:
        return None
    _start, end = window
    candidate = _at_hour(now, end)
    if candidate <= now:
        candidate += 86400
    return candidate


def seconds_left(now, hours):
    """Seconds until the current window ends; zero when off or outside."""
    if not in_window(now, hours):
        return 0.0
    end = window_end(now, hours)
    return max(0.0, float(end) - float(now)) if end is not None else 0.0
