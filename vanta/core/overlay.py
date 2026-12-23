"""The farm overlay: one quiet card over the game, and its renderer.

The window is a native Windows layered window, not a normal Tk panel:

* `WS_EX_TRANSPARENT` makes it click-through, so a tap reaches Brawl Stars;
* `WS_EX_NOACTIVATE` keeps it out of the taskbar and out of the focus chain;
* it is shown only while the emulator is the foreground window;
* the pixels are rendered by Pillow, so the corners and type are antialiased.

The card reads `logs/farm-stats.json`, which `FarmSession` writes.  Rendering
the same card with `--out` never opens a window, which is how the shipped
preview and the UI tests use it.
"""
from __future__ import annotations

import argparse
import ctypes
import functools
import json
import os
import sys
import time

CARD_W = 420
CARD_H = 404
MARGIN = 18
CANVAS_W = CARD_W + MARGIN * 2
CANVAS_H = CARD_H + MARGIN * 2
TARGET = 1000

TEXT = (247, 243, 238, 255)
LABEL = (185, 178, 193, 255)
DIM = (145, 138, 155, 255)
LIME = (205, 255, 125, 255)
AMBER = (242, 193, 78, 255)
GOLD = (240, 196, 90, 255)
RED = (242, 122, 122, 255)
PURPLE = (195, 155, 255, 255)
WHITE = (255, 255, 255, 255)

# The fill stays translucent, but the small furniture is opaque: drawing an
# alpha colour on the RGBA surface replaces the pixel instead of compositing
# it, which would punch a hole through to the game behind the card.
CARD = (36, 20, 38, 232)
CARD_EDGE = (78, 63, 86, 255)
TRACK = (72, 59, 78, 255)


def _font_file(*names: str) -> str | None:
    folder = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for name in names:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return path
    return None


@functools.lru_cache(maxsize=24)
def _load_font(size: int, *, display: bool = False, label: bool = False):
    """One font owner: Bahnschrift for numbers, Segoe UI for labels."""
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    path = _font_file("bahnschrift.ttf") if display else _font_file(
        "segoeui.ttf", "segoeuib.ttf")
    if path is None:
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()
    font = ImageFont.truetype(path, size)
    if display:
        try:
            font.set_variation_by_name("Bold Condensed")
        except (AttributeError, OSError, ValueError):
            pass
    elif label:
        try:
            font.set_variation_by_name("Regular")
        except (AttributeError, OSError, ValueError):
            pass
    return font


def fmt_int(value) -> str:
    if value is None:
        return "—"
    try:
        return "{:,}".format(int(value))
    except (TypeError, ValueError):
        return "—"


def fmt_signed(value) -> str:
    if value is None:
        return "—"
    try:
        number = int(value)
    except (TypeError, ValueError):
        return "—"
    return "{:+,}".format(number) if number else "0"


def fmt_elapsed(seconds) -> str:
    try:
        total = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        total = 0
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return "%d:%02d:%02d" % (hours, minutes, secs)


def _status(stats: dict) -> tuple[str, tuple]:
    status = str(stats.get("status") or "stopped").lower()
    if status == "playing":
        return "Playing", LIME
    if status == "paused":
        return "Paused", AMBER
    return "Stopped", DIM


def _stat_value(stats: dict, key: str, default=0):
    value = stats.get(key, default)
    return default if value is None else value


def stat_rows(stats: dict) -> list[tuple]:
    """The card's rows, text first: tests and the renderer read the same list.

    The brawler row is a trophy count only when the grid gave one.  Mastery is
    a different scale from a different screen; it never fills the trophy
    labels, and a missing trophy count never becomes a zero.
    """
    stats = stats or {}
    wins = _stat_value(stats, "wins", 0)
    losses = _stat_value(stats, "losses", 0)
    decided = wins + losses
    rate = stats.get("win_rate")
    if rate is None:
        rate = round(100.0 * wins / decided) if decided else 0
    trophies = stats.get("trophies")
    kills = stats.get("kills")
    damage = stats.get("damage")
    mastery = stats.get("mastery")
    mastery_start = stats.get("mastery_start")
    brawler_trophies = stats.get("brawler_trophies")
    if brawler_trophies is not None:
        brawler_row = ("trophy", "Brawler Trophies",
                       fmt_int(brawler_trophies), AMBER,
                       None, "", "", TEXT)
    else:
        brawler_row = ("trophy", "Starting Mastery", fmt_int(mastery_start),
                       TEXT, "trophy", "Mastery", fmt_int(mastery),
                       AMBER if mastery is not None else DIM)
    return [
        ("medal", "Wins", fmt_int(wins), TEXT,
         "x", "Losses", fmt_int(losses), TEXT),
        ("percent", "Win Rate %", ("%d%%" % rate) if decided else "—", TEXT,
         "trophy", "Trophies This Session", fmt_signed(trophies),
         AMBER if (trophies or 0) > 0 else (RED if (trophies or 0) < 0 else TEXT)),
        ("skull", "Kills", fmt_int(kills), TEXT,
         "bomb", "Damage",
         fmt_int(damage), TEXT),
        brawler_row,
        ("clock", "Time", fmt_elapsed(stats.get("elapsed")), TEXT,
         None, "", "", TEXT),
    ]


def _draw_icon(draw, name: str, x: float, y: float, size: float, color):
    """A small vector mark; no emoji and no font dependency."""
    cx, cy = x + size / 2.0, y + size / 2.0
    r = size * 0.30
    w = max(1.4, size * 0.075)
    if name == "medal":
        draw.ellipse((cx - r, cy - r - size * 0.12, cx + r, cy + r - size * 0.12),
                     outline=color, width=int(round(w)))
        draw.line((cx - r * 0.65, cy + r * 0.55, cx - r * 1.35, cy + r * 1.45),
                  fill=color, width=int(round(w)))
        draw.line((cx + r * 0.65, cy + r * 0.55, cx + r * 1.35, cy + r * 1.45),
                  fill=color, width=int(round(w)))
        draw.ellipse((cx - w, cy - w, cx + w, cy + w), fill=color)
    elif name == "x":
        draw.line((cx - r * 1.15, cy - r * 1.15, cx + r * 1.15, cy + r * 1.15),
                  fill=color, width=int(round(w * 1.3)))
        draw.line((cx + r * 1.15, cy - r * 1.15, cx - r * 1.15, cy + r * 1.15),
                  fill=color, width=int(round(w * 1.3)))
    elif name == "percent":
        rr = size * 0.16
        draw.ellipse((cx - r * 1.15 - rr, cy - r * 1.1 - rr,
                      cx - r * 1.15 + rr, cy - r * 1.1 + rr),
                     outline=color, width=int(round(w)))
        draw.ellipse((cx + r * 1.15 - rr, cy + r * 0.65 - rr,
                      cx + r * 1.15 + rr, cy + r * 0.65 + rr),
                     outline=color, width=int(round(w)))
        draw.line((cx + r * 0.85, cy - r * 1.2, cx - r * 0.85, cy + r * 1.2),
                  fill=color, width=int(round(w)))
    elif name == "trophy":
        draw.rounded_rectangle((cx - r * 0.85, cy - r * 1.1,
                                cx + r * 0.85, cy + r * 0.65),
                               radius=size * 0.10, outline=color,
                               width=int(round(w)))
        draw.arc((cx - r * 1.55, cy - r * 0.95, cx - r * 0.45, cy + r * 0.25),
                 90, 270, fill=color, width=int(round(w)))
        draw.arc((cx + r * 0.45, cy - r * 0.95, cx + r * 1.55, cy + r * 0.25),
                 270, 90, fill=color, width=int(round(w)))
        draw.line((cx, cy + r * 0.65, cx, cy + r * 1.15),
                  fill=color, width=int(round(w)))
        draw.line((cx - r * 0.65, cy + r * 1.35, cx + r * 0.65, cy + r * 1.35),
                  fill=color, width=int(round(w * 1.1)))
    elif name == "skull":
        draw.ellipse((cx - r * 1.05, cy - r * 1.2, cx + r * 1.05, cy + r * 0.72),
                     fill=color)
        draw.rounded_rectangle((cx - r * 0.55, cy + r * 0.35,
                                cx + r * 0.55, cy + r * 1.05),
                               radius=size * 0.08, fill=color)
        eye = max(1.2, size * 0.10)
        draw.ellipse((cx - r * 0.62 - eye, cy - r * 0.40 - eye,
                      cx - r * 0.62 + eye, cy - r * 0.40 + eye),
                     fill=CARD)
        draw.ellipse((cx + r * 0.62 - eye, cy - r * 0.40 - eye,
                      cx + r * 0.62 + eye, cy - r * 0.40 + eye),
                     fill=CARD)
    elif name == "bomb":
        # Filled body, short fuse, spark: readable at 18 px, unlike a thin
        # outline that reads as a gender glyph.
        draw.ellipse((cx - r * 1.02, cy - r * 0.28, cx + r * 0.86, cy + r * 1.28),
                     fill=color)
        draw.rounded_rectangle((cx - r * 0.24, cy - r * 0.62,
                                cx + r * 0.18, cy - r * 0.22),
                               radius=size * 0.04, fill=color)
        draw.line((cx + r * 0.02, cy - r * 0.44, cx + r * 0.42, cy - r * 0.98),
                  fill=color, width=int(round(w * 1.1)))
        draw.ellipse((cx + r * 0.42 - w, cy - r * 1.05 - w,
                      cx + r * 0.42 + w, cy - r * 1.05 + w), fill=color)
    elif name == "clock":
        draw.ellipse((cx - r * 1.12, cy - r * 1.12, cx + r * 1.12, cy + r * 1.12),
                     outline=color, width=int(round(w)))
        draw.line((cx, cy, cx, cy - r * 0.65), fill=color,
                  width=int(round(w)))
        draw.line((cx, cy, cx + r * 0.62, cy + r * 0.32), fill=color,
                  width=int(round(w)))
    elif name == "menu":
        for offset in (-0.55, 0.0, 0.55):
            draw.line((x, cy + size * offset, x + size, cy + size * offset),
                      fill=color, width=int(round(max(1.5, size * 0.10))))


def render_surface(stats: dict, scale: int = 2) -> "object":
    """Render the card and its shadow at `scale` times the design size."""
    from PIL import Image, ImageDraw, ImageFilter

    stats = stats or {}
    s = max(1, int(scale))
    width, height = CANVAS_W * s, CANVAS_H * s
    surface = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    # The shadow is a separate blurred shape, so the card edge stays crisp.
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (MARGIN * s, (MARGIN + 6) * s,
         (MARGIN + CARD_W) * s, (MARGIN + CARD_H + 6) * s),
        radius=26 * s, fill=(0, 0, 0, 118))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=12 * s))
    surface = Image.alpha_composite(surface, shadow)

    draw = ImageDraw.Draw(surface)
    card = (MARGIN * s, MARGIN * s,
            (MARGIN + CARD_W) * s, (MARGIN + CARD_H) * s)
    draw.rounded_rectangle(card, radius=26 * s, fill=CARD,
                           outline=CARD_EDGE, width=max(1, s))
    # One very quiet top edge; it reads as a pane of glass without a glow.
    draw.line((MARGIN * s + 22 * s, (MARGIN + 1) * s,
               (MARGIN + CARD_W - 22) * s, (MARGIN + 1) * s),
              fill=(80, 66, 88, 255), width=max(1, s))

    ox, oy = MARGIN, MARGIN
    title_font = _load_font(23 * s, display=True)
    label_font = _load_font(int(9.5 * s), label=True)
    value_font = _load_font(24 * s, display=True)
    status_font = _load_font(11 * s, label=True)
    coverage_font = _load_font(int(8.5 * s), label=True)
    small_font = _load_font(11 * s, label=True)
    if title_font is None or label_font is None or value_font is None:
        return surface

    draw.text(((ox + 20) * s, (oy + 18) * s), "Auto Farm Stats",
              font=title_font, fill=TEXT, anchor="lt")
    _draw_icon(draw, "menu", (ox + CARD_W - 34) * s, (oy + 23) * s,
               13 * s, (232, 226, 235, 230))
    status_text, status_color = _status(stats)
    draw.text(((ox + 20) * s, (oy + 50) * s), status_text,
              font=status_font, fill=status_color, anchor="lt")

    # A total is only a total when every match in it was read.  Partial
    # sessions say so in one quiet line instead of hiding the gap.
    matches = int(stats.get("matches") or 0)
    decided = int(stats.get("decided") or 0)
    combat_reads = stats.get("combat_reads")
    cup_reads = stats.get("cup_reads")
    coverage = ""
    if matches:
        pieces = ["%d %s" % (matches,
                             "match" if matches == 1 else "matches")]
        if decided < matches:
            pieces.append("%d %s" % (decided,
                                     "result" if decided == 1 else "results"))
        if combat_reads is not None and int(combat_reads) < matches:
            pieces.append("%d combat" % int(combat_reads))
        if cup_reads is not None and int(cup_reads) < matches:
            cups = int(cup_reads)
            pieces.append("%d %s" % (cups, "cup" if cups == 1 else "cups"))
        coverage = " · ".join(pieces)
    if coverage and coverage_font is not None:
        draw.text(((ox + CARD_W - 20) * s, (oy + 50) * s), coverage,
                  font=coverage_font, fill=DIM, anchor="rt")

    rows = stat_rows(stats)
    mastery = stats.get("mastery")
    brawler_trophies = stats.get("brawler_trophies")
    brawler = str(stats.get("brawler") or "Brawler")
    target = int(stats.get("mastery_target") or TARGET)

    top = oy + 74
    row_h = 49
    col_x = (ox + 20, ox + 214)
    for index, row in enumerate(rows):
        y = top + index * row_h
        for column in (0, 1):
            base = column * 4
            icon, label, value, color = row[base:base + 4]
            if icon is None:
                continue
            x = col_x[column]
            _draw_icon(draw, icon, x * s, (y + 5) * s, 18 * s,
                       (PURPLE if icon == "percent" else
                        RED if icon == "x" else
                        GOLD if icon in ("medal", "trophy") else
                        (242, 140, 140, 255) if icon == "skull" else
                        (185, 151, 255, 255) if icon == "bomb" else
                        (201, 195, 210, 255)))
            draw.text(((x + 27) * s, y * s), label, font=label_font,
                      fill=LABEL, anchor="lt")
            draw.text(((x + 27) * s, (y + 13) * s), value, font=value_font,
                      fill=color, anchor="lt")

    # The last line names the brawler and its own number.  The track is the
    # mastery scale; a trophy count has no 1,000-point target, so it is not
    # drawn over that bar.
    bar_top = oy + CARD_H - 30
    bar_x = ox + 20
    bar_w = CARD_W - 40
    if brawler_trophies is not None:
        # The trophy count is not a mastery bar; draw the name and the number
        # without a track that would imply progress toward 1,000.
        bar_text = "%s · %s trophies" % (brawler, fmt_int(brawler_trophies))
        fill = None
    elif mastery is None:
        bar_text = "%s · mastery not read" % brawler
        fill = 0.0
    else:
        bar_text = "%s · %d / %d" % (brawler, int(mastery), target)
        fill = max(0.0, min(1.0, float(mastery) / max(1, target)))
    draw.text((bar_x * s, (bar_top - 17) * s), bar_text,
              font=small_font, fill=TEXT, anchor="lt")
    if fill is not None:
        draw.rounded_rectangle((bar_x * s, bar_top * s,
                                (bar_x + bar_w) * s, (bar_top + 4) * s),
                               radius=2 * s, fill=TRACK)
        if fill > 0:
            draw.rounded_rectangle((bar_x * s, bar_top * s,
                                    (bar_x + max(3, int(bar_w * fill))) * s,
                                    (bar_top + 4) * s),
                                   radius=2 * s, fill=AMBER)
    return surface


def render(stats: dict, scale: int = 3):
    """The design at `scale` times, downsampled to one clean 1x image."""
    from PIL import Image

    big = render_surface(stats, scale)
    return big.resize((CANVAS_W, CANVAS_H), Image.LANCZOS)


def render_preview(stats: dict, background: str | None = None,
                   x: int = 20, y: int = 20):
    """The card over a real frame, or on a transparent sheet."""
    from PIL import Image

    card = render(stats, 3)
    if not background:
        return card
    with Image.open(background) as source:
        frame = source.convert("RGBA")
    # Keep the soft shadow in the preview: paste the whole rendered surface,
    # with the card's top-left at (x, y).
    frame.alpha_composite(card, (x - MARGIN, y - MARGIN))
    return frame


def load_stats(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def stats_from_ledger(root: str) -> dict:
    """A read-only preview from the rows; no live read is invented."""
    from .farm import MatchLedger
    from .farmstats import FarmSession

    ledger = MatchLedger(root)
    elapsed = sum(float(row.seconds or 0.0) for row in ledger.rows)
    session = FarmSession(root, ledger, started=0.0, start_rows=0)
    data = session.snapshot(elapsed)
    data["source"] = "vanta-farm-preview"
    data["status"] = "stopped"
    return data


# -------------------------------------------------------------------- win32

def _win32():
    if os.name != "nt":
        return None
    return ctypes.windll.user32


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Size(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _Blend(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte),
                ("AlphaFormat", ctypes.c_byte)]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long), ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("bmiHeader", _BitmapInfoHeader),
                ("bmiColors", ctypes.c_uint32 * 3)]


def _game_window(own: int = 0) -> tuple[int, tuple[int, int, int, int]] | None:
    """The emulator's client area, found with the same rules as the farm.

    The farm already knows how to tell MuMu from a browser tab with a
    promising title: title plus the executable behind it.  Reusing that rule
    keeps the overlay off every other program on the desktop.
    """
    try:
        from .live import find_window_region

        region = find_window_region()
    except Exception:
        region = None
    if not region or int(region.get("hwnd") or 0) == int(own or 0):
        return None
    left, top = int(region["left"]), int(region["top"])
    return (int(region["hwnd"]),
            (left, top, left + int(region["width"]),
             top + int(region["height"])))


def _parent_alive(pid: int) -> bool:
    if pid <= 0:
        return True
    try:
        import psutil
        return psutil.pid_exists(pid)
    except Exception:
        return True


def _foreground_is(hwnd: int) -> bool:
    user32 = _win32()
    if user32 is None:
        return True
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetAncestor.restype = ctypes.c_void_p
    user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    fg = int(user32.GetForegroundWindow() or 0)
    if fg == hwnd:
        return True
    # Tk's wrapper can own the visible window; compare roots too.
    try:
        return int(user32.GetAncestor(fg, 2)) == int(user32.GetAncestor(hwnd, 2))
    except Exception:
        return False


class LayeredOverlay:
    """A click-through, no-activate card drawn with per-pixel alpha."""

    def __init__(self, stats_path: str, *, parent_pid: int = 0,
                 x: int | None = None, y: int | None = None,
                 always: bool = False, seconds: float = 0.0):
        self.stats_path = stats_path
        self.parent_pid = int(parent_pid or 0)
        self.fixed_x = x
        self.fixed_y = y
        self.always = always
        self.seconds = max(0.0, float(seconds))
        self._deadline = (time.monotonic() + self.seconds
                          if self.seconds else 0.0)
        self.root = None
        self.hwnd = 0
        self.visible = False
        self._last_stats = None
        self._last_game = None
        self._log_path = os.path.join(os.path.dirname(stats_path), "overlay.log")

    def _log(self, message: str) -> None:
        try:
            os.makedirs(os.path.dirname(self._log_path), exist_ok=True)
            with open(self._log_path, "a", encoding="utf-8") as handle:
                handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                          message))
        except OSError:
            pass

    def _style(self) -> None:
        user32 = _win32()
        if user32 is None:
            raise RuntimeError("the overlay is Windows-only")
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetParent.argtypes = [ctypes.c_void_p]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                             ctypes.c_ssize_t]
        root_id = int(self.root.winfo_id())
        self.hwnd = int(user32.GetParent(root_id) or root_id)
        ex = int(user32.GetWindowLongPtrW(self.hwnd, -20))
        ex |= 0x00080000 | 0x00000020 | 0x08000000 | 0x00000080
        user32.SetWindowLongPtrW(self.hwnd, -20, ex)
        self.root.withdraw()

    def _show(self) -> None:
        user32 = _win32()
        if user32 is None:
            return
        user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        user32.ShowWindow(self.hwnd, 4)       # SW_SHOWNOACTIVATE
        self.visible = True

    def _hide(self) -> None:
        user32 = _win32()
        if user32 is not None and self.hwnd:
            user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.ShowWindow(self.hwnd, 0)
        self.visible = False

    def _place(self, x: int, y: int) -> None:
        user32 = _win32()
        if user32 is None or not self.hwnd:
            return
        user32.SetWindowPos.restype = ctypes.c_bool
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
        user32.SetWindowPos(self.hwnd, ctypes.c_void_p(-1), x, y,
                            CANVAS_W, CANVAS_H,
                            0x0010 | 0x0040)   # NOACTIVATE | SHOWWINDOW
        self._show()

    def _present(self, image) -> None:
        """Copy RGBA pixels into a DIB and hand them to the layered window."""
        user32 = _win32()
        gdi = ctypes.windll.gdi32
        if user32 is None:
            return
        user32.GetDC.restype = ctypes.c_void_p
        user32.GetDC.argtypes = [ctypes.c_void_p]
        user32.UpdateLayeredWindow.restype = ctypes.c_bool
        user32.UpdateLayeredWindow.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_Point),
            ctypes.POINTER(_Size), ctypes.c_void_p, ctypes.POINTER(_Point),
            ctypes.c_uint32, ctypes.POINTER(_Blend), ctypes.c_uint32]
        gdi.CreateCompatibleDC.restype = ctypes.c_void_p
        gdi.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
        gdi.CreateDIBSection.restype = ctypes.c_void_p
        gdi.CreateDIBSection.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_BitmapInfo), ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint32]
        gdi.SelectObject.restype = ctypes.c_void_p
        gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi.DeleteObject.argtypes = [ctypes.c_void_p]
        gdi.DeleteDC.argtypes = [ctypes.c_void_p]
        user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        width, height = image.size
        # Layered windows want premultiplied BGRA.
        rgba = image.tobytes()
        buf = bytearray(len(rgba))
        for index in range(0, len(rgba), 4):
            alpha = rgba[index + 3]
            if alpha == 255:
                buf[index] = rgba[index + 2]
                buf[index + 1] = rgba[index + 1]
                buf[index + 2] = rgba[index]
                buf[index + 3] = 255
            elif alpha == 0:
                continue
            else:
                buf[index] = (rgba[index + 2] * alpha) // 255
                buf[index + 1] = (rgba[index + 1] * alpha) // 255
                buf[index + 2] = (rgba[index] * alpha) // 255
                buf[index + 3] = alpha

        screen = user32.GetDC(0)
        memory = gdi.CreateCompatibleDC(screen)
        info = _BitmapInfo()
        info.bmiHeader.biSize = ctypes.sizeof(_BitmapInfoHeader)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0
        bits = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(memory, ctypes.byref(info), 0,
                                      ctypes.byref(bits), None, 0)
        if not bitmap:
            gdi.DeleteDC(memory)
            user32.ReleaseDC(0, screen)
            return
        ctypes.memmove(bits, bytes(buf), len(buf))
        old = gdi.SelectObject(memory, bitmap)
        pt_src = _Point(0, 0)
        size = _Size(width, height)
        blend = _Blend(0, 0, 255, 1)
        # A NULL destination keeps the position SetWindowPos chose.  Passing
        # (0, 0) here would snap the card to the top-left of the desktop on
        # every update, including the hidden startup render.
        ok = user32.UpdateLayeredWindow(
            self.hwnd, screen, None, ctypes.byref(size),
            memory, ctypes.byref(pt_src), 0, ctypes.byref(blend), 2)
        if not ok:
            self._log("UpdateLayeredWindow failed: %s"
                      % ctypes.get_last_error())
        gdi.SelectObject(memory, old)
        gdi.DeleteObject(bitmap)
        gdi.DeleteDC(memory)
        user32.ReleaseDC(0, screen)

    def _tick(self) -> None:
        if not _parent_alive(self.parent_pid):
            self.root.quit()
            return
        if self._deadline and time.monotonic() >= self._deadline:
            self.root.quit()
            return
        game = _game_window(self.hwnd)
        self._last_game = game
        if game is not None:
            hwnd, (left, top, right, bottom) = game
            active = _foreground_is(hwnd)
            if self.fixed_x is not None and self.fixed_y is not None:
                x, y = self.fixed_x, self.fixed_y
            else:
                x, y = left + 22, top + 22
            if (bottom - top) < 400 or (right - left) < 400:
                x, y = 22, 40
            if active or self.always:
                self._place(x, y)
            else:
                self._hide()
        elif self.always:
            self._place(self.fixed_x or 22, self.fixed_y or 40)
        else:
            self._hide()

        stats = load_stats(self.stats_path)
        if stats != self._last_stats:
            self._last_stats = stats
            try:
                self._present(render(stats, 2))
            except Exception as error:
                self._log("render: %s" % (str(error) or type(error).__name__))
        self.root.after(500, self._tick)

    def run(self) -> int:
        try:
            from .dpi import aware as dpi_aware

            dpi_aware()
        except Exception:
            pass
        try:
            import tkinter as tk
        except ImportError:
            self._log("tkinter is unavailable")
            return 2
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("VANTA farm overlay")
        self.root.overrideredirect(True)
        self.root.geometry("%dx%d+%d+%d" % (CANVAS_W, CANVAS_H, -10000, -10000))
        self.root.update_idletasks()
        try:
            self._style()
        except Exception as error:
            self._log("window: %s" % (str(error) or type(error).__name__))
            self.root.destroy()
            return 2
        stats = load_stats(self.stats_path)
        self._last_stats = stats
        self._present(render(stats, 2))
        self.root.after(200, self._tick)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            try:
                self.root.destroy()
            except Exception:
                pass
        return 0


def overlay_command(root: str, *, parent_pid: int = 0,
                    frozen: bool | None = None,
                    executable: str | None = None) -> list[str]:
    """The command that starts the overlay card beside a live farm.

    A frozen exe runs its own entry with `--overlay-run`; a checkout runs
    the module with `-m vanta.overlay`.
    """
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    exe = executable or sys.executable
    if frozen:
        command = [exe, "--overlay-run"]
    else:
        command = [exe, "-m", "vanta.overlay"]
    stats = os.path.join(root, "logs", "farm-stats.json")
    return command + ["--root", root, "--stats", stats,
                      "--parent-pid", str(int(parent_pid or 0))]


def spawn_overlay(root: str, *, parent_pid: int = 0) -> object | None:
    """Start the overlay beside a live farm; never in a test or a shadow run."""
    if os.environ.get("VANTA_OVERLAY", "").strip().lower() in (
            "0", "false", "no", "off"):
        return None
    if os.name != "nt":
        return None
    import subprocess

    command = overlay_command(root, parent_pid=parent_pid)
    kwargs = {"cwd": root, "stdin": subprocess.DEVNULL,
              "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True}
    if os.name == "nt":
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
        startup.wShowWindow = 0
        kwargs["startupinfo"] = startup
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        return subprocess.Popen(command, **kwargs)
    except OSError:
        return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="vanta.overlay")
    parser.add_argument("--root", default=".")
    parser.add_argument("--stats", default=None)
    parser.add_argument("--out", default=None,
                        help="render a PNG and exit; opens no window")
    parser.add_argument("--background", default=None,
                        help="a real frame for the preview")
    parser.add_argument("--x", type=int, default=None,
                        help="preview/card x position")
    parser.add_argument("--y", type=int, default=None,
                        help="preview/card y position")
    parser.add_argument("--parent-pid", type=int, default=0)
    parser.add_argument("--always", action="store_true",
                        help="show even when the emulator is not foreground")
    parser.add_argument("--seconds", type=float, default=0.0,
                        help="exit after this many seconds (0: keep running)")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    stats_path = args.stats or os.path.join(root, "logs", "farm-stats.json")
    if args.out:
        try:
            from PIL import Image  # noqa: F401 - the render path needs Pillow
        except ImportError:
            print("Pillow is required to render the overlay")
            return 2
        stats = load_stats(stats_path)
        if not stats:
            try:
                stats = stats_from_ledger(root)
            except (OSError, ValueError):
                stats = {}
        if not stats:
            stats = {
                "status": "stopped", "brawler": "Brawler",
                "wins": 0, "losses": 0, "win_rate": 0,
                "trophies": None, "kills": None, "damage": None,
                "mastery": None, "mastery_start": None,
                "mastery_target": TARGET, "elapsed": 0,
            }
        image = render_preview(stats, args.background,
                               x=args.x if args.x is not None else 20,
                               y=args.y if args.y is not None else 20)
        image.save(args.out)
        print(args.out)
        return 0
    return LayeredOverlay(stats_path, parent_pid=args.parent_pid,
                          x=args.x, y=args.y, always=args.always,
                          seconds=args.seconds).run()
