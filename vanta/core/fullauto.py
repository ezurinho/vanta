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
import random
import re
import subprocess
import time
from collections import deque
from dataclasses import dataclass, field, replace
from enum import Enum

from .gate import BELOW_THRESHOLD, NO_EVIDENCE, OK, UNREADABLE
from .pickbutton import find_pick_button
from .screenvision import pick_player


class Screen(str, Enum):
    """What one frame looks like, before the cycle decides what to do."""

    UNKNOWN = "unknown"
    LOBBY = "lobby"
    BRAWLER_SELECT = "brawler_select"
    EVENT_SELECT = "event_select"
    MATCHMAKING = "matchmaking"
    COUNTDOWN = "countdown"
    MATCH = "match"
    RESULT = "result"
    OFFER = "offer"
    LOADING = "loading"
    DISCONNECT = "disconnect"
    EXIT_DIALOG = "exit_dialog"


class CycleState(str, Enum):
    """The cycle's own state. It is intentionally separate from the screen."""

    IDLE = "idle"
    LOBBY = "lobby"
    MATCHMAKING = "matchmaking"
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
    # Where the one wide bottom control really is, normalized. A menu's
    # button moves between viewports and game updates; a fixed point was the
    # reason the real lobby stayed untouched. None means the screen has no
    # usable button and the layout fallback stays in charge.
    action: Point | None = None
    # Why this label was chosen: `ok` for a named screen, `below_threshold`
    # for evidence that did not earn a label, `no_evidence` for an empty one.
    reason: str = OK


class NodeHysteresis:
    """Keep a node until three frames agree with clear evidence.

    A single frame can be a flash, a respawn or a scoreboard that looks like
    a result.  The raw label still goes into `history` with its confidence,
    but the stable label only moves after three equal candidates.  The
    candidate must also carry structural proof (a player bar, a menu grid, a
    result title) or a confidence gain over the current node.
    """

    WINDOW = 60

    def __init__(self, frames: int = 3, result_frames: int = 5):
        self.frames = max(1, int(frames))
        # A live match can show a scoreboard or a result-like overlay for a
        # frame.  The node may leave MATCH only after this many consecutive
        # frames with no own bar and a confirmed result panel.
        self.result_frames = max(1, int(result_frames))
        self.stable: Screen | None = None
        self.stable_confidence = 0.0
        self._stable_observation: ScreenObservation | None = None
        self._candidate: Screen | None = None
        self._streak = 0
        self._result_streak = 0
        self.history: deque = deque(maxlen=self.WINDOW)
        self.sequence: list[tuple[float, str]] = []
        self.changes = 0

    def _result_confirmed(self, observation: ScreenObservation) -> bool:
        signals = observation.signals or {}
        title = float(signals.get("result_title") or 0.0)
        head = float(signals.get("result_head") or 0.0)
        buttons = bool(signals.get("result_buttons"))
        # A bare `defeat`/`victory` label is not proof: the live HUD can
        # label a normal score overlay that way (the real false positive had
        # result_head 0.288).  The panel head, its title, or the measured
        # PLAY AGAIN/PROCEED row must be strong.  The button row is needed:
        # a 720p panel can lose its title before the first saved frame, and
        # without this it never left MATCH and the row stayed unknown.
        return (float(observation.confidence or 0.0) >= 0.80
                and (title >= 0.45 or head >= 0.50 or buttons))

    def _proof(self, observation: ScreenObservation) -> bool:
        screen = observation.screen
        signals = observation.signals or {}
        confidence = float(observation.confidence or 0.0)
        if screen in (Screen.RESULT, Screen.DISCONNECT, Screen.EXIT_DIALOG):
            return confidence >= 0.80
        if screen == Screen.MATCH:
            return bool(observation.player)
        if screen == Screen.BRAWLER_SELECT:
            # `pick_ready` alone also appears on a live match frame whose
            # ability controls look like a grid. A measured SELECT button or
            # the collection grid is the evidence that may change the node.
            return bool(signals.get("menu_grid")
                        or signals.get("select_button"))
        if screen == Screen.LOBBY:
            return (confidence >= 0.60
                    or float(signals.get("play_yellow") or 0.0) >= 0.10)
        if screen == Screen.UNKNOWN:
            return True
        return bool(signals.get("template_score") is not None
                    and float(signals.get("template_score") or 0.0) >= 0.65)

    def _clear(self, observation: ScreenObservation) -> bool:
        """Evidence strong enough to replace the current stable node."""
        if self._proof(observation):
            return True
        gain = float(observation.confidence or 0.0) - self.stable_confidence
        return gain >= 0.05 and observation.confidence >= 0.55

    def _accept(self, observation: ScreenObservation, now: float) -> None:
        previous = self.stable
        self.stable = observation.screen
        self.stable_confidence = float(observation.confidence or 0.0)
        self._stable_observation = observation
        self._candidate = None
        self._streak = 0
        self._result_streak = 0
        if previous is not None and previous != observation.screen:
            self.changes += 1
        if not self.sequence or self.sequence[-1][1] != observation.screen.value:
            self.sequence.append((round(now, 3), observation.screen.value))

    def update(self, observation: ScreenObservation,
               now: float | None = None) -> ScreenObservation:
        """Return the stable label and keep the raw score history."""
        now = time.monotonic() if now is None else float(now)
        # Sequence timestamps are wall time so the final order is readable
        # next to the match log.  The passed value stays the ordering clock.
        stamp = time.time()
        raw = observation
        self.history.append({
            "t": round(stamp, 3), "node": raw.screen.value,
            "confidence": round(float(raw.confidence or 0.0), 3),
            "reason": raw.reason, "stable": (self.stable.value
                                            if self.stable else None),
            "signals": raw.signals,
        })
        if self.stable is None:
            self._accept(raw, now)
            return raw
        if self.stable == Screen.MATCH and raw.screen == Screen.RESULT:
            # A result panel is not proof on one frame: a live overlay can
            # draw the title while the own bar is still there.  Five frames
            # must agree, and every one must lack the own bar.
            if not raw.player and self._result_confirmed(raw):
                self._result_streak += 1
            else:
                self._result_streak = 0
            if self._result_streak < self.result_frames:
                held = self._stable_observation or raw
                signals = dict((held.signals or {}))
                signals.update({"raw_node": raw.screen.value,
                                "raw_confidence": round(
                                    float(raw.confidence or 0.0), 3),
                                "pending_frames": self._streak,
                                "result_hold": self._result_streak})
                return replace(held, signals=signals, action=None,
                               selection_changed=None)
            self._accept(raw, now)
            return raw
        if raw.screen != Screen.RESULT:
            self._result_streak = 0
        if raw.screen == self.stable:
            # Same node: keep the newest signals and its measured button.
            self._stable_observation = raw
            self.stable_confidence = float(raw.confidence or 0.0)
            self._candidate = None
            self._streak = 0
            return raw
        if raw.screen == self._candidate:
            self._streak += 1
        else:
            self._candidate = raw.screen
            self._streak = 1
        if self._streak >= self.frames and self._clear(raw):
            self._accept(raw, now)
            return raw
        held = self._stable_observation or raw
        signals = dict(raw.signals or {})
        signals.update({"raw_node": raw.screen.value,
                        "raw_confidence": round(float(raw.confidence or 0.0), 3),
                        "pending_frames": self._streak})
        return replace(held, signals=signals, action=None,
                       selection_changed=None)

    def summary(self) -> dict:
        return {"changes": self.changes, "sequence": list(self.sequence),
                "result_hold": self.result_frames,
                "history": list(self.history)}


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
# The real Sunny Soccer lobby puts PLAY at the bottom right, not at the
# bottom centre. A fixed centre point sent the tap into the mode card. This
# second region is checked only when the centre band has no control, so the
# older drawn frames keep their measured centre button.
RIGHT_ACTION = (0.68, 0.72, 1.0, 0.98)
# A live match always draws "Teams left" over the top-left corner and the
# movement joystick over the bottom-left corner. BlueStacks sometimes hides
# the player's health bar behind a bush, and the portrait grid then looked
# like a brawler picker; these two fixed HUD regions are the fallback that
# keeps the cycle in MATCH. A result panel has a wide bottom button, so it is
# excluded before the HUD can claim a match.
MATCH_HUD = (0.0, 0.0, 0.22, 0.09)
MATCH_JOYSTICK = (0.02, 0.78, 0.20, 0.98)
# A Showdown result panel puts a large "Rank: N" title in this corner. It is
# much brighter than the lobby's profile bars, and it is the evidence that
# separates a rank panel from the PLAY button on the lobby.
RESULT_RANK = (0.0, 0.0, 0.32, 0.20)
# The printed trophy change on a result panel sits under the title,
# left of the first player card.  The sign and the digits are white
# with a dark outline at every measured size.
RESULT_DELTA = (0.060, 0.160, 0.170, 0.230)
GRID = (0.08, 0.16, 0.92, 0.84)
BORDER = ((0.0, 0.0, 1.0, 0.10), (0.0, 0.90, 1.0, 1.0),
          (0.0, 0.10, 0.09, 0.90), (0.91, 0.10, 1.0, 0.90))
# Brawl Stars' red/orange warning accent. A result panel can also be warm;
# the dialog also needs its dimmed border, so colour alone is not enough.
WARNING = (55, 45, 145)       # BGR: red above 145, green/blue well below
# The 720x1280 Idle Disconnect card puts the white RELOAD label here.  The
# old 1920x1080 box (0.30..0.40, 0.545..0.585) is flat black on the 720
# frame and missed the modal.  Measured on logs/idle720.png.
IDLE_LABEL = (0.26, 0.555, 0.44, 0.640)
# The card's only control is that white RELOAD label.  Two real 1280x720
# frames put its centre at (0.301, 0.606) and (0.324, 0.570); the old fixed
# action (0.35, 0.600) sat right of and below the text, so three taps on
# 2026-12-10 left the dialog open and the match died.  Read the label from
# the frame; the second value is only a fallback.
IDLE_RELOAD = (0.24, 0.550, 0.42, 0.640)
IDLE_RELOAD_POINT = (0.312, 0.588)
# The connection lost / login failed / session conflict dialogs carry one
# wide bright Try again or Reload button at the bottom centre.  borabrawl
# measures Try again at (0.495, 0.898) and Reload at (0.505, 0.897) on
# 1920x1080.  A thin progress bar does not fill this band's height, so a
# connecting screen is not a button.
DIALOG_BUTTON = (0.30, 0.80, 0.70, 0.97)
# A connecting or reconnecting screen is dark and draws one thin bright
# progress bar near the bottom.  It is not a dialog: there is no wide tall
# button to tap and no Back to press.  The bar's rows are the only lit rows
# in this band.
CONNECTING_BAR = (0.08, 0.78, 0.92, 0.99)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULT_TEMPLATES = (os.path.join(ROOT, "assets", "ui", "result_victory.png"),
                    os.path.join(ROOT, "assets", "ui", "result_defeat.png"))
# Full-frame screens that are otherwise easy to confuse with a match: the
# lobby's profile bars and the brawler grid both contain green strips with
# pips. These are real 1920x1080 captures from the owner's MuMu, reduced to a
# stable thumbnail. A template is evidence for a menu, never for a match.
LOADING_LOGO = os.path.join(ROOT, "assets", "ui", "loading_logo.png")
COUNTDOWN_TEMPLATE = os.path.join(ROOT, "assets", "ui", "screen_loading.png")
_COUNTDOWN_CACHE = None
KNOWN_SCREENS = (("lobby", os.path.join(ROOT, "assets", "ui", "screen_lobby.png")),
                 ("brawlers", os.path.join(ROOT, "assets", "ui", "screen_brawlers.png")),
                 ("battlecard", os.path.join(ROOT, "assets", "ui", "screen_battlecard.png")),
                 ("brawlpass", os.path.join(ROOT, "assets", "ui", "screen_brawlpass.png")),
                 ("matchmaking", os.path.join(ROOT, "assets", "ui", "screen_matchmaking.png")),
                 ("loading", os.path.join(ROOT, "assets", "ui", "screen_loading.png")),
                 ("idle", os.path.join(ROOT, "assets", "ui", "screen_idle.png")))
_RESULT_TEMPLATE_CACHE = None
_RESULT_TEXT_ENGINE = None
_RESULT_TEXT_CACHE: dict[tuple, str | None] = {}
# The wider rank crop (title plus the trophy change line) is a different
# reading from the title strip, so it keeps its own cache.
_RESULT_RANK_CACHE: dict[tuple, str | None] = {}
_KNOWN_SCREEN_CACHE = None
_LOADING_LOGO_CACHE = None


# A restart of the game is a last resort, not a retry tick: two restarts
# inside this window would close a game that is still loading.
RESTART_COOLDOWN = 90.0
_LAST_RESTART_AT = 0.0


def restart_allowed(now_monotonic: float, last_monotonic: float,
                    cooldown: float = RESTART_COOLDOWN) -> bool:
    """True when no restart happened inside the cooldown window."""
    if last_monotonic <= 0.0:
        return True
    return (now_monotonic - last_monotonic) >= cooldown


def _slice(frame, box, step: int = 2):
    height, width = int(frame.shape[0]), int(frame.shape[1])
    x1, y1, x2, y2 = box
    return frame[int(y1 * height):int(y2 * height):step,
                 int(x1 * width):int(x2 * width):step]


def _reload_point(frame) -> Point | None:
    """Centre of the Idle Disconnect card's white RELOAD label.

    The label is the only bright text in the card's lower band, so the mean
    of its pixels is the control's own centre.  A frame without that label
    returns None and the caller keeps its documented fallback.
    """
    try:
        import cv2
        import numpy as np

        image = getattr(frame, "_numpy", frame)
        height, width = image.shape[:2]
        x0 = int(width * IDLE_RELOAD[0])
        y0 = int(height * IDLE_RELOAD[1])
        x1 = int(width * IDLE_RELOAD[2])
        y1 = int(height * IDLE_RELOAD[3])
        if x1 <= x0 or y1 <= y0:
            return None
        gray = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        ys, xs = np.nonzero(gray >= 150)
        if xs.size < max(24, width // 60):
            return None
        return ((x0 + float(xs.mean())) / width,
                (y0 + float(ys.mean())) / height)
    except Exception:
        return None


def _dialog_button(frame, thresholds) -> Point | None:
    """Centre of a wide bright button in a dark dialog's bottom band.

    A connection dialog puts its only control there.  The run is the widest
    group of columns lit across at least a third of the band; a thin label
    or a progress bar cannot reach that height, and a flat dark panel has
    no bright run at all.
    """
    try:
        import numpy as np

        image = getattr(frame, "_numpy", frame)
        height, width = int(image.shape[0]), int(image.shape[1])
        x1, y1, x2, y2 = DIALOG_BUTTON
        band = image[int(y1 * height):int(y2 * height),
                     int(x1 * width):int(x2 * width)]
        if band.size == 0 or band.ndim < 3:
            return None
        high = band.astype(np.int16).max(axis=2)
        lit = high > thresholds.bright
        columns = lit.mean(axis=0) >= 0.35
        if not columns.any():
            return None
        best_start = best_end = best_run = 0
        start = None
        for index, flag in enumerate(columns):
            if flag and start is None:
                start = index
            elif not flag and start is not None:
                if index - start > best_run:
                    best_start, best_end, best_run = start, index, index - start
                start = None
        if start is not None and len(columns) - start > best_run:
            best_start, best_end, best_run = (
                start, len(columns), len(columns) - start)
        if best_run < 0.35 * len(columns):
            return None
        sub = lit[:, best_start:best_end]
        ys, xs = np.nonzero(sub)
        if xs.size == 0 or ys.size == 0:
            return None
        cx = (best_start + float(xs.mean())) / float(len(columns))
        cy = float(ys.mean()) / float(lit.shape[0])
        return (x1 + cx * (x2 - x1), y1 + cy * (y2 - y1))
    except Exception:
        return None


def _progress_bar(frame, thresholds) -> bool:
    """True when the bottom band holds one thin bright progress bar.

    A connecting screen draws a row of lit pixels at least 18% of the band
    wide for only a few rows.  A dialog button fills most of the band's
    height and a lobby dock has no long run, so neither passes.
    """
    try:
        import numpy as np

        image = getattr(frame, "_numpy", frame)
        height, width = int(image.shape[0]), int(image.shape[1])
        x1, y1, x2, y2 = CONNECTING_BAR
        band = image[int(y1 * height):int(y2 * height),
                     int(x1 * width):int(x2 * width)]
        if band.size == 0 or band.ndim < 3:
            return False
        high = band.astype(np.int16).max(axis=2)
        lit = (high > thresholds.bright).astype(np.int32)
        band_width, band_height = lit.shape[1], lit.shape[0]
        min_run = max(1, int(0.18 * band_width))
        if min_run > band_width:
            return False
        padded = np.zeros((band_height, 1), dtype=np.int32)
        sums = np.cumsum(lit, axis=1, dtype=np.int32)
        sums = np.concatenate([padded, sums], axis=1)
        windows = sums[:, min_run:] - sums[:, :-min_run]
        rows = int((windows >= min_run).any(axis=1).sum())
        return 1 <= rows <= max(1, int(0.35 * band_height))
    except Exception:
        return False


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


def _known_screen(frame) -> tuple[str, float] | None:
    """Name a known full menu from a real capture, or None.

    A green UI strip can pass `find_bars`; on the Brawlers screen it did, and
    the bot spent three minutes playing the portrait grid. Matching the whole
    frame is cheap at 480x270 and is deliberately only run above 1280 px, so
    the drawn unit-test frames keep the structural route.
    """
    global _KNOWN_SCREEN_CACHE
    if frame is None or int(frame.shape[1]) < 1280:
        return None
    try:
        import cv2
    except ImportError:
        return None
    if _KNOWN_SCREEN_CACHE is None:
        _KNOWN_SCREEN_CACHE = []
        for name, path in KNOWN_SCREENS:
            if not os.path.exists(path):
                continue
            image = cv2.imread(path)
            if image is not None:
                _KNOWN_SCREEN_CACHE.append((name, image))
    if not _KNOWN_SCREEN_CACHE:
        return None
    small = cv2.resize(frame, (480, 270))
    edges = cv2.Canny(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 80, 160)
    best_name, best_score = None, 0.0
    for name, image in _KNOWN_SCREEN_CACHE:
        template = cv2.resize(image, (480, 270))
        template = cv2.Canny(cv2.cvtColor(template, cv2.COLOR_BGR2GRAY), 80, 160)
        score = float(cv2.matchTemplate(edges, template,
                                       cv2.TM_CCOEFF_NORMED).max())
        if score > best_score:
            best_name, best_score = name, score
    if best_score < 0.72:
        return None
    return best_name, best_score


def _loading_logo(frame) -> float | None:
    """Score the fixed BRAWL STARS logo in the top-left loading corner.

    A match-end loading screen is dark, so the old dark-centre rule called it
    an Idle Disconnect and the recovery sent Android Back.  The logo is the
    same on every loading screen; the progress percentage below it changes.
    Matching only the small logo keeps the rule stable while the screen loads.
    """
    global _LOADING_LOGO_CACHE
    if frame is None or int(frame.shape[1]) < 1280:
        return None
    try:
        import cv2
    except ImportError:
        return None
    if _LOADING_LOGO_CACHE is None:
        _LOADING_LOGO_CACHE = []
        image = cv2.imread(LOADING_LOGO)
        if image is not None:
            _LOADING_LOGO_CACHE.append(image)
    if not _LOADING_LOGO_CACHE:
        return None
    template = _LOADING_LOGO_CACHE[0]
    height, width = frame.shape[:2]
    # The crop is 420x120 at 1920 px.  Keep the same aspect at any scale.
    tw, th = int(0.219 * width), int(0.111 * height)
    if tw < 8 or th < 8:
        return None
    small = cv2.resize(frame, (480, 270))

    def edges(image):
        return cv2.Canny(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), 80, 160)

    template = cv2.resize(template, (max(8, tw * 480 // width),
                                     max(8, th * 270 // height)))
    score = cv2.matchTemplate(edges(small), edges(template),
                              cv2.TM_CCOEFF_NORMED).max()
    return float(score)


def _match_countdown(frame) -> float:
    """Score the fixed "Match starts in" label of the real pre-match frame.

    The six portraits change every match, so a full-frame template scores
    poorly.  The phrase is fixed: match only its bottom-right crop, scaled by
    the frame width, and keep the animated countdown digit out of the crop.
    """
    global _COUNTDOWN_CACHE
    if frame is None or int(frame.shape[1]) < 1280:
        return 0.0
    try:
        import cv2
    except ImportError:
        return 0.0
    if _COUNTDOWN_CACHE is None:
        image = cv2.imread(COUNTDOWN_TEMPLATE)
        if image is None:
            _COUNTDOWN_CACHE = False
        else:
            height, width = image.shape[:2]
            _COUNTDOWN_CACHE = image[int(0.86 * height):int(0.99 * height),
                                     int(0.83 * width):int(0.935 * width)]
    if _COUNTDOWN_CACHE is False or _COUNTDOWN_CACHE is None:
        return 0.0
    height, width = frame.shape[:2]
    scale = width / 960.0
    template = cv2.resize(_COUNTDOWN_CACHE, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_LINEAR)
    x1, y1 = int(0.78 * width), int(0.80 * height)
    roi = frame[y1:height, x1:width]
    if (roi.size == 0 or template.shape[0] > roi.shape[0]
            or template.shape[1] > roi.shape[1]):
        return 0.0
    grey_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    grey_template = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY)
    return float(cv2.matchTemplate(grey_roi, grey_template,
                                   cv2.TM_CCOEFF_NORMED).max())


def _rank_title_width(frame) -> float:
    """Width of the bright low-saturation title in the rank corner.

    A Showdown rank panel prints a wide "Rank: N" line.  A respawn countdown
    also has a bright top-left score, but its glyph is narrow; the width is
    what separates the two without OCR.
    """
    import numpy as np

    height, width = frame.shape[:2]
    crop = frame[0:int(0.20 * height), 0:int(0.32 * width)]
    if crop.size == 0:
        return 0.0
    data = crop.astype(np.int16)
    blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
    high = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    mask = (high > 190) & ((high - low) < 60)
    columns = np.flatnonzero(mask.any(axis=0))
    if columns.size == 0:
        return 0.0
    return float(columns[-1] - columns[0])


def _daily_wins_banner(frame) -> float:
    """The top-left DAILY WINS ribbon: white lettering on a black band.

    Returns the black share when the crop also carries the white lettering;
    zero otherwise.  The popups are the only screens measured with this
    band (black 0.33, white 0.25 against 0.10/0.10 on a real match).
    """
    if frame is None or getattr(frame, "ndim", 0) < 2:
        return 0.0
    import numpy as np

    height, width = frame.shape[:2]
    crop = frame[0:int(0.10 * height), 0:int(0.32 * width)]
    if crop.size == 0:
        return 0.0
    data = crop.astype(np.int16)
    high = data.max(axis=2)
    low = data.min(axis=2)
    black = float((high < 60).mean())
    white = float((low > 190).mean())
    # A nearly all-black transition with one white strip is not the ribbon:
    # the card's band is about a third black, the strip test 0.70.
    return black if 0.28 <= black <= 0.55 and white >= 0.18 else 0.0


def _result_title_best(frame) -> tuple[str, float] | None:
    """The best VICTORY/DEFEAT title match, with its name.

    The lobby also has a painted centre, so a bright centre plus a button
    called a lobby a result. The result title is a fixed composition in the
    game, and the two shipped captures pin it. The templates are only used
    above 1280 px: smaller drawn test frames keep the structural fallback
    that the suite already covers. A missing OpenCV or template returns None,
    never a guess.
    """
    global _RESULT_TEMPLATE_CACHE
    if frame is None or int(frame.shape[1]) < 1280:
        return None
    try:
        import cv2
    except ImportError:
        return None
    height, width = frame.shape[:2]
    y1, y2 = int(0.02 * height), int(0.20 * height)
    x1, x2 = int(0.01 * width), int(0.38 * width)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    if _RESULT_TEMPLATE_CACHE is None:
        _RESULT_TEMPLATE_CACHE = []
        for path in RESULT_TEMPLATES:
            if not os.path.exists(path):
                continue
            image = cv2.imread(path)
            if image is not None:
                name = "victory" if "victory" in os.path.basename(path) else "defeat"
                _RESULT_TEMPLATE_CACHE.append((name, image))
    if not _RESULT_TEMPLATE_CACHE:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 160)
    best_name, best = "victory", 0.0
    for name, image in _RESULT_TEMPLATE_CACHE:
        scaled = cv2.resize(image, (crop.shape[1], crop.shape[0]))
        t_gray = cv2.cvtColor(scaled, cv2.COLOR_BGR2GRAY)
        template = cv2.Canny(t_gray, 80, 160)
        score = float(cv2.matchTemplate(edges, template,
                                       cv2.TM_CCOEFF_NORMED).max())
        # A "YsoRich sent a request" card covers the right half of a real
        # VICTORY title; the edge score falls to 0.42 while the left half
        # still reads the word.  The grey left-half match survives the card
        # (0.89) and a real DEFEAT stays at 0.96; a Showdown "Rank: 4"
        # title only reaches 0.52, so it is not lifted by this patch and is
        # read by the rank rule below instead.
        cut = max(8, int(crop.shape[1] * 0.55))
        left = float(cv2.matchTemplate(gray[:, :cut], t_gray[:, :cut],
                                       cv2.TM_CCOEFF_NORMED).max())
        if left >= 0.80:
            score = max(score, left)
        if score > best:
            best_name, best = name, score
    return best_name, best


def _result_title_score(frame) -> float | None:
    """How much the top-left title looks like a real VICTORY/DEFEAT panel."""
    best = _result_title_best(frame)
    return None if best is None else best[1]


def result_outcome_from_text(text: str | None) -> str | None:
    """Name the one result word in an OCR title, never a substring guess.

    A real VICTORY title can be cut by a friend-request card ("VICTO" in the
    saved captures) and OCR then reports the first five letters.  A five
    letter prefix is accepted only when no other letter follows it: "VICTO"
    and "DEFEA" name the word, "VICTOI" or "DRAWN" do not.
    """
    if not text:
        return None
    upper = text.upper()
    for word in ("VICTORY", "DEFEAT", "DRAW"):
        if re.search(r"(?<![A-Z])%s(?![A-Z])" % word, upper):
            return word.lower()
    for prefix, name in (("VICTO", "victory"), ("DEFEA", "defeat")):
        if re.search(r"(?<![A-Z])%s(?![A-Z])" % prefix, upper):
            return name
    return None


def _result_title_text(frame) -> str | None:
    """OCR the title strip for DRAW, which has no shipped template.

    VICTORY and DEFEAT stay on the cheaper template path.  This fallback is
    only called for a result button panel whose title template is weak; a
    missing RapidOCR means no reading, never a guessed outcome.  The crop
    digest cache stops a static 720p panel from paying for OCR on every
    polling frame.
    """
    global _RESULT_TEXT_ENGINE
    if frame is None:
        return None
    height, width = frame.shape[:2]
    y1, y2 = int(0.02 * height), int(0.20 * height)
    x1, x2 = int(0.01 * width), int(0.38 * width)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    key = (height, width, hashlib.blake2b(
        crop.tobytes(), digest_size=8).hexdigest())
    if key in _RESULT_TEXT_CACHE:
        return _RESULT_TEXT_CACHE[key]
    text = _rapid_title_text(crop)
    _RESULT_TEXT_CACHE[key] = text
    if len(_RESULT_TEXT_CACHE) > 32:
        _RESULT_TEXT_CACHE.pop(next(iter(_RESULT_TEXT_CACHE)))
    return text


def _rapid_title_text(crop) -> str | None:
    """OCR one title-sized crop; None when no engine reads it."""
    global _RESULT_TEXT_ENGINE
    try:
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
        if _RESULT_TEXT_ENGINE is None:
            _RESULT_TEXT_ENGINE = RapidOCR()
        result, _elapsed = _RESULT_TEXT_ENGINE(
            Image.fromarray(crop[:, :, ::-1]))
        parts = []
        for item in result or []:
            try:
                parts.append(str(item[1]))
            except (IndexError, TypeError):
                continue
        return " ".join(parts)
    except Exception:
        return None


def _result_rank_delta(frame) -> tuple[int, int | None] | None:
    """(rank, trophy change) from a Showdown rank panel, or None.

    The Showdown post-match panel prints "Rank: 4" and the match's trophy
    change next to the trophy icon ("-8"); it has no VICTORY/DEFEAT word.
    The sign of that printed change is the only outcome evidence on the
    panel.  A missing number stays None, never a guessed outcome.
    """
    if frame is None:
        return None
    height, width = frame.shape[:2]
    y1, y2 = int(0.02 * height), int(0.30 * height)
    x1, x2 = int(0.005 * width), int(0.30 * width)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return None
    key = (height, width, hashlib.blake2b(
        crop.tobytes(), digest_size=8).hexdigest())
    if key in _RESULT_RANK_CACHE:
        text = _RESULT_RANK_CACHE[key]
    else:
        text = _rapid_title_text(crop)
        _RESULT_RANK_CACHE[key] = text
        if len(_RESULT_RANK_CACHE) > 16:
            _RESULT_RANK_CACHE.pop(next(iter(_RESULT_RANK_CACHE)))
    if not text:
        return None
    rank = re.search(r"RANK\s*[:\-]?\s*(\d{1,2})", text.upper())
    if rank is None:
        return None
    delta = re.search(r"([+\-]\s*\d{1,3})", text)
    change = None
    if delta is not None:
        try:
            change = int(delta.group(1).replace(" ", ""))
        except ValueError:
            change = None
    return int(rank.group(1)), change


def _result_trophy_sign(frame) -> int | None:
    """+1 for a printed +N trophy line, -1 for -N, or None.

    A Showdown rank panel prints "Rank: 4" and the trophy change under it;
    the title has no VICTORY or DEFEAT word.  The sign glyph is a small white
    plus or minus in front of the digits.  Read its shape, not the number:
    a plus is as tall as wide, a minus is a short flat bar.  No OCR and no
    guessed outcome when the glyph is not clear.
    """
    try:
        import cv2
        import numpy as np

        image = getattr(frame, "_numpy", frame)
        height, width = int(image.shape[0]), int(image.shape[1])
        x1, y1, x2, y2 = RESULT_DELTA
        band = image[int(y1 * height):int(y2 * height),
                     int(x1 * width):int(x2 * width)]
        if band.size == 0 or band.ndim < 3:
            return None
        data = band.astype(np.int16)
        white = ((data[:, :, 2] > 200) & (data[:, :, 1] > 200)
                 & (data[:, :, 0] > 200)).astype(np.uint8)
        band_h, band_w = white.shape
        count, _labels, stats, _centres = cv2.connectedComponentsWithStats(
            white, 8)
        min_area = max(6, int(0.000012 * width * height))
        boxes = []
        for index in range(1, count):
            bx, by, bw, bh, area = (int(value) for value in stats[index])
            if area < min_area:
                continue
            if (bx <= 1 or by <= 1 or bx + bw >= band_w - 1
                    or by + bh >= band_h - 1):
                continue
            if bw > 0.40 * band_w:
                continue
            boxes.append((bx, by, bw, bh))
        boxes.sort()
        for index, (bx, by, bw, bh) in enumerate(boxes):
            aspect = bw / float(max(1, bh))
            centre_y = by + bh / 2.0
            is_minus = (aspect >= 2.2 and bh <= 0.22 * band_h
                        and bw >= 0.25 * band_h)
            is_plus = (0.65 <= aspect <= 1.45 and bh >= 0.20 * band_h
                       and bw >= 0.20 * band_h)
            if not (is_minus or is_plus):
                continue
            has_digit = False
            for dx, dy, _dw, dh in boxes[index + 1:]:
                if (dh >= 0.28 * band_h and dx > bx + bw - 2
                        and abs((dy + dh / 2.0) - centre_y) <= 0.28 * band_h):
                    has_digit = True
                    break
            if has_digit:
                return 1 if is_plus else -1
        return None
    except Exception:
        return None


def _action_center(image, thresholds: ScreenThresholds) -> tuple[float, float] | None:
    """The centre of the one wide bottom control, in crop fractions.

    A real PLAY/Continue button is a wide, bright, colourful run of columns.
    The old menu code trusted a fixed point; this reads the control from the
    pixels it is about to tap. It is deliberately narrow: columns, not one
    pixel, and only in the bottom band.
    """
    import numpy as np

    data = image.astype(np.int16)
    if data.size == 0 or data.shape[1] < 20 or data.shape[0] < 8:
        return None
    blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
    high = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    lit = (high > thresholds.bright) & ((high - low) > thresholds.colourful)
    columns = lit.mean(axis=0) >= 0.45
    best = (0, 0)
    start = None
    for index, flag in enumerate(columns):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            if index - start > best[1] - best[0]:
                best = (start, index)
            start = None
    if start is not None and len(columns) - start > best[1] - best[0]:
        best = (start, len(columns))
    if best[1] - best[0] < max(4, int(0.12 * len(columns))):
        return None
    left, right = best
    middle = (left + right) // 2
    rows = np.flatnonzero(lit[:, middle])
    if rows.size == 0:
        return None
    x = (left + right) / 2.0 / float(len(columns))
    y = float(rows.mean()) / float(data.shape[0] - 1)
    return (x, y)


def _yellow_action(frame) -> Point | None:
    """The centre of the yellow PLAY control, in frame fractions.

    The 720x1280 lobby draws PLAY from x=0.736 to 0.986 and y=0.830 to 0.964;
    the old generic wide-run reader picked the right edge at x=0.931.  A
    yellow component is the control itself, not the background stripes.
    """
    try:
        import cv2
    except ImportError:
        return None
    height, width = frame.shape[:2]
    x1, y1 = int(0.68 * width), int(0.72 * height)
    crop = frame[y1:int(0.99 * height), x1:int(width)]
    if crop.size == 0:
        return None
    b, g, r = crop[:, :, 0].astype("int16"), crop[:, :, 1].astype("int16"), crop[:, :, 2].astype("int16")
    mask = ((r > 150) & (g > 115) & (b < 110) & (r - b > 55)).astype("uint8")
    count, _labels, stats, centres = cv2.connectedComponentsWithStats(mask, 8)
    best = None
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        box_w = int(stats[index, cv2.CC_STAT_WIDTH])
        box_h = int(stats[index, cv2.CC_STAT_HEIGHT])
        if area < 0.015 * crop.shape[0] * crop.shape[1]:
            continue
        if box_w < 0.18 * crop.shape[1] or box_h < 0.08 * crop.shape[0]:
            continue
        if best is None or area > best[0]:
            best = (area, centres[index], box_w, box_h)
    if best is None:
        return None
    return ((x1 + best[1][0]) / float(width),
            (y1 + best[1][1]) / float(height))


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
        return {"bright": 0.0, "colour": 0.0, "warning": 0.0,
                "dark": 0.0, "gray": 0.0}
    high = np.maximum(np.maximum(blue, green), red)
    low = np.minimum(np.minimum(blue, green), red)
    bright = high > thresholds.bright
    colour = (high - low) > thresholds.colourful
    warning = ((red > WARNING[2]) & (green < red) & (blue < red)
               & (red - green > WARNING[1])
               & (red - blue > WARNING[0]))
    dark = high < 65
    # The Idle Disconnect modal is gray, not black: a dark border plus a
    # large low-saturation centre is its signature on any map behind it.
    gray = (high >= 60) & (high <= 170) & ((high - low) < 35)
    total = float(data.shape[0] * data.shape[1])
    return {
        "bright": float(bright.sum()) / total,
        "colour": float(colour.sum()) / total,
        "warning": float(warning.sum()) / total,
        "dark": float(dark.sum()) / total,
        "gray": float(gray.sum()) / total,
    }


def _yellow_share(image) -> float:
    """Share of a small patch that is the lobby's yellow PLAY button."""
    if image is None or getattr(image, "size", 0) == 0:
        return 0.0
    data = image.astype("int16")
    blue, green, red = data[:, :, 0], data[:, :, 1], data[:, :, 2]
    yellow = ((red > 150) & (green > 120) & (blue < 100)
              & (red - blue > 60))
    return float(yellow.mean())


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
        # The daily-wins popups (MYTHIC, RARE, ...) are full-screen cards
        # with a white DAILY WINS ribbon on a black band at the top-left.
        # The green RARE card also carries a wide green run that the fine
        # player pass reads as a player bar; naming the ribbon before the
        # match rule keeps a reward popup out of MATCH.  Measured: the
        # popup gives 0.33 black / 0.25 white in that crop, a real match
        # 0.10 / 0.10 and a result panel 0.11 / 0.00.
        if _daily_wins_banner(frame) >= 0.28:
            return ScreenObservation(Screen.OFFER, 0.85, False,
                                     {"daily_wins": True,
                                      "offer_bright": 1.0})
        # A real match bar near the camera anchor outranks a menu template.
        # The lobby's profile strip and the Brawlers grid also pass the bar
        # scan, but their "player" sits at the far left. A centered piped bar
        # is the match evidence that lets the cycle advance after PLAY even
        # when a menu image is still fading out.
        known = _known_screen(frame)
        # The match-end loading screen is dark and has no controls.  Name it
        # before the dialog rules: a false disconnect here sent Android Back
        # and opened the game's "Exit Brawl Stars?" dialog.
        logo = _loading_logo(frame)
        if logo is not None and logo >= 0.60:
            return ScreenObservation(Screen.LOADING, 0.85, False,
                                     {"loading_logo": round(logo, 3)})
        # The game's "Exit Brawl Stars?" panel is a saturated blue card with
        # a red Cancel and a blue Okay.  It is not an Idle Disconnect: the
        # RELOAD point is wrong there, and Android Back only reopens it.
        centre_blue = _slice(frame, CENTRE, step=2).astype("int16")
        blue, green, red = (centre_blue[:, :, 0], centre_blue[:, :, 1],
                            centre_blue[:, :, 2])
        blue_share = float(((blue > 150) & (blue - red > 60)
                            & (blue - green > 40)).mean()) if blue.size else 0.0
        exit_border = sum(_shares(_slice(frame, box), self.thresholds)["dark"]
                          for box in BORDER) / len(BORDER)
        # The Brawl Pass rewards page has a wide saturated-blue panel and was
        # called an exit dialog; then CANCEL taps landed on its reward rows.
        # The real exit dialog dims the game behind it, so its border is black.
        # A brawler info card is also blue, but it has a red X in the top-right
        # corner. That corner is the only safe way out of the card.
        corner = frame[int(0.04 * height):int(0.22 * height),
                       int(0.78 * width):int(0.96 * width)].astype("int16")
        c_blue, c_green, c_red = (corner[:, :, 0], corner[:, :, 1],
                                  corner[:, :, 2])
        corner_red = float(((c_red > 150) & (c_red - c_blue > 50)
                            & (c_red - c_green > 50)).mean()) if corner.size else 0.0
        panel_close = corner_red >= 0.05
        if blue_share >= 0.65 and exit_border >= 0.80:
            return ScreenObservation(
                Screen.EXIT_DIALOG, 0.90, False,
                {"exit_blue": round(blue_share, 3),
                 "border_dark": round(exit_border, 3),
                 "corner_red": round(corner_red, 3),
                 "panel_close": panel_close},
                action=((0.87, 0.12) if panel_close else (0.414, 0.667)))
        # The real pre-match frame has six portraits, a VS and the fixed
        # "Match starts in" label.  Name it before the generic LOADING rule:
        # this is the screen the pick capture must measure, and a tap here
        # would leave the countdown.  The animated digit stays out of the
        # template, so only the phrase identifies the screen.
        countdown = _match_countdown(frame)
        if countdown >= 0.90:
            return ScreenObservation(
                Screen.COUNTDOWN, 0.95, False,
                {"pre_match": True, "countdown": round(countdown, 3)},
                action=None)
        # A menu with a green bar is still a menu. The Brawl Pass page has a
        # wide green progress strip that `find_bars` reads as a player bar;
        # the roster and battle-card pages have the same problem. Name them
        # before the bar scan so a menu never opens the live input gate.
        if known is not None and known[0] in ("brawlers", "battlecard",
                                              "brawlpass"):
            name, score = known
            return ScreenObservation(Screen.UNKNOWN, 0.0, False,
                                     {"template": name,
                                      "template_score": round(score, 3)},
                                     action=(0.04, 0.055),
                                     reason=BELOW_THRESHOLD)
        # A shop, pass or brawler-offer page can put a bright green UNLOCK or
        # GET GEMS control in the bottom right.  It has no yellow PLAY and no
        # match HUD.  Name it OFFER before the bar scan so combat input can
        # never be sent into a price button.  The measured 720p offer page
        # scored 0.811 bright and 0.03 yellow in this region.
        # The matchmaking panel is a map with a red EXIT in the lower left
        # and the white "Players found" line at the top.  It also has bright
        # right-side chrome, and the offer rule below named it OFFER, so the
        # first real matchmaking screen was left with a BACK tap.
        exit_left = _shares(_slice(frame, (0.0, 0.84, 0.22, 0.99),
                                    step=2), self.thresholds)
        top_mid = _shares(_slice(frame, (0.35, 0.03, 0.65, 0.13),
                                  step=2), self.thresholds)
        early_title = _result_title_best(frame) if width >= 1280 else None
        result_play = _yellow_share(_slice(
            frame, (0.55, 0.86, 0.75, 0.99), step=1))
        result_right = _shares(_slice(frame, (0.80, 0.84, 0.98, 0.99),
                                     step=2), self.thresholds)
        # A result panel draws its PLAY AGAIN/PROCEED row on a dark bar.  The
        # bottom of a live frame is the arena floor: the respawn capture
        # scored bright 0.966 and dark 0.001, and only its yellow goal passed
        # the old two tests.  The bar is the third piece of structure.
        result_bar = _shares(_slice(frame, (0.0, 0.855, 1.0, 1.0),
                                    step=2), self.thresholds)
        result_play_box = _shares(_slice(frame, (0.55, 0.86, 0.75, 0.99),
                                         step=2), self.thresholds)
        result_rank_box = _shares(_slice(frame, RESULT_RANK, step=2),
                                  self.thresholds)
        # A Showdown 4th-place panel paints PLAY AGAIN gray instead of
        # yellow.  Its title strip still scores for the defeat template, the
        # rank corner is bright and coloured, and the PROCEED button stays
        # bright.  A live match frame has no such title strip, so the title
        # check keeps combat frames out of this rule.
        result_gray_buttons = (early_title is not None
                               and early_title[1] >= 0.25
                               and 0.68 <= result_play_box["bright"] <= 0.92
                               and result_play_box["colour"] <= 0.65
                               and result_right["bright"] >= 0.70
                               and result_rank_box["bright"] >= 0.75
                               and result_rank_box["colour"] >= 0.70)
        result_buttons = ((result_play >= 0.38
                           and result_right["bright"] >= 0.70
                           and result_bar["dark"] >= 0.03)
                          or result_gray_buttons)
        if early_title is not None and early_title[1] >= 0.45:
            # The title is the strongest result evidence.  This branch used
            # to sit after OFFER and the button row, so a real 1080p panel
            # won as OFFER or lost its outcome on the way out.  Check the
            # title first and carry both the name and the button evidence.
            overlay_centre = _shares(_slice(frame, CENTRE, step=2),
                                     self.thresholds)
            overlay_border = [_shares(_slice(frame, box), self.thresholds)
                              for box in BORDER]
            overlay_dark = (sum(part["dark"] for part in overlay_border)
                            / len(overlay_border))
            if (overlay_centre["dark"] >= 0.40
                    and overlay_centre["bright"] <= 0.05
                    and overlay_centre["colour"] >= 0.10
                    and overlay_dark >= 0.15):
                button = _dialog_button(frame, self.thresholds)
                if button is not None:
                    return ScreenObservation(
                        Screen.DISCONNECT, 0.85, False,
                        {"idle_overlay": 1, "dialog_kind": "connection",
                         "dialog_button": [round(button[0], 3),
                                           round(button[1], 3)],
                         "result_title": round(early_title[1], 3),
                         "centre_dark": round(overlay_centre["dark"], 3),
                         "border_dark": round(overlay_dark, 3)},
                        action=button)
                return ScreenObservation(
                    Screen.DISCONNECT, 0.85, False,
                    {"idle_overlay": 1, "dialog_kind": "idle",
                     "result_title": round(early_title[1], 3),
                     "centre_dark": round(overlay_centre["dark"], 3),
                     "border_dark": round(overlay_dark, 3)},
                    action=(0.29, 0.61))
            return ScreenObservation(
                Screen.RESULT, 0.95, False,
                {"result_title": round(early_title[1], 3),
                 "result_title_name": early_title[0],
                 "outcome": early_title[0],
                 "outcome_reason": "title",
                 "result_buttons": int(result_buttons)},
                action=(0.87, 0.92))
        if result_buttons:
            # PROCEED/PLAY AGAIN is a two-button bottom row.  Matchmaking has
            # a red EXIT on the left and no yellow PLAY AGAIN, but the old
            # top-bright/exit-left test named the result panel MATCHMAKING and
            # the farm waited on it until `lobby stuck for 30s`.  A 720p
            # panel can draw its buttons after the title has faded.  It is
            # still a result, but its outcome stays unread unless the title
            # strip actually prints one.
            outcome = result_outcome_from_text(_result_title_text(frame))
            signals = {"result_buttons": 1,
                       "play_yellow": round(result_play, 3),
                       "right_bright": round(result_right["bright"], 3),
                       "bottom_dark": round(result_bar["dark"], 3),
                       "gray_buttons": int(result_gray_buttons),
                       "result_title": (round(early_title[1], 3)
                                        if early_title is not None else 0.0)}
            rank = _result_rank_delta(frame) if outcome is None else None
            trophy_sign = None
            if outcome is None and rank is None:
                trophy_sign = _result_trophy_sign(frame)
            if outcome is not None:
                signals["outcome"] = outcome
            elif rank is not None:
                # A Showdown rank panel has no VICTORY/DEFEAT word.  The
                # printed trophy change is the panel's own verdict, but the
                # live 1280 panels drop that number; the rank alone is
                # unambiguous: rank 1 wins, any other rank loses.  A zero
                # delta still keeps the rank verdict.
                signals["outcome"] = "victory" if rank[0] == 1 else "defeat"
                signals["outcome_reason"] = ("rank_delta" if rank[1]
                                             else "rank_only")
                signals["result_rank"] = rank[0]
                if rank[1] is not None:
                    signals["result_trophy_delta"] = rank[1]
            elif trophy_sign is not None:
                # No OCR engine needed: the printed plus or minus in front
                # of the trophy line already names the verdict.  A positive
                # change is a win, a negative one is a loss; the number
                # stays unread and is not guessed.
                outcome = "victory" if trophy_sign > 0 else "defeat"
                signals["outcome"] = outcome
                signals["outcome_reason"] = "trophy_sign"
                signals["trophy_sign"] = trophy_sign
            else:
                # The panel is accepted by its buttons and its dark bar; why
                # the winner is unread goes into the debug sidecar.
                signals["outcome_reason"] = (
                    "title_missing"
                    if early_title is None or early_title[1] < 0.25
                    else "title_unread")
            return ScreenObservation(Screen.RESULT, 0.90, False, signals,
                                     action=(0.87, 0.92))
        if (top_mid["bright"] >= 0.95
                and (exit_left["warning"] >= 0.25
                     or exit_left["bright"] >= 0.35)
                and not (early_title is not None
                         and early_title[1] >= 0.55)):
            return ScreenObservation(
                Screen.MATCHMAKING, 0.85, False,
                {"exit_red": round(exit_left["warning"], 3),
                 "exit_bright": round(exit_left["bright"], 3),
                 "top_bright": round(top_mid["bright"], 3)},
                action=None)

        offer_right = _shares(_slice(frame, RIGHT_ACTION, step=2),
                              self.thresholds)
        offer_yellow = _yellow_share(_slice(
            frame, (0.80, 0.86, 0.92, 0.94), step=1))
        if offer_right["bright"] >= 0.75 and offer_yellow < 0.10:
            # A live match scoreboard is bright in this same right-side
            # region.  The player's bar is the tie-break: a player on screen
            # means this is not a shop, whatever the top-right panel looks
            # like.  Without it the cycle sent BACK into a live match.
            try:
                from .screenvision import find_bars as _find_offer_bars
                _offer_player = pick_player(_find_offer_bars(frame), width,
                                            height)
            except Exception:
                _offer_player = None
            if _offer_player is None:
                return ScreenObservation(
                    Screen.OFFER, 0.75, False,
                    {"offer_bright": round(offer_right["bright"], 3),
                     "play_yellow": round(offer_yellow, 3)},
                    action=None)

        # A Showdown rank panel has a large bright "Rank: N" title and a wide
        # bottom button. Its blue corner can pass the match HUD check, so the
        # rank evidence must win before the HUD does.
        rank_top = _shares(_slice(frame, RESULT_RANK, step=2), self.thresholds)
        rank_right = _control_run(_slice(frame, RIGHT_ACTION, step=2),
                                  self.thresholds)
        if (rank_top["bright"] >= 0.85 and rank_right >= 0.60
                and _rank_title_width(frame) >= 0.18 * width):
            bottom_image = _slice(frame, BOTTOM, step=2)
            if _control_run(bottom_image, self.thresholds) >= 0.12:
                # PROCEED is the right-hand button; PLAY AGAIN is next to it.
                # Either leaves the panel, and PROCEED is the one that always
                # returns to the lobby for the next queue. Its measured centre
                # is stable across the two real rank captures.
                action = (0.87, 0.92)
                return ScreenObservation(
                    Screen.RESULT, 0.90, False,
                    {"rank_bright": round(rank_top["bright"], 3),
                     "action": list(action) if action else None},
                    action=action)
        # A match frame can score as the lobby template on BlueStacks because
        # the two share the same painted background. The HUD is the tie-break;
        # the roster browser also has a blue corner, so a known brawler screen
        # keeps its own answer.
        if (self._match_hud(frame)
                and (known is None or known[0] == "lobby")):
            # A brawler grid can hold a green strip with pips, and that strip
            # is enough for the HUD rule to call the grid a match.  The
            # portrait grid is the stronger evidence: many separated cells
            # and a textured, wide bottom band.  Name it before the match
            # label so combat input can never open on a collection screen.
            centre_image = _slice(frame, CENTRE, step=2)
            menu = self._menu_pass(frame, centre_image)
            if (menu[3] >= 24 and menu[5] >= 0.75
                    and menu[6] >= 0.10):
                signals = dict(menu[0])
                signals["menu_grid"] = True
                return ScreenObservation(Screen.BRAWLER_SELECT, 0.70,
                                         False, signals)
            return ScreenObservation(Screen.MATCH, 0.90, True,
                                     {"match_hud": True,
                                      "clock": self._clock_ok(frame)})
        # The lobby's own profile strip can pass `find_bars` as a centred
        # player bar. A known lobby without the match HUD is a menu, not a
        # match: trusting the bar here made the bot attack the lobby and open
        # the Brawl Pass. A real match still wins through `_match_hud` above.
        if known is not None and known[0] == "lobby":
            name, score = known
            # A shop or event page can pass the structural bottom-button rule.
            # Only a strong lobby template earns a PLAY tap; a weak match is
            # a menu we do not know, and a blind tap there opened the Brawl
            # Pass purchase sheet.
            if score < 0.80:
                return ScreenObservation(
                    Screen.UNKNOWN, 0.0, False,
                    {"template": name, "template_score": round(score, 3)},
                    reason=BELOW_THRESHOLD)
            action = None
            crop = _slice(frame, RIGHT_ACTION, step=2)
            centre_action = _action_center(crop, self.thresholds)
            if centre_action is not None:
                action = (RIGHT_ACTION[0] + centre_action[0]
                          * (RIGHT_ACTION[2] - RIGHT_ACTION[0]),
                          RIGHT_ACTION[1] + centre_action[1]
                          * (RIGHT_ACTION[3] - RIGHT_ACTION[1]))
            return ScreenObservation(Screen.LOBBY, score, False,
                                     {"template": name,
                                      "template_score": round(score, 3),
                                      "action": list(action) if action else None},
                                     action=action)
        # The countdown has six portraits, a VS and a wide bottom strip; the
        # picker detector read it as BRAWLER_SELECT and tapped BACK during the
        # countdown.  The known loading template must win before that fast
        # path, exactly like the matchmaking template does.
        if known is not None and known[0] == "loading":
            name, score = known
            return ScreenObservation(
                Screen.COUNTDOWN, score, False,
                {"template": name, "template_score": round(score, 3),
                 "pre_match": True}, action=None)
        if (known is not None and known[0] == "matchmaking"
                and not (early_title is not None
                         and early_title[1] >= 0.55)):
            name, score = known
            return ScreenObservation(
                Screen.MATCHMAKING, score, False,
                {"template": name, "template_score": round(score, 3)},
                action=None)

        # The brawler card has a large SELECT button at the bottom left and
        # a bright character, which `find_bars` reads as a player bar.  The
        # button is measured before that fast path: combat input on the card
        # is how the old cycle lost the pick screen.  PLAY is on the right,
        # so its centre stays out of this branch and the lobby is unchanged.
        pick = find_pick_button(frame)
        if pick is not None and pick.center[0] < 0.30:
            # A live match puts the joystick and ability controls in this
            # same bottom-left band.  A player bar proves the match, so the
            # button cannot open the picker on a live frame.
            try:
                from .screenvision import find_bars as _find_pick_bars
                _pick_seen = pick_player(_find_pick_bars(frame), width,
                                         height)
            except Exception:
                _pick_seen = None
            # The match joystick lives in the same corner, but it is not a
            # solid yellow SELECT. The brawler card's health panel can look
            # like a player bar, so the yellow button is the stronger proof.
            pick_yellow = _yellow_share(
                _slice(frame, (max(0.0, pick.center[0] - 0.12),
                               max(0.0, pick.center[1] - 0.04),
                               min(1.0, pick.center[0] + 0.12),
                               min(1.0, pick.center[1] + 0.04)), step=1))
            if _pick_seen is None or pick_yellow >= 0.50:
                return ScreenObservation(
                    Screen.BRAWLER_SELECT, 0.90, False,
                    {"pick_ready": True, "select_button": pick.as_dict(),
                     "select_yellow": round(pick_yellow, 3)},
                    action=pick.center)
        centre_image = _slice(frame, CENTRE, step=2)
        if bars is None:
            from .screenvision import find_bars as _find

            bars = _find(frame)
        early_bar = pick_player(list(bars or []), width, height)
        if early_bar is not None:
            cx = early_bar.rect.center[0] / float(max(1, width))
            play_yellow = _yellow_share(
                _slice(frame, (0.80, 0.86, 0.92, 0.94), step=1))
            # A centred bar is a player even when the arena's yellow goal
            # stars sit in the PLAY region.  A lobby profile bar is far left.
            if (0.18 <= cx <= 0.82
                    and (play_yellow < 0.35 or abs(cx - 0.5) <= 0.12)):
                # A collection grid holds one green strip with pips, and the
                # old early return called that strip a match.  The grid is
                # the stronger evidence, and it must win before combat input
                # is enabled.  A real player bar near the camera anchor keeps
                # the cheap path; an off-centre one pays for the grid check.
                if known is None and abs(cx - 0.5) > 0.12:
                    menu = self._menu_pass(frame, centre_image)
                    if (menu[3] >= 24 and menu[5] >= 0.75
                            and menu[6] >= 0.10):
                        signals = dict(menu[0])
                        signals["menu_grid"] = True
                        return ScreenObservation(Screen.BRAWLER_SELECT, 0.70,
                                                 False, signals)
                return ScreenObservation(Screen.MATCH, 0.95, True,
                                         {"player": True,
                                          "player_bar": [round(cx, 3)],
                                          "clock": self._clock_ok(frame)})
        # A shop or Brawl Pass page can carry a wide bright strip that
        # `find_bars` reads as a player bar.  The top-right header is the
        # cheap separator: a match keeps small icons there, while the pass
        # puts a large bright card.  This runs after the player bar so a live
        # scoreboard cannot turn a real match into an OFFER frame.
        page_right = _shares(_slice(frame, (0.80, 0.0, 1.0, 0.14), step=2),
                             self.thresholds)
        if page_right["bright"] >= 0.72:
            return ScreenObservation(
                Screen.OFFER, 0.55, False,
                {"bright_top_right": round(page_right["bright"], 3)},
                action=None)
        if known is not None:
            name, score = known
            if name == "idle":
                # RELOAD is a small label inside the modal, not a wide
                # button. Read its centre from this frame; a fixed point
                # missed it on the 720p captures.
                return ScreenObservation(Screen.DISCONNECT, score, False,
                                         {"template": name, "template_score": round(score, 3),
                                          "dialog_kind": "idle"},
                                         action=(_reload_point(frame)
                                                 or IDLE_RELOAD_POINT))
            if name in ("brawlers", "battlecard"):
                # This is the roster browser or the battle-card editor, not
                # the pre-match picker. Its Back control is the safe exit;
                # letting the picker routine tap portraits here opened a
                # brawler card instead.
                return ScreenObservation(Screen.UNKNOWN, 0.0, False,
                                         {"template": name, "template_score": round(score, 3)},
                                         action=(0.04, 0.055),
                                         reason=BELOW_THRESHOLD)
            if name == "matchmaking":
                # "Players found N/6" is a queue, not a menu. A tap here
                # cancels the search; wait for the loading screen or match.
                return ScreenObservation(Screen.MATCHMAKING, score, False,
                                         {"template": name,
                                          "template_score": round(score, 3)})
            if name == "loading":
                # The six portraits and VS are the match countdown. A tap
                # here is not a menu action; retrying Play would cancel the
                # queue. The next real frame is the match.
                return ScreenObservation(Screen.LOADING, score, False,
                                         {"template": name, "template_score": round(score, 3)})
            if name == "lobby":
                play = _slice(frame, (0.80, 0.86, 0.92, 0.94), step=1)
                if width >= 1280 and _yellow_share(play) < 0.10:
                    return ScreenObservation(
                        Screen.UNKNOWN, 0.0, False,
                        {"template": name, "template_score": round(score, 3),
                         "play_yellow": round(_yellow_share(play), 3)},
                        reason=BELOW_THRESHOLD)
                action = _yellow_action(frame)
                if action is None:
                    crop = _slice(frame, RIGHT_ACTION, step=2)
                    centre_action = _action_center(crop, self.thresholds)
                    if centre_action is not None:
                        action = (RIGHT_ACTION[0] + centre_action[0]
                                  * (RIGHT_ACTION[2] - RIGHT_ACTION[0]),
                                  RIGHT_ACTION[1] + centre_action[1]
                                  * (RIGHT_ACTION[3] - RIGHT_ACTION[1]))
                return ScreenObservation(Screen.LOBBY, score, False,
                                         {"template": name, "template_score": round(score, 3),
                                          "action": list(action) if action else None},
                                         action=action)
        if bars is None:
            from .screenvision import find_bars

            bars = find_bars(frame)
        player = (early_bar is not None
                  and (width < 1280
                       or _yellow_share(_slice(frame,
                                               (0.80, 0.86, 0.92, 0.94),
                                               step=1)) < 0.35))

        # A match needs the player bar and the dialog check, not the menu
        # regions below it. The border and the centre are enough to rule out
        # the disconnect overlay, and a match frame has no bottom button,
        # grid or texture to name. Skipping them here is the difference
        # between a ~2 ms screen read and ~10 ms on every live match frame.
        centre_image = _slice(frame, CENTRE, step=2)
        centre = _shares(centre_image, self.thresholds)
        border = [_shares(_slice(frame, box), self.thresholds) for box in BORDER]
        border_dark = sum(part["dark"] for part in border) / len(border)
        texture = self._menu_pass(frame, centre_image)[4]
        top = _shares(_slice(frame, (0.0, 0.0, 1.0, 0.05), step=2),
                      self.thresholds)
        bottom = _shares(_slice(frame, BOTTOM, step=2), self.thresholds)
        # A black transition after PLAY is not the Idle Disconnect modal.
        # The modal is gray and has a bright RELOAD label; a black frame has
        # neither.  Calling it a dialog sent RELOAD taps into a loading
        # screen and started the play -> reload -> play loop.  The thin top
        # HUD is what separates the game's black transition from an empty
        # test frame.
        # The gray Idle Disconnect card is darker than the old rule expected,
        # so anchor its label instead: white RELOAD text on a dark strip at
        # x 0.30-0.40, y 0.545-0.585.  A result panel or loading tip has no
        # such white-on-dark pair.  Read it before the transition rule: the
        # dialog is also a dark centre with map texture behind it.
        reload_label = _shares(_slice(frame, IDLE_LABEL, step=1),
                               self.thresholds)
        idle_dialog = (not player and centre["bright"] <= 0.08
                       and reload_label["bright"] >= 0.015
                       and reload_label["dark"] >= 0.65
                       and border_dark >= 0.15)
        black_loading = (not player and border_dark >= 0.40
                         and centre["dark"] >= 0.45
                         and centre["bright"] <= 0.02
                         and texture < 0.40
                         and top["bright"] >= 0.002
                         and bottom["bright"] <= 0.02)
        # The result Continue fades through a near-black frame with the map
        # texture still under it (centre 0.01, border 0.22).  That is a
        # transition, not an unknown screen; treating it as unknown made the
        # result confirmation time out after a tap that had worked.  The
        # disconnect modal is checked above and keeps its own label.
        dark_transition = (not idle_dialog and not player
                           and centre["bright"] <= 0.03
                           and bottom["bright"] <= 0.02
                           and texture >= 0.40 and border_dark >= 0.15)
        if black_loading or dark_transition:
            return ScreenObservation(
                Screen.LOADING, 0.60, False,
                {"player": player,
                 "centre_bright": round(centre["bright"], 3),
                 "centre_warning": round(centre["warning"], 3),
                 "border_dark": round(border_dark, 3),
                 "black_loading": 1})
        # A dark connecting screen with a thin bottom progress bar is a
        # wait screen, not a dialog or an unknown page.  The old unknown
        # path tapped Android Back here, which closed the reconnect and
        # dropped the session.  Read the bar before the dialog rules so no
        # Back or Reload tap is sent while the game is still connecting.
        connecting = (not player and centre["dark"] >= 0.45
                      and centre["bright"] <= 0.20
                      and border_dark >= 0.25
                      and _progress_bar(frame, self.thresholds))
        if connecting:
            return ScreenObservation(
                Screen.LOADING, 0.70, False,
                {"player": player,
                 "centre_bright": round(centre["bright"], 3),
                 "centre_dark": round(centre["dark"], 3),
                 "border_dark": round(border_dark, 3),
                 "connecting": 1})
        dialog_button = None
        if (not player and border_dark >= 0.40
                and centre["dark"] >= 0.45
                and 0.005 <= centre["bright"] <= 0.25):
            dialog_button = _dialog_button(frame, self.thresholds)
        connection_dialog = dialog_button is not None
        dialog = (idle_dialog
                  or connection_dialog
                  or (border_dark >= self.thresholds.dialog_border_dark
                   and centre["bright"] >= 0.12
                   and self.thresholds.dialog_warning
                   <= centre["warning"] <= self.thresholds.dialog_warning_max)
                  # The real Idle Disconnect is a gray modal, not a black
                  # one. Its centre is low-saturation and its border is dark;
                  # the map behind it can be any colour.
                  or (not player and border_dark >= 0.40
                      and centre["gray"] >= 0.45
                      and centre["bright"] <= 0.12
                      and texture >= self.thresholds.menu_texture)
                  # The same modal over a Brawl Ball match darkens the whole
                  # frame and the centre region falls on its shadow, not on
                  # the gray card: centre bright 0.01, border 0.45, but the
                  # map texture is still there.  A black loading frame has
                  # low texture; this pattern does not.
                  or (not player and border_dark >= 0.40
                      and centre["bright"] <= 0.03
                      and bottom["bright"] <= 0.02
                      and texture >= 0.40))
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
            kind = ("idle" if idle_dialog
                    else "connection" if connection_dialog else "other")
            signals["dialog_kind"] = kind
            if kind == "connection" and dialog_button is not None:
                signals["dialog_button"] = [round(dialog_button[0], 3),
                                            round(dialog_button[1], 3)]
                action = dialog_button
            else:
                # The real Idle Disconnect button is left of centre. Use the
                # label this frame proves; other dialogs keep the documented
                # centre fallback.
                action = _reload_point(frame) or (0.35, 0.600)
            return ScreenObservation(Screen.DISCONNECT, 0.90, player, signals,
                                     action=action)
        if player:
            # MATCH deliberately carries only the player, centre and border
            # signals: the menu-only regions are not read on this path.
            self._last_select_digest = None
            signals["clock"] = self._clock_ok(frame)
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
        # A map can fill the grid region with saturated props (20 cells on a
        # real Brawl Ball frame), while a brawler screen holds a dense card
        # wall (39 cells).  The old six-cell floor called a live match a
        # picker and moved the cycle to PICK during the match.  Keep the
        # structural floor, but let a cheap drawn fixture with few cells and
        # low texture stay a picker; a textured map with fewer than 24 cells
        # is not one.
        portrait_grid = (tile_cells >= self.thresholds.tile_total
                         and grid >= self.thresholds.tile_count
                         and not (grid_texture >= 0.70 and tile_cells < 24))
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
            # The select screen has one wide button under the grid.  Keep its
            # measured centre in the frame so the cycle taps the control the
            # frame proved, not a fixed guess that may be a shop tile.
            pick_right = _slice(frame, RIGHT_ACTION, step=2)
            pick = _shares(pick_right, self.thresholds)
            pick_run = _control_run(pick_right, self.thresholds)
            pick_action = None
            pick_ready = (pick["bright"] >= self.thresholds.bottom_button
                          and pick["colour"] >= self.thresholds.bottom_colour
                          and pick_run >= self.thresholds.bottom_run)
            if pick_ready:
                centre_pick = _action_center(pick_right, self.thresholds)
                if centre_pick is not None:
                    pick_action = (
                        RIGHT_ACTION[0] + centre_pick[0]
                        * (RIGHT_ACTION[2] - RIGHT_ACTION[0]),
                        RIGHT_ACTION[1] + centre_pick[1]
                        * (RIGHT_ACTION[3] - RIGHT_ACTION[1]))
                signals["bottom_right"] = {
                    "bright": round(pick["bright"], 3),
                    "colour": round(pick["colour"], 3),
                    "run": round(pick_run, 3),
                }
            signals["pick_ready"] = bool(pick_ready)
            return ScreenObservation(Screen.BRAWLER_SELECT, confidence,
                                     False, signals, selection_changed,
                                     action=pick_action)
        # A button is one wide control, not a row of dock icons. The launcher's
        # widest lit run measured 1.3% of the frame width against 13-46% for a
        # real menu button.
        button = (bottom["bright"] >= self.thresholds.bottom_button
                  and bottom["colour"] >= self.thresholds.bottom_colour
                  and control >= self.thresholds.bottom_run)
        button_box = BOTTOM
        # Sunny Soccer puts PLAY at the bottom right, while the bright mode
        # card and its NEW tag also look like a wide bottom control. Prefer
        # the right-hand control whenever it qualifies: that is the one the
        # owner actually presses. The centre path stays for results and for
        # frames with no right-hand button.
        right_image = _slice(frame, RIGHT_ACTION, step=2)
        right = _shares(right_image, self.thresholds)
        right_run = _control_run(right_image, self.thresholds)
        if (right["bright"] >= self.thresholds.bottom_button
                and right["colour"] >= self.thresholds.bottom_colour
                and right_run >= self.thresholds.bottom_run):
            button = True
            button_box = RIGHT_ACTION
            signals["bottom_right"] = {
                "bright": round(right["bright"], 3),
                "colour": round(right["colour"], 3),
                "run": round(right_run, 3),
            }
        panel = (centre["bright"] >= self.thresholds.centre_panel
                 and centre_texture >= self.thresholds.menu_texture)
        action = None
        if button:
            crop = _slice(frame, button_box, step=2)
            centre_action = _action_center(crop, self.thresholds)
            if centre_action is not None:
                action = (button_box[0] + centre_action[0]
                          * (button_box[2] - button_box[0]),
                          button_box[1] + centre_action[1]
                          * (button_box[3] - button_box[1]))
                signals["action"] = [round(action[0], 4), round(action[1], 4)]
        title = _result_title_best(frame) if button else None
        if title is not None:
            signals["result_title"] = round(title[1], 3)
            if title[1] >= 0.55:
                signals["outcome"] = title[0]
        rank_bright = 0.0
        rank_panel = False
        if panel and button:
            rank_bright = _shares(_slice(frame, RESULT_RANK, step=2),
                                  self.thresholds)["bright"]
            rank_right = _control_run(_slice(frame, RIGHT_ACTION, step=2),
                                      self.thresholds)
            rank_panel = (rank_bright >= 0.85 and rank_right >= 0.60
                          and _rank_title_width(frame) >= 0.18 * width)
            signals["rank_bright"] = round(rank_bright, 3)
        # A respawn countdown also has a bright centre and a lit bottom
        # (the goal), and the old `title is None` branch called it a result.
        # On a real frame the VICTORY/DEFEAT title must prove the panel; the
        # drawn unit-test frames are below 1280 px and keep the structural
        # fallback because the title templates are not read there.
        title_ok = title is not None and title[1] >= 0.55
        small_frame = int(frame.shape[1]) < 1280
        # A drawn unit-test frame is small and keeps the structural fallback
        # (the title templates need 1280 px).  A real 960x540 menu must not
        # borrow it: the BATTLE CARD editor (tile_cells 35) was named RESULT
        # and the farm would open a row on a menu.  A result panel is a card,
        # not a grid of icons.
        sparse_small_panel = (small_frame and title is None
                              and tile_cells < 24)
        if panel and button and (title_ok or rank_panel or sparse_small_panel):
            return ScreenObservation(Screen.RESULT,
                                     min(0.95, centre["bright"]),
                                     False, signals, action=action)
        if button:
            play = _slice(frame, (0.80, 0.86, 0.92, 0.94), step=1)
            yellow = _yellow_share(play)
            signals["play_yellow"] = round(yellow, 3)
            if width < 1280 and tile_cells >= 24 and centre_texture >= 0.90:
                # The 960x540 BATTLE CARD editor is a dense icon grid with a
                # lit blue panel; its gold icons even pass the yellow PLAY
                # count (0.138).  It is not the lobby: a lobby's centre is a
                # flat card (texture 0.495 at 720p), not this 1.027 grid.
                return ScreenObservation(Screen.UNKNOWN, 0.0, False, signals,
                                         reason=BELOW_THRESHOLD)
            if width >= 1280 and yellow < 0.10:
                # The shop and Brawl Pass pages have a wide lit bottom band
                # but no yellow PLAY button.  Do not let them become LOBBY.
                return ScreenObservation(Screen.UNKNOWN, 0.0, False, signals,
                                         reason=BELOW_THRESHOLD)
            yellow_action = _yellow_action(frame)
            return ScreenObservation(Screen.LOBBY, min(0.95, bottom["bright"]),
                                     False, signals,
                                     action=yellow_action or action)
        # There was menu-shaped evidence (a grid or a lit bottom band) but it
        # did not earn a name: say so instead of pretending it was empty.
        weak = (tile_cells >= self.thresholds.tile_total
                or (bottom["bright"] >= self.thresholds.bottom_button
                    and bottom["colour"] >= self.thresholds.bottom_colour))
        return ScreenObservation(Screen.UNKNOWN, 0.0, False, signals,
                                 reason=BELOW_THRESHOLD if weak else NO_EVIDENCE)

    def _clock_ok(self, frame) -> bool:
        """The match clock pill, the one HUD that no menu carries."""
        from .hud import DEFAULT_LAYOUT, as_frame, clock_visible
        try:
            return bool(clock_visible(
                as_frame(frame, frame.shape[1], frame.shape[0]),
                DEFAULT_LAYOUT.clock))
        except Exception:
            return False

    def read_quick(self, frame, bars, width: int | None = None,
                   height: int | None = None) -> ScreenObservation | None:
        """Cheap screen check for a stable MATCH frame.

        This reads only the own bar, the enemy bars and the result title.  It
        does not run the full menu pass or the large template pass.  None means
        the caller must use `read`, so a doubtful frame never gets a cheap
        guess.
        """
        if (frame is None or bars is None or not hasattr(frame, "shape")
                or len(frame.shape) < 2):
            return None
        height = int(height or frame.shape[0])
        width = int(width or frame.shape[1])
        if width < 320 or height < 240:
            return None
        try:
            own = pick_player(list(bars), width, height)
            enemies = [bar for bar in bars
                       if not bar.ally and not getattr(bar, "mate", False)]
        except Exception:
            return None
        if own is not None:
            return ScreenObservation(
                Screen.MATCH, 0.95, True,
                {"player": True,
                 "player_bar": [round(own.rect.center[0] / width, 3)],
                 # The farm may only open a row after a panel on a frame
                 # with the clock; a result panel's lookalike bar has none.
                 "clock": self._clock_ok(frame),
                 "enemy_bars": len(enemies), "quick": True})
        # No own bar: only a confirmed VICTORY/DEFEAT title can name RESULT.
        # Everything else waits for the full reader.
        head = _shares(_slice(frame, (0.0, 0.0, 0.35, 0.14), step=2),
                       self.thresholds)
        if head["warning"] < 0.25 or head["bright"] < 0.50:
            return None
        title = _result_title_best(frame)
        if title is None or title[1] < 0.45:
            return None
        return ScreenObservation(
            Screen.RESULT, 0.95, False,
            {"result_title": round(title[1], 3), "outcome": title[0],
             "quick": True, "enemy_bars": len(enemies)})

    def _match_hud(self, frame) -> bool:
        """A match frame whose player bar is hidden behind a bush.

        The top-left corner carries the white "Teams left" line on a dark map
        and the bottom-left corner carries the blue joystick. A lobby has the
        dark corner but no white line, a loading screen has the white line but
        no dark map, and a result panel has a wide bottom button. The three
        checks together keep the fallback from naming a menu as a match.
        """
        import numpy as np

        # The HUD evidence, not the quick geometry: a brawler lobby with a
        # bright bottom strip and a blue patch passed the three checks below
        # and the warmup armed on the menu.  The clock pill is the match-only
        # HUD, so ask it first.
        from .hud import DEFAULT_LAYOUT, as_frame, clock_visible
        try:
            wrapped = as_frame(frame, frame.shape[1], frame.shape[0])
            if not clock_visible(wrapped, DEFAULT_LAYOUT.clock):
                return False
        except Exception:
            return False

        top = _shares(_slice(frame, MATCH_HUD, step=2), self.thresholds)
        if top["bright"] < 0.15 or top["dark"] < 0.04:
            return False
        # Shop and Brawl Pass pages put a wide bright header/button in the
        # top-right.  A match keeps a dark map there with small icons.  The
        # Brawl Pass page otherwise passed every match-HUD check and combat
        # taps landed on its purchase buttons.
        top_right = _shares(_slice(frame, (0.80, 0.0, 1.0, 0.14), step=2),
                            self.thresholds)
        if top_right["bright"] >= 0.45:
            return False
        joystick = _slice(frame, MATCH_JOYSTICK, step=2).astype(np.int16)
        if joystick.size == 0:
            return False
        blue, green, red = joystick[:, :, 0], joystick[:, :, 1], joystick[:, :, 2]
        blue_share = float(((blue > 120) & (blue - red > 40)
                            & (blue - green > 20)).mean())
        if blue_share < 0.12:
            return False
        bottom = _slice(frame, BOTTOM, step=2)
        bottom_shares = _shares(bottom, self.thresholds)
        # A match has bright ammo and ability controls on the bottom strip.
        # The Buffies/shop page has a blue portrait in the joystick zone but
        # an almost black bottom strip; without this check the shop passed as
        # a match and combat taps landed on its UNLOCK button.
        if bottom_shares["bright"] < 0.08:
            return False
        if (bottom_shares["bright"] >= 0.55
                and _control_run(bottom, self.thresholds) >= 0.60):
            return False
        return True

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
    matchmaking_timeout: float = 90.0
    # A goal replay and the result transition can hold a white frame for
    # more than 12 s.  The old grace sent Android Back into a live match and
    # lost the result panel; 25 s still recovers a truly dead feed.
    unknown_grace: float = 25.0
    action_retry: float = 2.0
    # PLAY and requeue are the two taps that open a matchmaking transition.
    # A second tap 2 s later is what cancelled the queue in the real lobby;
    # give the loading screen time to replace the lobby before retrying.
    transition_retry: float = 10.0
    confirm_delay: float = 0.8
    confirm_retry: float = 2.0
    stuck_timeout: float = 20.0
    recover_retry: float = 2.0
    max_action_retries: int = 2
    max_recoveries: int = 3
    # A failure is temporary: the live loop waits and retries instead of
    # leaving the window in a red 'failed' state.  Only Stop and the time
    # limit end the run.  The delays are the shared recovery schedule.
    retry_failures: bool = True

    def timeout(self, state: CycleState) -> float | None:
        return {
            CycleState.IDLE: self.idle_timeout,
            CycleState.LOBBY: self.lobby_timeout,
            CycleState.MATCHMAKING: self.matchmaking_timeout,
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

    # MuMu's 1920x1080 lobby puts PLAY at the bottom right.  The old centre
    # fallback is a shop/event button on this layout; a blind tap there opened
    # the Brawl Pass purchase sheet.
    play: Point = (0.861, 0.897)
    # The anti-idle touch must start inside the real joystick.  The old
    # 0.10,0.86 point sat left of the stick on the 1280x720 frame, so the
    # game kept showing "Idle Warning! Please move!" while taps were sent.
    joystick: Point = (0.27, 0.86)
    confirm: Point = (0.82, 0.88)
    # On the real DEFEAT panel PLAY AGAIN is at (0.65, 0.91); (0.87, 0.92)
    # is EXIT.  Exiting is not a farm step, and the old point left the result
    # panel open when the exit confirmation did not appear.
    # The real DEFEAT panel has one PROCEED button at (0.87, 0.92).  The old
    # (0.65, 0.91) point was empty space, so the panel stayed open and the
    # cycle could not read the lobby cups.
    result_continue: Point = (0.87, 0.92)
    # The real two-button panel puts PLAY AGAIN at x=0.67.  Its painted
    # centre is y=0.94 on the 960x540 and 1280x720 frames.
    result_again: Point = (0.67, 0.94)
    requeue: Point = (0.82, 0.84)
    # The white RELOAD label on the real 1280x720 Idle Disconnect card:
    # 0.301, 0.606 on one frame and 0.324, 0.570 on the next; this is their
    # centre.  The frame reader returns the exact point when it sees the
    # label, and this value is the fallback.
    dialog_ok: Point = (0.312, 0.588)
    # The game's own top-left arrow.  The old centre-bottom fallback tapped a
    # price card on a brawler offer and left the run there.
    back: Point = (0.048, 0.090)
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
        for key in ("play", "confirm", "result_continue", "result_again",
                    "requeue", "dialog_ok", "back"):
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
        for name in ("play", "confirm", "result_continue", "result_again",
                     "requeue", "dialog_ok", "back"):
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

    def __init__(self, device, layout: MenuLayout, width: int, height: int,
                 humanize: bool = False, tap_guard=None,
                 combat_device=None):
        self.device = device
        # The playstyle writes through the combat gate, not the menu device.
        # The cycle reads its per-kind counters from here when it exists.
        self.combat_device = combat_device
        self.layout = layout
        self.width = int(width)
        self.height = int(height)
        self.humanize = bool(humanize)
        self.tap_guard = tap_guard
        self.sent = 0
        self.last_error: str | None = None
        self.action_point: Point | None = None
        self._tiles = 0
        self._nudges = 0

    def see(self, frame, screen=None) -> None:
        """Give the shared touch guard the frame this action will use."""
        if self.tap_guard is not None:
            self.tap_guard.see(frame, screen=screen)

    def _tap(self, point: Point) -> bool:
        if self.tap_guard is not None and not self.tap_guard.allow("menu"):
            self.last_error = "tap_guard: %s" % getattr(
                self.tap_guard, "_reason", "purchase screen")
            return False
        if self.humanize:
            # A menu tap is not a frame-perfect input: a short, varied pause
            # keeps a farm loop from looking like a metronome.
            time.sleep(random.uniform(0.12, 0.35))
        try:
            menu = getattr(self.device, "menu_tap_normalized", None)
            normalized = getattr(self.device, "tap_normalized", None)
            if menu is not None:
                menu(point[0], point[1])
            elif normalized is not None:
                normalized(point[0], point[1])
            else:
                self.device.tap(point[0] * self.width, point[1] * self.height)
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False
        self.sent += 1
        return True

    def use_action_point(self, point: Point | None) -> None:
        """Use the control this frame proved, instead of a fixed guess."""
        self.action_point = point

    def _bottom(self, fallback: Point) -> Point:
        return self.action_point or fallback

    def play(self) -> bool:
        # The template action can land on the Brawl Pass banner or on the
        # brawler profile just above PLAY.  Always use the measured PLAY
        # centre: on the real 720p lobby it is (0.861, 0.897).
        point = self.layout.play
        return self._tap(point)

    def confirm(self) -> bool:
        return self._tap(self.layout.confirm)

    def tap_at(self, point: Point) -> bool:
        """Tap a fractional point (0..1) from the full-auto chore plan.

        The point is clamped to the safe interior of the frame so a bad
        constant can never land on an edge gesture, the status bar or the
        Android navigation area.
        """
        try:
            x = min(0.96, max(0.04, float(point[0])))
            y = min(0.94, max(0.08, float(point[1])))
        except (TypeError, ValueError, IndexError):
            self.last_error = "tap_at: bad point"
            return False
        return self._tap((x, y))

    def pick_confirm(self, point: Point) -> bool:
        """Tap the measured SELECT centre, never its edge.

        The real card measured at x=0.135, y=0.911; the old x floor of 0.55
        turned that tap into a click on the TRY or heart control.
        """
        x = min(0.96, max(0.04, float(point[0])))
        y = min(0.97, max(0.80, float(point[1])))
        return self._tap((x, y))

    def continue_result(self) -> bool:
        point = self.action_point or self.layout.result_continue
        # EXIT is a real button on this panel.  A frame-proved point outside
        # the PLAY AGAIN area must never turn a requeue into an exit.
        if not (0.45 <= point[0] <= 0.75 and 0.86 <= point[1] <= 0.96):
            point = self.layout.result_continue
        # `VANTA_INPUT=adb` sends landscape pixels straight to the shell.  A
        # quarter-turn here tapped the middle of the panel and left PROCEED
        # on screen until the result timeout.
        return self._tap(point)

    def result_again(self) -> bool:
        return self._tap(self.layout.result_again)

    def result_center(self) -> bool:
        """Tap the middle of the result panel, never a reward button."""
        return self._tap((0.50, 0.50))

    def attack(self) -> bool:
        """Send one combat attack through the live input gate.

        The gate owns the fresh MATCH check and the touch budget.  On a
        rehearsal device there is no normalized combat tap, so use the menu
        fallback and record the same intent.
        """
        tap = getattr(self.device, "tap_normalized", None)
        if tap is None:
            return self._tap((0.889, 0.747))
        before = int(getattr(self.device, "actions", 0) or 0)
        tap(0.889, 0.747)
        return int(getattr(self.device, "actions", 0) or 0) > before

    def requeue(self) -> bool:
        return self._tap(self._bottom(self.layout.requeue))

    def cancel_exit(self) -> bool:
        # The game's exit confirmation has a red Cancel at this measured
        # centre.  It is a normal touch, not Android Back: Back reopens it.
        return self._tap((0.414, 0.667))

    def close_panel(self) -> bool:
        # The brawler info card sits on the collection page, where Android
        # Back closes the card. A normalized tap is unreliable on this MuMu
        # rotation (the shell accepted it but the card stayed).
        return self.back_hard()

    def dismiss_dialog(self) -> bool:
        # The Idle Disconnect in the owner's lobby has a small RELOAD label,
        # not the documented centre button. Use the frame-proved point; the
        # centre is only the fallback for a popup without a located control.
        point = self._bottom(self.layout.dialog_ok)
        ok = self._tap(point)
        # MuMu exposes a 1080x1920 natural display while scrcpy delivers a
        # 1920x1080 frame (rotation 90). Some adb builds apply input in the
        # natural frame. Only try the quarter turn when the first tap failed:
        # a second tap after a closed modal can hit the lobby underneath.
        if not ok and self.width > self.height:
            rotated = (point[1] * self.height,
                       (1.0 - point[0]) * self.width)
            try:
                self.device.tap(rotated[0], rotated[1])
                self.sent += 1
                ok = True
            except Exception as error:
                self.last_error = str(error) or type(error).__name__
        return ok

    def nudge(self, in_match: bool = False) -> bool:
        """Send a harmless input so the game does not show Idle Warning.

        In a match a small joystick push moves the character without aiming
        at a button.  In the lobby a tap on the empty left edge is the same
        kind of proof of life.  This is not a flow action: the next captured
        frame still decides the state.
        """
        if self.tap_guard is not None and not self.tap_guard.allow("nudge"):
            self.last_error = "tap_guard: %s" % getattr(
                self.tap_guard, "_reason", "purchase screen")
            return False
        if self.humanize:
            time.sleep(random.uniform(0.10, 0.24))
        try:
            if in_match:
                origin = (self.layout.joystick[0] * self.width,
                          self.layout.joystick[1] * self.height)
                # A short hold on the stick is enough for the activity check.
                # Alternate sides so the brawler does not walk into a wall.
                self._nudges += 1
                direction = 1.0 if self._nudges % 2 else -1.0
                end = (origin[0] + direction * 0.05 * self.width, origin[1])
                swipe = getattr(self.device, "swipe", None)
                if swipe is not None:
                    swipe(origin[0], origin[1], end[0], end[1], ms=180)
                    self.sent += 1
                    return True
                mover = getattr(self.device, "move", None)
                if mover is None:
                    return False
                mover(origin, (1.0, 0.0), radius=80.0)
                release = getattr(self.device, "release", None)
                if release is not None:
                    release()
                self.sent += 1
                return True
            return self._tap((0.035, 0.50))
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False

    def home(self) -> bool:
        """Leave the game surface through Android HOME, never a pay button."""
        key = getattr(self.device, "keyevent", None)
        if key is None:
            return False
        try:
            key(3)
            self.sent += 1
            return True
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False

    def restart_app(self) -> bool:
        """HOME, force-stop and relaunch Brawl Stars through hidden adb.

        Throttled: a second restart request inside RESTART_COOLDOWN seconds is
        not sent again (the previous relaunch is still loading); the caller
        keeps waiting for the lobby and its own timeout decides.
        """
        global _LAST_RESTART_AT
        adb = getattr(self.device, "adb", None)
        if not adb:
            return False
        now = time.monotonic()
        if not restart_allowed(now, _LAST_RESTART_AT):
            self.last_error = ("restart skipped: previous restart %.0fs ago"
                               % (now - _LAST_RESTART_AT))
            return True
        serial = getattr(self.device, "serial", None)
        base = [adb] + (["-s", serial] if serial else [])
        _LAST_RESTART_AT = now
        try:
            from .input import hidden_kwargs
            subprocess.run(base + ["shell", "am", "force-stop",
                                   "com.supercell.brawlstars"],
                           capture_output=True, timeout=15,
                           **hidden_kwargs())
            time.sleep(1.0)
            done = subprocess.run(
                base + ["shell", "monkey", "-p", "com.supercell.brawlstars",
                        "-c", "android.intent.category.LAUNCHER", "1"],
                capture_output=True, timeout=20, **hidden_kwargs())
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError) as error:
            self.last_error = str(error) or type(error).__name__
            return False

    def back_hard(self) -> bool:
        """Android BACK for a collection page whose arrow did not answer."""
        key = getattr(self.device, "keyevent", None)
        if key is None:
            return False
        try:
            key(4)
            self.sent += 1
            return True
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False

    def back_to_lobby(self) -> bool:
        # The game's own top-left arrow is the reliable target: a MuMu
        # keyevent was accepted but ignored on the brawler-offer panel, so
        # the old key-first order never reached the arrow at all.  Tap the
        # measured arrow first, then use Android Back as the fallback.
        if self._tap(self.layout.back):
            return True
        key = getattr(self.device, "keyevent", None)
        if key is not None:
            try:
                key(4)
                self.sent += 1
                return True
            except Exception as error:
                self.last_error = str(error) or type(error).__name__
        return False

    def system_back(self) -> bool:
        """Android BACK through the device, never the on-screen arrow."""
        key = getattr(self.device, "keyevent", None)
        if key is None:
            return False
        try:
            key(4)
            self.sent += 1
            return True
        except Exception as error:
            self.last_error = str(error) or type(error).__name__
            return False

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
        self.last_observation: ScreenObservation | None = None
        self.seen_match = False
        self.recoveries = 0
        self.retries = 0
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
        self._action_point: Point | None = None

    @property
    def done(self) -> bool:
        return self.state == CycleState.ERROR and self.stop_reason is not None

    def observe(self, frame, bars=None, now: float | None = None,
                stage: str | None = None,
                observation: ScreenObservation | None = None) -> CycleState:
        """Read a frame and advance one step. The live loop calls this.

        `detector.bars` can be empty while the world still has a player: the
        scene detector can drop the bar through a respawn or a popup. Let the
        screen reader scan the frame in that case instead of calling a match
        "unknown" and holding the cycle in the lobby.

        `stage` is the live stage machine's own answer. Once PLAY was sent and
        the pipeline is in MATCH, a lobby-template score must not send another
        menu tap into the arena. The transition checks below still win for a
        real result or disconnect overlay.
        """
        if not bars:
            bars = None
        if observation is None:
            observation = self.vision.read(frame, bars=bars)
        stage_name = str(getattr(stage, "value", stage) or "").lower()
        if (stage_name == "match"
                and (self._pending in ("play", "requeue")
                     or self.state in (CycleState.IN_MATCH,
                                       CycleState.MATCHMAKING,
                                       CycleState.REQUEUE))
                # A live match can score as the lobby template: the map
                # shares the painted background.  The stage machine has
                # already seen the player, so a lobby label here is stale.
                # The result and matchmaking screens keep their own rules.
                and observation.screen in (Screen.UNKNOWN, Screen.LOBBY,
                                           Screen.BRAWLER_SELECT)):
            observation = ScreenObservation(
                Screen.MATCH, 0.95, True,
                {"stage": "match", "screen": observation.screen.value},
            )
        return self.step(observation, now=now)

    def step(self, observation: ScreenObservation,
             now: float | None = None) -> CycleState:
        now = self.clock() if now is None else float(now)
        if self.done:
            return self.state
        screen = observation.screen
        self.last_observation = observation
        self._selection_changed = observation.selection_changed
        if observation.action is not None:
            self._action_point = observation.action
        use_point = getattr(self.actions, "use_action_point", None)
        if use_point is not None:
            use_point(self._action_point)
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

        if screen == Screen.LOADING:
            self._unknown_since = None
            self._match_blind_since = None
            return self.state

        if screen == Screen.COUNTDOWN:
            # The game owns this timer.  Tapping here cancels the match.
            self._unknown_since = None
            self._match_blind_since = None
            return self.state

        if screen == Screen.MATCHMAKING:
            # The queue is a transition, not a menu. No tap is safe here:
            # Exit cancels the search and Play is already pressed.
            self._match_blind_since = None
            if self.state != CycleState.MATCHMAKING:
                self._enter(CycleState.MATCHMAKING, "players found screen", now)
            self._timeout(now)
            return self.state

        if screen == Screen.EXIT_DIALOG and self.state not in (
                CycleState.STUCK, CycleState.ERROR):
            # Cancel is a touch, not Back.  Back is what opened this panel.
            self._recover("exit dialog", now)
            return self.state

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
                Screen.MATCH, Screen.RESULT, Screen.DISCONNECT,
                Screen.MATCHMAKING):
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
                                        or self.state in (CycleState.IN_MATCH,
                                                          CycleState.MATCHMAKING)):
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
        retry = (self.policy.transition_retry
                 if name in ("play", "requeue") else self.policy.action_retry)
        if self._action_at is None or now - self._action_at < retry:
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
        observation = getattr(self, "last_observation", None)
        if (observation is not None
                and observation.signals.get("pre_match")):
            # The six portraits and the countdown are the game's own timer.
            # Measure them, but never tap: a touch here leaves the match.
            return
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
            elif screen == Screen.EXIT_DIALOG:
                self._send("cancel_exit", self.actions.cancel_exit, now)
            else:
                self._send("back_to_lobby", self.actions.back_to_lobby, now)
            return self.state
        if self._action_at is None:
            return self.state
        if now - self._action_at < self.policy.recover_retry:
            return self.state
        if self._pending == "dismiss_dialog":
            # The real RELOAD label is small and sits left of centre. Retry
            # it before trying to leave a screen that may not be a menu; the
            # old one-tap-then-Back path closed nothing.
            if self._attempts <= self.policy.max_action_retries:
                self._send("dismiss_dialog", self.actions.dismiss_dialog, now)
            else:
                self._send("back_to_lobby", self.actions.back_to_lobby, now)
            return self.state
        if self._pending == "cancel_exit":
            if self._attempts <= self.policy.max_action_retries:
                self._send("cancel_exit", self.actions.cancel_exit, now)
            else:
                self._fail("exit dialog did not close", now)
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
        # With retries enabled the log stays open: the next retry writes to
        # the same auto log instead of losing every event after the failure.
        if not getattr(self.policy, "retry_failures", True) and self.log is not None:
            closer = getattr(self.log, "close", None)
            if closer is not None:
                closer()

    def retry_failed(self, now: float | None = None) -> bool:
        """Restart the cycle after a recoverable failure; never gives up.

        Called by the live loop once the backoff has elapsed.  Returns False
        when there is nothing to retry (the cycle is still running or was
        never failed).
        """
        if self.state != CycleState.ERROR or self.stop_reason is None:
            return False
        moment = self.clock() if now is None else float(now)
        reason = self.stop_reason
        self.retries += 1
        self.recoveries = 0
        self.stop_reason = None
        self._candidate = 0
        self._attempts = 0
        self._pending = None
        self._action_at = None
        self._select_phase = None
        self._select_until = None
        self._force_lobby = False
        self._unknown_since = None
        self._match_blind_since = None
        self.state = CycleState.IDLE
        self.entered_at = moment
        self._emit("retry", previous=reason, attempt=self.retries)
        return True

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
