"""The full-auto cycle: lobby, brawler, match, result, requeue.

The live route already plays a match. This module is the part around it: read
which screen is showing, decide what the next menu action is, and verify that
the action changed the screen before moving on. It is deliberately split from
the device:

* `ScreenVision` reads regions of a frame and the existing health-bar
  detector. It is not a single-pixel rule and it is not a timer.
* `FullAuto` is a pure state machine over `ScreenObservation` values. It can
  be tested with fake screens and fake menu actions; no emulator, network or
  Tk window is involved.
* `MenuActions` is the small adapter that sends the taps through a device.
  `FullAuto` only treats a tap as accepted when the adapter says it was sent;
  the next screen decides whether it worked.

The defaults are conservative, not calibrated against a real lobby. The only
screen rules that have real captures behind them are the match rules, because
they use `screenvision`'s measured bars. The menu regions are structural
(e.g. a grid of portrait tiles, a large centre panel, a dimmed dialog) and
must be checked with `--shot` on the operator's own viewport before an armed
run. `docs/FULLAUTO.md` says that plainly.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from enum import Enum

from .gate import BELOW_THRESHOLD, NO_EVIDENCE, OK, UNREADABLE
from .screenvision import pick_player


class Screen(str, Enum):
    """What one frame looks like, before the cycle decides what to do."""

    UNKNOWN = "unknown"
    LOBBY = "lobby"
    BRAWLER_SELECT = "brawler_select"
    MATCH = "match"
    RESULT = "result"
    DISCONNECT = "disconnect"


class CycleState(str, Enum):
    """The cycle's own state. It is intentionally separate from the screen."""

    IDLE = "idle"
    LOBBY = "lobby"
    BRAWLER_SELECT = "brawler_select"
    IN_MATCH = "in_match"
    RESULT = "result"
    REQUEUE = "requeue"
    STUCK = "stuck"
    ERROR = "error"


@dataclass(frozen=True)
class ScreenObservation:
    """One frame's screen decision and the evidence for it."""

    screen: Screen
    confidence: float = 0.0
    player: bool = False
    signals: dict = field(default_factory=dict)
    # True/False when the select screen's central grid changed since the
    # previous frame; None when this reader has no previous select frame.
    # The cycle uses it only as a cheap "did the tile tap do anything" check.
    selection_changed: bool | None = None
    # Why this label was chosen: `ok` for a named screen, `below_threshold`
    # for evidence that did not earn a label, `no_evidence` for an empty one.
    reason: str = OK


@dataclass(frozen=True)
class ScreenThresholds:
    """Every bound used to classify a menu.

    The values are shares of pixels or a count of portrait-sized blocks, not
    pixel coordinates. A different resolution changes the number of pixels,
    not these shares. The menu regions themselves are fractions of the frame
    and are listed in `ScreenVision`; that is the part to recalibrate.
    """

    bright: float = 145.0
    colourful: float = 55.0
    centre_panel: float = 0.28
    bottom_button: float = 0.12
    bottom_colour: float = 0.08
    dialog_border_dark: float = 0.50
    dialog_warning: float = 0.020
    # A warning strip is small. A portrait grid can be mostly warm red, so a
    # large warning share is a grid/result, not a dialog.
    dialog_warning_max: float = 0.30
    tile_bright: float = 0.20
    tile_colour: float = 0.38
    tile_min_cells: int = 2
    # A select screen is *separated* portrait tiles. Measured on the real
    # MuMu launcher, its "Games for you" card fills 10 cells as one connected
    # block, so a group count of one is a panel, not a grid of brawlers.
    tile_count: int = 2
    tile_total: int = 6
    tile_cols: int = 8
    tile_rows: int = 5
    # A menu panel is painted (portraits, text, characters), not a flat fill.
    # Measured laplacian mean / luminance std on the centre band: 0.30 for a
    # result panel, 0.25 for the launcher's card and 0.07 for a flat drawn
    # rectangle, which is what this gate rejects.
    menu_texture: float = 0.16
    # A bottom action button is one wide control. On the launcher the dock is
    # four small icons: no column is lit for most of the band, so its widest
    # run is 0.0% of the width, against 13-46% for a real menu button
    # (lobby, result, calibration captures).
    bottom_run: float = 0.12


# Regions as fractions of the frame. They are broad on purpose: a menu moves
# its buttons between resolutions, but the centre panel and the bottom action
# button stay in their half of the screen. A real capture that puts a button
# elsewhere is a layout calibration, not a threshold change.
CENTRE = (0.22, 0.18, 0.78, 0.72)
BOTTOM = (0.28, 0.74, 0.72, 0.94)
GRID = (0.08, 0.16, 0.92, 0.84)
BORDER = ((0.0, 0.0, 1.0, 0.10), (0.0, 0.90, 1.0, 1.0),
          (0.0, 0.10, 0.09, 0.90), (0.91, 0.10, 1.0, 0.90))
# Brawl Stars' red/orange warning accent. A result panel can also be warm;
# the dialog also needs its dimmed border, so colour alone is not enough.
WARNING = (55, 45, 145)       # BGR: red above 145, green/blue well below


def _slice(frame, box, step: int = 2):
    height, width = int(frame.shape[0]), int(frame.shape[1])
    x1, y1, x2, y2 = box
    return frame[int(y1 * height):int(y2 * height):step,
                 int(x1 * width):int(x2 * width):step]


def _texture(image) -> float:
    """Laplacian energy over luminance spread: photographic vs wallpaper.

    A starfield is mostly flat with a few crisp glyphs, so its mean absolute
    Laplacian is low even though its pixels span black to white. A game menu
    is textured everywhere (portraits, painted panels, foliage). Dividing by
    the luminance std keeps the number independent of brightness and size.
    """
    import numpy as np

    plane = image.astype(np.float32).mean(axis=2)
    if plane.shape[0] < 3 or plane.shape[1] < 3:
        return 0.0
    lap = (4 * plane[1:-1, 1:-1] - plane[:-2, 1:-1] - plane[2:, 1:-1]
           - plane[1:-1, :-2] - plane[1:-1, 2:])
    spread = float(plane.std())
    if spread < 1e-6:
        return 0.0
    return float(np.abs(lap).mean()) / spread


def _control_run(image, thresholds: ScreenThresholds) -> float:
    """Widest contiguous run of lit columns in a band, as a width share.

    A real button fills most of the columns it spans; a dock is a handful of
    separated icons, so its longest run is tiny even when the band as a whole
    is bright and colourful.
    """
    import numpy as np

    data = image.astype(np.int16)
    if data.size == 0:
        return 0.0
    blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
    high = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    lit = (high > thresholds.bright) & ((high - low) > thresholds.colourful)
    columns = lit.mean(axis=0) >= 0.45
    best = run = 0
    for flag in columns:
        run = run + 1 if flag else 0
        best = max(best, run)
    return best / float(len(columns)) if len(columns) else 0.0


def _shares(image, thresholds: ScreenThresholds) -> dict:
    """Bright, colourful and warning shares for one small region."""
    import numpy as np

    # `high`/`low` and `high - low` are exact on uint8 because high is the
    # maximum. The warning subtraction needs `red` to win first: without that
    # guard a dark red underflows to 255 and reads as a warning. With the
    # guards the result is the same as the old int16 copy, minus the copy.
    data = image
    blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
    if data.size == 0:
        return {"bright": 0.0, "colour": 0.0, "warning": 0.0, "dark": 0.0}
    high = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    bright = high > thresholds.bright
    colour = (high - low) > thresholds.colourful
    warning = ((red > WARNING[2]) & (green < red) & (blue < red)
               & (red - green > WARNING[1])
               & (red - blue > WARNING[0]))
    dark = high < 65
    total = float(data.shape[0] * data.shape[1])
    return {
        "bright": float(bright.sum()) / total,
        "colour": float(colour.sum()) / total,
        "warning": float(warning.sum()) / total,
        "dark": float(dark.sum()) / total,
    }


class ScreenVision:
    """Read a screen from a frame and the existing bar detector.

    `bars` is what `BarDetector`/`SceneDetector` already produced for this
    frame. Passing `bars=None` runs the real `find_bars` once, which is useful
    for `--shot` and tests; the live loop passes its existing bars to avoid a
    second scan.
    """

    def __init__(self, thresholds: ScreenThresholds | None = None):
        self.thresholds = thresholds or ScreenThresholds()
        self._last_select_digest: str | None = None

    def _menu_pass(self, frame, centre_image):
        """The menu-only reads, shared by DISCONNECT and the menu path."""
        bottom_image = _slice(frame, BOTTOM, step=2)
        bottom = _shares(bottom_image, self.thresholds)
        grid_image = _slice(frame, GRID, step=4)
        grid, tile_cells = self._tiles(grid_image)
        centre_texture = _texture(centre_image)
        grid_texture = _texture(grid_image)
        control = _control_run(bottom_image, self.thresholds)
        signals = {
            "bottom_bright": round(bottom["bright"], 3),
            "bottom_colour": round(bottom["colour"], 3),
            "tiles": grid,
            "tile_cells": tile_cells,
            "centre_texture": round(centre_texture, 3),
            "grid_texture": round(grid_texture, 3),
            "bottom_run": round(control, 3),
        }
        return (signals, bottom, grid, tile_cells, centre_texture,
                grid_texture, control, grid_image)

    def read(self, frame, bars=None, width: int | None = None,
             height: int | None = None) -> ScreenObservation:
        if frame is None or not hasattr(frame, "shape") or len(frame.shape) < 2:
            return ScreenObservation(Screen.UNKNOWN, reason=UNREADABLE)
        try:
            import numpy as np  # noqa: F401
        except ImportError:
            return ScreenObservation(Screen.UNKNOWN, reason=UNREADABLE)
        height = int(height or frame.shape[0])
        width = int(width or frame.shape[1])
        if width < 320 or height < 240:
            self._last_select_digest = None
            return ScreenObservation(Screen.UNKNOWN, reason=UNREADABLE)
        if bars is None:
            from .screenvision import find_bars

            bars = find_bars(frame)
        player = pick_player(list(bars or []), width, height) is not None

        # A match needs the player bar and the dialog check, not the menu
        # regions below it. The border and the centre are enough to rule out
        # the disconnect overlay, and a match frame has no bottom button,
        # grid or texture to name. Skipping them here is the difference
        # between a ~2 ms screen read and ~10 ms on every live match frame.
        centre_image = _slice(frame, CENTRE, step=2)
        centre = _shares(centre_image, self.thresholds)
        border = [_shares(_slice(frame, box), self.thresholds) for box in BORDER]
        border_dark = sum(part["dark"] for part in border) / len(border)
        dialog = (border_dark >= self.thresholds.dialog_border_dark
                  and centre["bright"] >= 0.12
                  and self.thresholds.dialog_warning
                  <= centre["warning"] <= self.thresholds.dialog_warning_max)
        signals = {
            "player": player,
            "centre_bright": round(centre["bright"], 3),
            "centre_warning": round(centre["warning"], 3),
            "border_dark": round(border_dark, 3),
        }
        if dialog:
            # A dialog is rare and already outranks the menu path: keep the
            # full signal set it had before the match fast path existed.
            signals.update(self._menu_pass(frame, centre_image)[0])
            self._last_select_digest = None
            return ScreenObservation(Screen.DISCONNECT, 0.90, player, signals)
        if player:
            # MATCH deliberately carries only the player, centre and border
            # signals: the menu-only regions are not read on this path.
            self._last_select_digest = None
            return ScreenObservation(Screen.MATCH, 0.95, True, signals)

        (menu_signals, bottom, grid, tile_cells, centre_texture,
         grid_texture, control, grid_image) = self._menu_pass(frame, centre_image)
        signals.update(menu_signals)
        # A portrait grid is many saturated cells; a disconnect dialog is one
        # panel with a warning strip. A match dominates the grid: a real map
        # is full of saturated ground and props and produced 22 tile cells on
        # the calibration capture. A disconnect overlay still wins over the
        # player bar because the bar is visible behind it.
        # Separated tiles, not one bright card: the launcher's store panel
        # reads 10 cells as a single connected block.
        portrait_grid = (tile_cells >= self.thresholds.tile_total
                         and grid >= self.thresholds.tile_count)
        selection_changed = None
        if portrait_grid and not player:
            # A select tap changes the highlighted portrait. A digest of the
            # central grid is enough to tell "this frame is the same tile
            # screen" from "the tap changed something"; it is deliberately
            # not claimed as brawler OCR. A match frame is not a select frame
            # even when its map happens to fill the grid.
            digest = hashlib.blake2b(grid_image.tobytes(),
                                     digest_size=8).hexdigest()
            if self._last_select_digest is not None:
                selection_changed = digest != self._last_select_digest
            self._last_select_digest = digest
        else:
            self._last_select_digest = None
        if portrait_grid:
            # Confidence is evidence beyond the minimum, not "at least six
            # cells": the old `cells / tile_total` saturated at 1.0 on six
            # cells, which is how a launcher card reported 100%. A structural
            # menu label never claims certainty from one frame.
            groups_share = min(1.0, grid / float(2 * self.thresholds.tile_count))
            cells_share = min(1.0, tile_cells / float(2 * self.thresholds.tile_total))
            confidence = 0.95 * (0.5 * groups_share + 0.5 * cells_share)
            return ScreenObservation(Screen.BRAWLER_SELECT, confidence,
                                     False, signals, selection_changed)
        # A button is one wide control, not a row of dock icons. The launcher's
        # widest lit run measured 1.3% of the frame width against 13-46% for a
        # real menu button.
        button = (bottom["bright"] >= self.thresholds.bottom_button
                  and bottom["colour"] >= self.thresholds.bottom_colour
                  and control >= self.thresholds.bottom_run)
        panel = (centre["bright"] >= self.thresholds.centre_panel
                 and centre_texture >= self.thresholds.menu_texture)
        if panel and button:
            return ScreenObservation(Screen.RESULT,
                                     min(0.95, centre["bright"]),
                                     False, signals)
        if button:
            return ScreenObservation(Screen.LOBBY, min(0.95, bottom["bright"]),
                                     False, signals)
        # There was menu-shaped evidence (a grid or a lit bottom band) but it
        # did not earn a name: say so instead of pretending it was empty.
        weak = (tile_cells >= self.thresholds.tile_total
                or (bottom["bright"] >= self.thresholds.bottom_button
                    and bottom["colour"] >= self.thresholds.bottom_colour))
        return ScreenObservation(Screen.UNKNOWN, 0.0, False, signals,
                                 reason=BELOW_THRESHOLD if weak else NO_EVIDENCE)

    def _tiles(self, image) -> tuple[int, int]:
        """Count portrait-sized colourful blocks in the central grid.

        One large result panel is one block. A brawler grid is several
        separated blocks, which is why the count is a structural rule and not
        "is there a bright pixel in the menu".
        """
        import numpy as np

        data = image.astype(np.int16)
        if data.size == 0:
            return 0, 0
        blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
        high = np.maximum(np.maximum(blue, green), red)
        low = np.minimum(np.minimum(blue, green), red)
        bright = high > self.thresholds.bright
        colour = (high - low) > self.thresholds.colourful
        rows = self.thresholds.tile_rows
        cols = self.thresholds.tile_cols
        ys = np.array_split(np.arange(data.shape[0]), rows)
        xs = np.array_split(np.arange(data.shape[1]), cols)
        flags = []
        for y in ys:
            line = []
            for x in xs:
                if y.size == 0 or x.size == 0:
                    line.append(False)
                    continue
                # The split ranges are contiguous, so a slice is the same
                # cell without `ix_`'s fancy-index copy of both masks.
                cell_bright = bright[y[0]:y[-1] + 1, x[0]:x[-1] + 1]
                cell_colour = colour[y[0]:y[-1] + 1, x[0]:x[-1] + 1]
                line.append(bool(cell_bright.mean() >= self.thresholds.tile_bright
                                 and cell_colour.mean()
                                 >= self.thresholds.tile_colour))
            flags.append(line)

        seen = [[False] * cols for _ in range(rows)]
        groups = 0
        cells = sum(1 for line in flags for value in line if value)
        for row in range(rows):
            for col in range(cols):
                if not flags[row][col] or seen[row][col]:
                    continue
                queue = [(row, col)]
                seen[row][col] = True
                size = 0
                while queue:
                    y, x = queue.pop()
                    size += 1
                    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        ny, nx = y + dy, x + dx
                        if (0 <= ny < rows and 0 <= nx < cols
                                and flags[ny][nx] and not seen[ny][nx]):
                            seen[ny][nx] = True
                            queue.append((ny, nx))
                if size >= self.thresholds.tile_min_cells:
                    groups += 1
        return groups, cells


@dataclass(frozen=True)
class CyclePolicy:
    """Per-state deadlines and the recovery budget.

    A deadline is "this state has not shown progress for N seconds". It is
    not used to detect a screen; detection is always the frame's job.
    """

    idle_timeout: float = 20.0
    lobby_timeout: float = 15.0
    select_timeout: float = 12.0
    match_timeout: float = 900.0
    result_timeout: float = 12.0
    requeue_timeout: float = 15.0
    unknown_grace: float = 12.0
    action_retry: float = 2.0
    confirm_delay: float = 0.8
    confirm_retry: float = 2.0
    stuck_timeout: float = 8.0
    recover_retry: float = 2.0
    max_action_retries: int = 2
    max_recoveries: int = 3

    def timeout(self, state: CycleState) -> float | None:
        return {
            CycleState.IDLE: self.idle_timeout,
            CycleState.LOBBY: self.lobby_timeout,
            CycleState.BRAWLER_SELECT: self.select_timeout,
            CycleState.IN_MATCH: self.match_timeout,
            CycleState.RESULT: self.result_timeout,
            CycleState.REQUEUE: self.requeue_timeout,
            CycleState.STUCK: self.stuck_timeout,
            CycleState.ERROR: None,
        }.get(state)


Point = tuple[float, float]


@dataclass(frozen=True)
class MenuLayout:
    """Normalized touch targets for the menu.

    The defaults are a starting point, not a measurement. An operator can
    load a JSON file with the same keys and put the real points in it.
    """

    play: Point = (0.50, 0.84)
    confirm: Point = (0.82, 0.88)
    result_continue: Point = (0.50, 0.84)
    requeue: Point = (0.50, 0.84)
    dialog_ok: Point = (0.50, 0.64)
    back: Point = (0.50, 0.78)
    brawler_tiles: tuple[Point, ...] = (
        (0.30, 0.40), (0.47, 0.40), (0.64, 0.40), (0.81, 0.40),
        (0.30, 0.60), (0.47, 0.60), (0.64, 0.60), (0.81, 0.60),
    )

    @classmethod
    def load(cls, path: str | None) -> "MenuLayout":
        if not path:
            return cls()
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("menu layout must be a JSON object")
        points = {}
        for key in ("play", "confirm", "result_continue", "requeue",
                    "dialog_ok", "back"):
            if key in data:
                points[key] = _point(data[key], key)
        tiles = data.get("brawler_tiles")
        if tiles is not None:
            if not isinstance(tiles, list) or not tiles:
                raise ValueError("brawler_tiles must be a non-empty list")
            points["brawler_tiles"] = tuple(
                _point(value, "brawler_tiles[%d]" % index)
                for index, value in enumerate(tiles))
        layout = cls(**points)
        layout.validate()
        return layout

    def validate(self) -> None:
        for name in ("play", "confirm", "result_continue", "requeue",
                     "dialog_ok", "back"):
            _point(getattr(self, name), name)
        for index, point in enumerate(self.brawler_tiles):
            _point(point, "brawler_tiles[%d]" % index)
        if not self.brawler_tiles:
            raise ValueError("brawler_tiles is empty")


def _point(value, name: str) -> Point:
    if (not isinstance(value, (list, tuple)) or len(value) != 2):
        raise ValueError("%s must be [x, y]" % name)
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError):
        raise ValueError("%s must be numbers" % name) from None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ValueError("%s is outside the frame" % name)
    return (x, y)


class MenuActions:
    """The device adapter for menu taps.

    It is intentionally outside `InputPolicy`: that gate is an allow-list for
    combat buttons, and menu taps have their own points. The caller only
    builds this when full auto was explicitly armed. `tap_normalized` is used
    when the device supports it; the raw `AdbDevice` and the shadow recorder
    take pixels.
    """

    def __init__(self, device, layout: MenuLayout, width: int, height: int):
        self.device = device
        self.layout = layout
        self.width = int(width)
        self.height = int(height)
        self.sent = 0
        self.last_error: str | None = None
        self._tiles = 0

    def _tap(self, point: Point) -> bool:
        try:
            normalized = getattr(self.device, "tap_normalized", None)
            if normalized is not None:
                normalized(point[0], point[1])
            else:
                self.device.tap(point[0] * self.width, point[1] * self.height)
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False
        self.sent += 1
        return True

    def play(self) -> bool:
        return self._tap(self.layout.play)

    def confirm(self) -> bool:
        return self._tap(self.layout.confirm)

    def continue_result(self) -> bool:
        return self._tap(self.layout.result_continue)

    def requeue(self) -> bool:
        return self._tap(self.layout.requeue)

    def dismiss_dialog(self) -> bool:
        return self._tap(self.layout.dialog_ok)

    def back_to_lobby(self) -> bool:
        return self._tap(self.layout.back)

    def choose_brawler(self, name: str, point: Point | None = None) -> bool:
        if point is None:
            point = self.layout.brawler_tiles[
                self._tiles % len(self.layout.brawler_tiles)]
            self._tiles += 1
        return self._tap(point)


class RotatingEventLog:
    """A local JSONL log with a size cap and numbered backups.

    No telemetry, no network: this is a file the operator can read or delete.
    Rotation happens before a line is written, so a backup is a whole line
    boundary.
    """

    def __init__(self, path: str, max_bytes: int = 1_000_000,
                 backups: int = 3):
        self.path = os.path.abspath(path)
        self.max_bytes = max(1024, int(max_bytes))
        self.backups = max(1, int(backups))
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self._fh = open(self.path, "a", encoding="utf-8")
        self._size = os.path.getsize(self.path)

    def write(self, event: dict) -> None:
        line = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
        size = len(line.encode("utf-8")) + 1
        if self._size + size > self.max_bytes and self._size:
            self._rotate()
        self._fh.write(line + "\n")
        self._fh.flush()
        self._size += size

    def _rotate(self) -> None:
        self._fh.close()
        for index in range(self.backups, 0, -1):
            old = self.path if index == 1 else "%s.%d" % (self.path, index - 1)
            new = "%s.%d" % (self.path, index)
            if os.path.exists(old):
                try:
                    if os.path.exists(new):
                        os.remove(new)
                    os.replace(old, new)
                except OSError:
                    pass
        self._fh = open(self.path, "w", encoding="utf-8")
        self._size = 0

    def close(self) -> None:
        try:
            self._fh.close()
        except (OSError, ValueError):
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FullAuto:
    """The cycle, with every action verified by the next screen.

    `step()` is fed one `ScreenObservation` at a time. It returns the cycle
    state, calls the injected actions, and records what happened. It does not
    sleep and it does not capture frames: the live session owns the clock and
    the source.
    """

    def __init__(self, actions, brawlers=("bull",),
                 policy: CyclePolicy | None = None,
                 vision: ScreenVision | None = None,
                 clock=time.monotonic, log=None, on_brawler=None):
        names = tuple(str(name).strip().lower() for name in brawlers
                      if str(name).strip())
        if not names:
            raise ValueError("at least one brawler is required")
        self.actions = actions
        self.brawlers = names
        self.policy = policy or CyclePolicy()
        self.vision = vision or ScreenVision()
        self.clock = clock
        self.log = log
        self.on_brawler = on_brawler
        self.state = CycleState.IDLE
        self.entered_at = self.clock()
        self.last_screen = Screen.UNKNOWN
        self.seen_match = False
        self.recoveries = 0
        self.stop_reason: str | None = None
        self.events: list[dict] = []
        self._candidate = 0
        self._attempts = 0
        self._pending: str | None = None
        self._action_at: float | None = None
        self._select_phase: str | None = None
        self._select_until: float | None = None
        self._choose_attempts = 0
        self._selection_changed: bool | None = None
        self._unknown_since: float | None = None
        self._match_blind_since: float | None = None
        self._force_lobby = False
        self._last_brawler: str | None = None

    @property
    def done(self) -> bool:
        return self.state == CycleState.ERROR and self.stop_reason is not None

    def observe(self, frame, bars=None, now: float | None = None) -> CycleState:
        """Read a frame and advance one step. The live loop calls this."""
        return self.step(self.vision.read(frame, bars=bars), now=now)

    def step(self, observation: ScreenObservation,
             now: float | None = None) -> CycleState:
        now = self.clock() if now is None else float(now)
        if self.done:
            return self.state
        screen = observation.screen
        self._selection_changed = observation.selection_changed
        if screen != self.last_screen:
            self._emit("screen", previous=self.last_screen.value,
                       screen=screen.value,
                       confidence=round(float(observation.confidence), 3),
                       reason=observation.reason,
                       signals=observation.signals)
            self.last_screen = screen
        if screen == Screen.UNKNOWN:
            if self._unknown_since is None:
                self._unknown_since = now
        else:
            self._unknown_since = None

        if screen == Screen.DISCONNECT and self.state not in (
                CycleState.STUCK, CycleState.ERROR):
            # A disconnect is not a transient menu: the requested recovery
            # is the known lobby, even if the match feed is visible behind the
            # dialog for a moment.
            self._recover("disconnect dialog", now, force_lobby=True)
            return self.state

        # A respawn can hide the player bar while the map still has enough
        # saturated blocks to look like a portrait grid, and a stale frame
        # can look like the lobby. While a match is active, any frame that is
        # not a match, result or dialog is held; it never sends menu taps.
        # Wait for the bar or result, then leave through the match timeout.
        if self.state == CycleState.IN_MATCH and screen not in (
                Screen.MATCH, Screen.RESULT, Screen.DISCONNECT):
            if self._match_blind_since is None:
                self._match_blind_since = now
            if now - self._match_blind_since >= self.policy.unknown_grace:
                self._recover("match screen lost for %.0fs"
                              % self.policy.unknown_grace, now,
                              force_lobby=True)
            return self.state

        if self.state == CycleState.STUCK:
            return self._step_stuck(screen, now)

        if screen == Screen.MATCH:
            self._match_blind_since = None
            if self.state != CycleState.IN_MATCH:
                self._enter(CycleState.IN_MATCH, "player bar on screen", now)
                self.seen_match = True
                self._candidate = 0
            self._pending = None
            # A match has no menu action, but it still has a deadline: a
            # frozen match feed that keeps drawing the same bar is a hang.
            # A recovered match frame is not proof of progress; it must go
            # back to the lobby, not immediately re-enter the frozen match.
            self._timeout(now, force_lobby=True)
            return self.state

        if screen == Screen.RESULT and (self.seen_match
                                        or self.state == CycleState.IN_MATCH):
            self._match_blind_since = None
            if self.state != CycleState.RESULT:
                self._enter(CycleState.RESULT, "result panel", now)
                self._send("continue_result", self.actions.continue_result, now)
            else:
                self._ensure("continue_result", self.actions.continue_result,
                             now)
            self._timeout(now)
            return self.state

        if screen == Screen.LOBBY:
            self.seen_match = False
            self._match_blind_since = None
            if self.state == CycleState.RESULT:
                self._enter(CycleState.REQUEUE, "result went to the lobby", now)
                self._send("requeue", self.actions.requeue, now)
            elif self.state == CycleState.REQUEUE:
                self._ensure("requeue", self.actions.requeue, now)
            elif self.state != CycleState.LOBBY:
                self._enter(CycleState.LOBBY, "lobby screen", now)
                self._send("play", self.actions.play, now)
            else:
                self._ensure("play", self.actions.play, now)
            self._timeout(now)
            return self.state

        if screen == Screen.BRAWLER_SELECT:
            if self.state != CycleState.BRAWLER_SELECT:
                self._enter(CycleState.BRAWLER_SELECT, "brawler grid", now)
            self._advance_select(now)
            self._timeout(now)
            return self.state

        # A known menu transition can still be in flight. An unknown frame is
        # not a reason to tap faster: wait for the state's own deadline. If
        # this happens inside a match, the recovery must leave it, not
        # re-enter the still-frozen frame.
        self._timeout(now, force_lobby=(self.state == CycleState.IN_MATCH))
        return self.state

    def summary(self) -> dict:
        return {
            "state": self.state.value,
            "recoveries": self.recoveries,
            "brawler": self._last_brawler,
            "reason": self.stop_reason,
            "actions": sum(1 for event in self.events
                           if event.get("event") == "action"
                           and event.get("ok")),
        }

    # ------------------------------------------------------------ internals
    def _enter(self, state: CycleState, reason: str, now: float) -> None:
        previous = self.state
        self.state = state
        self.entered_at = now
        self._attempts = 0
        self._pending = None
        self._action_at = None
        self._select_phase = None
        self._select_until = None
        self._choose_attempts = 0
        self._selection_changed = None
        self._force_lobby = False
        self._match_blind_since = None
        self._emit("state", previous=previous.value, state=state.value,
                   reason=reason)

    def _send(self, name: str, action, now: float,
              *args) -> bool:
        try:
            ok = bool(action(*args))
        except Exception as error:
            ok = False
            self._emit("action_error", action=name,
                       error=str(error) or type(error).__name__)
        self._pending = name
        self._action_at = now
        self._attempts += 1
        self._emit("action", action=name, ok=ok, attempt=self._attempts)
        if not ok and self._attempts > self.policy.max_action_retries:
            self._recover("%s was refused" % name, now)
        return ok

    def _ensure(self, name: str, action, now: float) -> None:
        if self._pending is None:
            self._send(name, action, now)
            return
        if self._action_at is None or now - self._action_at < self.policy.action_retry:
            return
        if self._attempts <= self.policy.max_action_retries:
            self._send(name, action, now)
        else:
            self._recover("%s did not change the screen" % name, now)

    def _timeout(self, now: float, force_lobby: bool = False) -> None:
        if self._unknown_since is not None:
            if now - self._unknown_since >= self.policy.unknown_grace:
                self._recover("no known screen for %.0fs"
                              % self.policy.unknown_grace, now,
                              force_lobby=force_lobby)
            return
        limit = self.policy.timeout(self.state)
        if limit is not None and now - self.entered_at >= limit:
            self._recover("%s exceeded %.0fs without progress"
                          % (self.state.value, limit), now,
                          force_lobby=force_lobby)

    def _advance_select(self, now: float) -> None:
        if self._select_phase is None:
            if self._candidate >= len(self.brawlers):
                self._recover("no brawler could be chosen", now)
                return
            name = self.brawlers[self._candidate]
            point = None
            tiles = getattr(getattr(self.actions, "layout", None),
                            "brawler_tiles", ())
            if tiles:
                point = tiles[self._candidate % len(tiles)]
            try:
                ok = bool(self.actions.choose_brawler(name, point))
            except Exception as error:
                ok = False
                self._emit("action_error", action="choose_brawler",
                           error=str(error) or type(error).__name__)
            self._last_brawler = name
            self._emit("action", action="choose_brawler", ok=ok,
                       attempt=1, brawler=name)
            if ok and self.on_brawler is not None:
                try:
                    self.on_brawler(name)
                except Exception as error:
                    self._emit("brawler_callback_error", brawler=name,
                               error=str(error) or type(error).__name__)
            if not ok:
                self._candidate += 1
                self._choose_attempts = 0
                self._emit("brawler_unavailable", brawler=name,
                           next=(self.brawlers[self._candidate]
                                 if self._candidate < len(self.brawlers)
                                 else None))
                return
            self._choose_attempts = 1
            self._select_phase = "choose_verify"
            self._select_until = now + self.policy.confirm_delay
            return
        if self._select_phase == "choose_verify":
            if self._select_until is not None and now < self._select_until:
                return
            if self._selection_changed is False:
                # A tile tap that left the select frame exactly as it was did
                # not visibly select anything. Retry the tile a bounded number
                # of times, then let Confirm decide; no OCR means the frame
                # digest alone must not discard a valid candidate.
                if self._choose_attempts <= self.policy.max_action_retries:
                    self._choose_attempts += 1
                    name = self.brawlers[self._candidate]
                    point = None
                    tiles = getattr(getattr(self.actions, "layout", None),
                                    "brawler_tiles", ())
                    if tiles:
                        point = tiles[self._candidate % len(tiles)]
                    self._send("choose_brawler", self.actions.choose_brawler,
                               now, name, point)
                    self._select_until = now + self.policy.confirm_delay
                    return
                # There is no brawler-name OCR, so a static grid is not
                # proof that the candidate is unavailable. Retry the tap,
                # then let Confirm be the stronger check; a failed confirm
                # skips this candidate.
            self._select_phase = "confirming"
            self._send("confirm", self.actions.confirm, now)
            return
        if self._select_phase == "confirming":
            if self._action_at is None:
                return
            if now - self._action_at < self.policy.confirm_retry:
                return
            if self._attempts <= self.policy.max_action_retries:
                self._send("confirm", self.actions.confirm, now)
                return
            # This candidate did not reach a match. Try the next configured
            # brawler; an unavailable tile has no OCR, so the failed confirm
            # is the evidence we actually have.
            self._candidate += 1
            self._select_phase = None
            self._attempts = 0
            if self._candidate >= len(self.brawlers):
                self._recover("selection never confirmed", now)

    def _recover(self, reason: str, now: float,
                 force_lobby: bool = False) -> None:
        if self.state in (CycleState.STUCK, CycleState.ERROR):
            return
        if self.recoveries >= self.policy.max_recoveries:
            self._fail("%s; recovery limit reached (%d)"
                       % (reason, self.recoveries), now)
            return
        self.recoveries += 1
        self._emit("recovery", reason=reason, count=self.recoveries)
        self._enter(CycleState.STUCK, reason, now)
        # A match that timed out while its player bar was still visible is
        # not a successful recovery just because the same frame is still
        # there. Force the Back path; a normal disconnect can still recover
        # into a match if the game came back by itself.
        self._force_lobby = force_lobby

    def _step_stuck(self, screen: Screen, now: float) -> CycleState:
        if now - self.entered_at >= self.policy.stuck_timeout:
            self._fail("stuck for %.0fs" % self.policy.stuck_timeout, now)
            return self.state
        if screen == Screen.MATCH and not self._force_lobby:
            self._enter(CycleState.IN_MATCH, "recovered into a match", now)
            self.seen_match = True
            return self.state
        if screen == Screen.BRAWLER_SELECT and not self._force_lobby:
            self._enter(CycleState.BRAWLER_SELECT, "recovered into select", now)
            self._advance_select(now)
            return self.state
        if screen == Screen.RESULT:
            self._enter(CycleState.RESULT, "recovered into result", now)
            self._send("continue_result", self.actions.continue_result, now)
            return self.state
        if screen == Screen.LOBBY:
            self.seen_match = False
            self._enter(CycleState.REQUEUE, "back at the lobby", now)
            self._send("requeue", self.actions.requeue, now)
            return self.state
        if self._pending is None:
            if screen == Screen.DISCONNECT:
                self._send("dismiss_dialog", self.actions.dismiss_dialog, now)
            else:
                self._send("back_to_lobby", self.actions.back_to_lobby, now)
            return self.state
        if self._action_at is None:
            return self.state
        if now - self._action_at < self.policy.recover_retry:
            return self.state
        if self._pending == "dismiss_dialog":
            # Closing the dialog is not returning to the lobby. The next
            # action is the known back target, and its effect is checked by
            # the screen again.
            self._send("back_to_lobby", self.actions.back_to_lobby, now)
            return self.state
        if self._attempts <= self.policy.max_action_retries:
            self._send("back_to_lobby", self.actions.back_to_lobby, now)
        else:
            self._fail("could not return to the lobby", now)
        return self.state

    def _fail(self, reason: str, now: float) -> None:
        if self.state == CycleState.ERROR:
            return
        self.state = CycleState.ERROR
        self.entered_at = now
        self.stop_reason = "full auto: %s" % reason
        self._emit("stop", reason=self.stop_reason,
                   recoveries=self.recoveries)
        if self.log is not None:
            closer = getattr(self.log, "close", None)
            if closer is not None:
                closer()

    def _emit(self, event: str, **fields) -> None:
        record = {"t": round(time.time(), 4), "event": event,
                  "state": self.state.value}
        record.update(fields)
        self.events.append(record)
        if self.log is not None:
            try:
                self.log.write(record)
            except (OSError, ValueError):
                self.log = None
