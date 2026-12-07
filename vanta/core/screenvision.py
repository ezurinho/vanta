"""Detections from a real Brawl Stars frame, with no model to install.

The game draws a health bar over every brawler it can see. That bar is the
one thing nothing hides: a thin, solid, wide strip, green for the player and
their team, red for the enemy, and the player's is the only one followed by
three ammo pips. A bush is wide and green too, so one test is not enough: a
bar has a different colour immediately above and below it, its left and right
edges do not move from row to row, and it is about as wide as the brawler,
which is 0.09 of the frame height, while a bush strip measured 0.037 on a
real 1080p capture. All three are cheap and all three are needed.

What this does not find: the map. `vanta/scene.py` reads that from the same
pixels - the floor, the walls, the bushes, and the ball or the gems the mode
names - and the live runner composes the two detectors there. This scan stays
about bodies, which is one job and a full one. `docs/LIVE.md` has the limits.

The scan is numpy row work, but it is not free: a map full of foliage lights
most rows of the green mask (537 of 540 on the damaged capture, whose enemy
is a green brawler), so the grouping runs on almost every row. Runs are found
for the whole frame at once, the open groups are bucketed by their left edge
so a run only compares against groups it could continue, and `_solid` reads
its candidate's rows as one block. An interleaved A/B against the previous
code measured it 7-28% cheaper depending on the frame and the run. The full
scan still does not fit a 16.7 ms frame at 1080p; the band path is what makes
the common frame fit. The live route captures at ~1.5 fps
over adb, so the scan is
not what makes a live frame late there; the window path at 30 fps is the one
that would want more.

Identity is position, frame after frame: a bar that is missed for a frame or
three is held and keeps its id, and a bar that comes back further than
`IDENTITY_RADIUS` is a new brawler. A single frame cannot say who is who, and
that is what the HUD's enemy pairing, the brain's per-enemy history and a
`--shot` report all need in order to agree across a whole match.
"""
from __future__ import annotations

from dataclasses import dataclass

from .geometry import Rect
from .track import close_to, track_like
from .tracking import pair
from .vision import ENEMY, PLAYER, TEAMMATE, Detection

# A bar is a strip: this many rows thick, this much wider than it is tall,
# and at most this share of the frame. Measured on a real 1297x780 MuMu
# capture: the player's bar is 72x7 px, an enemy's 65x5 px.
# The scan runs on every second pixel (`DETECT_SCALE`): a 72x7 bar becomes
# 36x3-4, still a strip, at a quarter of the cost. Boxes are mapped back to
# frame pixels before anything else reads them.
DETECT_SCALE = 2
MIN_ROWS = 3
MAX_ROWS = 16
# Width over height of a half-scale group. A bar is a strip (8x with pips),
# but the trophy counter's glow above a wounded bar can merge with the fill
# and make one taller group: at 1.7 the wounded player at 30% was dropped,
# at 1.5 it is found with the exact health. Flat tile strips stay rejected by
# the track test, which does not care about the aspect.
MIN_ASPECT = 1.5
MAX_BAR_WIDTH = 0.17          # fraction of the frame height
# A bar is as wide as the brawler it belongs to, about 0.09 of the frame
# height (71 px on a 752 px capture, 98 px on a 1080p one). A bush strip
# reads 40 px at 1080p, 0.037 of the height: the floor sits between the two,
# so a wide leaf is not a health bar and a real bar is never lost.
MIN_BAR_WIDTH = 0.050
ROW_TOLERANCE = 4             # px a bar's span may drift between rows
SPAN_TOLERANCE = 6.0          # px the rounded ends may taper over the height
EDGE_MARGIN = 4               # px above/below that must not match the bar
SOLID = 0.90                  # share of the span that must be lit
# Bars are solid. A gap this small is antialiasing, not three ammo pips:
# bridging more would fuse the pips into a second fake bar.
MAX_GAP = 2
# Identity between frames. 90 px is a bar and a half at 720p, well below the
# gap between two bodies on screen and well above the ~1 px a brawler walks
# in a frame at 30 fps: anything further than this is a different body.
IDENTITY_RADIUS = 90.0
# A bar that vanishes for a frame or three is still the same bar: an effect, a
# super's flash, a frame tear. At 30 fps three frames is about 0.1 s, roughly
# how long a player keeps reading a bar through a flash, and after that the bar
# is treated as gone rather than followed by a stranger's id.
HOLD_FRAMES = 3
# The unfilled part of a health bar is a dark navy track of the same height,
# and its rule lives in `vanta/track.py` so the HUD reads the same one. A lit
# fill is never read into it: the extension starts after the fill's last pixel.
# The scan may propose a short fill (a wounded bar), because the track decides
# the bar's width. Measured: a 22 px fill on a 110 px track is a body at 20%.
SCAN_MIN_BAR_WIDTH = 0.006
# A live viewport repeats its bar layout from frame to frame. After one full
# scan, the next frames re-confirm the exact candidate windows and only every
# third frame runs the full frame scan again. This is what turns the bar scan
# from a full-frame cost into a handful of small block reads; a moved bar
# makes its old candidate fail and triggers a full scan that same frame.
SCAN_EVERY = 3
# Rows and columns around a cached bar that the fast path rescans (in
# half-scale pixels). A bar that moves further than this in one frame fails
# the fast path and is re-found by a full scan in the same frame, so this is a
# speed bound, not a read bound.
BAND_PAD = 10
BAND_PAD_X = 32
CACHE_MIN_WIDTH = 1280
CACHE_MIN_HEIGHT = 720


@dataclass
class Bar:
    """One health bar, in frame pixels."""

    rect: Rect
    ally: bool
    pips: int = 0
    score: float = 1.0
    # The lit share of the bar's full track. `rect` is the track (fill plus
    # the dark remainder), because that is the bar's real width and the body
    # is centred under it; this is the number health comes from. A bar found
    # without a track (a still frame with a bright surround) is 1.0.
    fill: float = 1.0
    # Identity, filled in by `BarDetector` and never by `find_bars`: a bar
    # found in a still frame has no history, so 0 means "not identified".
    id: int = 0
    frames: int = 0
    # A teammate's bar is cyan, not green: in a duo or a team mode the other
    # body on this side is drawn in a colour of its own. Keeping it separate
    # from `ally` matters because the pips and the player anchor belong to the
    # green bar only.
    mate: bool = False

    @property
    def kind(self) -> str:
        """"ally" (green, this player or a green team bar), "mate" (cyan) or
        "enemy" (red). Identity and classification are per kind."""
        return "ally" if self.ally else ("mate" if self.mate else "enemy")

    @property
    def width(self) -> float:
        return self.rect.width

    @property
    def body(self) -> Rect:
        """The brawler under the bar.

        The bar sits about 0.6 bar-widths above the sprite's head, and the
        sprite is about a bar wide. Anchoring the box to the bar is what makes
        this work at any resolution: no screen coordinate is hardcoded.
        """
        span = self.rect.width
        cx = self.rect.center[0]
        top = self.rect.y2 + span * 0.55
        return Rect(cx - span * 0.5, top, cx + span * 0.5, top + span)


# The three bar colours, measured on real captures (BGR):
#   player/ally  (54, 219, 71)    green
#   teammate     (253, 224, 2)    cyan, in a duo or any team mode
#   enemy        (58, 31, 205)    red
# A bar is a *saturated* colour, not merely a warm one: the old enemy mask
# accepted anything red-ish (red - green > 40) and on a real 1080p frame that
# read the pink "Teams left" band (161, 48, 86) as an enemy bar. The real red
# is more than 120 above both other channels, and that band is not.
def _bar_lit(kind: str, blue, green, red, strict: bool = True):
    """The per-channel test for one bar colour, on int16 planes.

    `strict` is the full-resolution decision; the half-scale scan uses the
    looser test because a real 780p enemy bar is 6 rows tall and its
    antialiased top and bottom rows fail the strict margins, which at half
    scale is half the bar. The scan only proposes; `_solid` decides.
    """
    if kind == "ally":
        return (green > 110) & (green - red > 25) & (green - blue > 25)
    if kind == "mate":
        # The teammate bar is cyan with its red channel at zero (253/224/2):
        # nothing in the map or the HUD is that bright in green and that
        # empty in red, so the two wide margins cost no real bar.
        return ((blue > 170) & (green > 150)
                & (blue - red > 120) & (green - red > 100))
    if strict:
        return (red > 130) & (red - green > 120) & (red - blue > 120)
    return (red > 130) & (red - green > 100) & (red - blue > 85)


def _masks(frame):
    """Boolean masks for the three bar colours, in BGR or RGB order.

    `frame` is BGR, the order mss and OpenCV hand over. The game's greens are
    bright and saturated, the teammate's bar is cyan, and the reds are the
    enemy's.
    """
    import numpy as np

    # One conversion for the whole frame: three per-channel astype calls
    # allocated 5 MB each and were most of the scan's cost.
    image = frame.astype(np.int16)
    blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
    # There is no third mask for the pips. They were counted as warm, and a
    # real 1080p capture draws a lit pip blue-grey (bgr 182/146/111): the
    # pass was wrong and was paid for on every frame, so it is gone.
    return (_bar_lit("ally", blue, green, red),
            _bar_lit("mate", blue, green, red),
            _bar_lit("enemy", blue, green, red, strict=False))


def _runs(row, minimum: int):
    """(start, end) runs of True in one row, ends inclusive.

    Gaps of up to `MAX_GAP` px are bridged (antialiasing on a diagonal edge)
    and the run still has to be mostly lit, so a bush's texture does not turn
    into a bar.
    """
    import numpy as np

    index = np.flatnonzero(row)
    if index.size < minimum:
        return []
    breaks = np.flatnonzero(np.diff(index) > MAX_GAP)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [index.size - 1]))
    # The whole decision is vectorised: a map row can hold thousands of tiny
    # runs, and looping over each of them in Python was most of the scan's
    # cost on a busy 1080p frame. The arithmetic is the same: a run survives
    # when it is wide enough and mostly lit.
    first = index[starts]
    last = index[ends]
    span = last - first + 1
    lit = ends - starts + 1
    keep = (span >= minimum) & (lit / span.astype(np.float64) >= SOLID)
    return list(zip(first[keep].tolist(), last[keep].tolist(), strict=True))


def _row_runs(mask, minimum: int):
    """Every qualifying run of every row, as (y, x1, x2) in row order.

    The same rule as `_runs`, applied to the whole frame at once. Calling
    `_runs` once per lit row cost numpy's call overhead 537 times on a
    foliage frame - most of the scan - so starts and ends are found with a
    handful of array operations, a gap of at most `MAX_GAP` pixels is
    bridged by giving both runs one group id, and the merged runs get the
    same span and lit tests. The output is the list the per-row loop
    produced, only cheaper.
    """
    import numpy as np

    if mask.size == 0:
        return []
    starts = mask.copy()
    starts[:, 1:] &= ~mask[:, :-1]
    ends = mask.copy()
    ends[:, :-1] &= ~mask[:, 1:]
    ys, xs = np.nonzero(starts)
    ey, xe = np.nonzero(ends)
    if xs.size == 0:
        return []
    bridge = np.zeros(xs.size, dtype=bool)
    if xs.size > 1:
        same_row = ey[1:] == ey[:-1]
        # `_runs` bridges when consecutive lit indices differ by MAX_GAP or
        # less, which is one missing pixel at MAX_GAP=2, not two.
        bridge[1:] = same_row & ((xs[1:] - xe[:-1]) <= MAX_GAP)
    new = ~bridge
    first = np.flatnonzero(new)
    last = np.append(first[1:] - 1, xs.size - 1)
    row = ey[first]
    x1 = xs[first]
    x2 = xe[last]
    span = x2 - x1 + 1
    # The lit share is span minus the bridged gaps, not a summed-area table:
    # the gaps are the only unlit pixels a run can contain, and a full-frame
    # cumsum was 4.3 ms of a 1080p frame to count pixels that never exist.
    gaps = np.zeros(xs.size, dtype=np.int32)
    if xs.size > 1:
        gaps[1:] = np.where(bridge[1:], xs[1:] - xe[:-1] - 1, 0)
    gcum = np.cumsum(gaps)
    lit = span - (gcum[last] - gcum[first])
    keep = (span >= minimum) & (lit / span.astype(np.float64) >= SOLID)
    return list(zip(row[keep].tolist(), x1[keep].tolist(), x2[keep].tolist(),
                    strict=True))


def _groups(mask, min_width: int, max_width: int):
    """Group same-span runs on adjacent rows into candidate bars."""
    groups: list[list[tuple[int, int, int]]] = []
    closed: list[list[tuple[int, int, int]]] = []
    # Every row's runs in one vectorised pass, already in row order, so the
    # loop only has to walk a pointer: a dict of lists cost a get, a
    # setdefault and an append for each of 5.6k runs on a foliage frame.
    flat = _row_runs(mask, min_width)
    position = 0
    total = len(flat)
    # Only a group whose last left edge is within ROW_TOLERANCE can continue
    # a run, so the open groups are bucketed by that edge: without it a
    # foliage frame walked every open group for every run, 33k comparisons
    # for the green mask. Bucket width is twice the tolerance, so a run
    # looks at its bucket and the two beside it.
    bucket_of = max(1, ROW_TOLERANCE * 2)
    for y in range(mask.shape[0]):
        start = position
        while position < total and flat[position][0] == y:
            position += 1
        if position == start:
            closed.extend(groups)
            groups = []
            continue
        buckets: dict[int, list[int]] = {}
        for index, group in enumerate(groups):
            buckets.setdefault(group[-1][1] // bucket_of, []).append(index)
        matched: set[int] = set()
        # Index the run list instead of slicing it once per row: a busy
        # foliage frame has runs on most of 540 rows.
        for position_index in range(start, position):
            _row, x1, x2 = flat[position_index]
            key = x1 // bucket_of
            # Ascending index order, the order the old linear scan used, so
            # a run that several groups could continue joins the same one.
            # Most runs have candidates in one bucket only, and then there is
            # nothing to order or allocate.
            near = buckets.get(key)
            left = buckets.get(key - 1)
            right = buckets.get(key + 1)
            if left or right:
                candidates = sorted((left or []) + (near or []) + (right or []))
            else:
                candidates = near or ()
            chosen = None
            for i in candidates:
                if i in matched:
                    continue
                last_y, last_x1, last_x2 = groups[i][-1]
                if (y - last_y <= 2 and abs(x1 - last_x1) <= ROW_TOLERANCE
                        and abs(x2 - last_x2) <= ROW_TOLERANCE):
                    chosen = i
                    break
            if chosen is None:
                groups.append([(y, x1, x2)])
            else:
                groups[chosen].append((y, x1, x2))
                matched.add(chosen)
        # A group that did not continue this row is finished.
        keep = []
        for group in groups:
            if group and group[-1][0] == y:
                keep.append(group)
            else:
                closed.append(group)
        groups = keep
    closed.extend(groups)
    out = []
    for group in closed:
        if len(group) < MIN_ROWS or len(group) > MAX_ROWS:
            continue
        ys = [row[0] for row in group]
        x1 = min(row[1] for row in group)
        x2 = max(row[2] for row in group)
        width = x2 - x1 + 1
        if width < min_width or width > max_width:
            continue
        if width / float(len(group)) < MIN_ASPECT:
            continue
        # A bar's edges do not move; a bush's do.
        lefts = [row[1] for row in group]
        rights = [row[2] for row in group]
        spread = max(max(lefts) - min(lefts), max(rights) - min(rights))
        if spread > SPAN_TOLERANCE:
            continue
        out.append((min(ys), max(ys), x1, x2))
    return out


def _isolated(frame, y1: int, y2: int, x1: int, x2: int, kind: str) -> bool:
    """True when the rows just outside the bar are not its own colour.

    A bar is a thin coloured strip over the map; a bush, a joystick or a HUD
    panel continues above and below it. A continuation is a pixel within 45
    of the bar's own colour on every channel. Comparing to *that* instead of
    to 'any warm pixel' is what lets a red bar over pink ground read as a
    bar: measured on a real 1080p frame, a red bar (BGR 58/31/205) stood over
    ground 97/59/132, which is 73 away on the green, while the old warm test
    rejected it.

    The colour is read from inside the fill, near its left edge, never from
    the band's mean: a wounded bar is mostly its dark track, so the mean is a
    mix of green and navy and stops matching the bar's own green. That mean
    was also why a bar at 55% health disappeared: the trophy counter above it
    has a green glow, the single centre column sampled exactly that glow, and
    the strip was thrown away while the player was still alive.

    Above the bar is where the game prints the owner's trophy counter, so the
    row above is only checked for being the bar's *own* colour: the counter's
    pale glow is 73 away from the bar's green and no longer rejects it. The
    rows below keep the strict colour families as well, because that is where
    a bush, the joystick or a HUD panel continues in the same green or cyan
    and must still reject the strip.

    A brawler hiding in a bush is the documented cost; `MIN_BAR_WIDTH` and
    the track are what keep bush strips out there.
    """
    import numpy as np

    height, width = frame.shape[:2]
    if x2 <= x1 or y2 <= y1:
        return False
    mid = max(0, min(height - 1, (y1 + y2) // 2))
    # Three pixels in: the bar's rounded left edge is antialiased.
    own = frame[mid, min(width - 1, x1 + 3)].astype(np.int16)
    cx = (x1 + x2) // 2
    above = y1 - EDGE_MARGIN
    if 0 <= above < height:
        chunk = frame[above, max(0, cx - 2):min(width, cx + 3)].astype(np.int16)
        if chunk.size and float(np.abs(chunk.mean(axis=0) - own).max()) <= 45:
            return False
    for y in (y2 + 2, y2 + 4):
        if y < 0 or y >= height:
            continue
        chunk = frame[y, max(0, cx - 2):min(width, cx + 3)].astype(np.int16)
        if chunk.size == 0:
            continue
        colour = chunk.mean(axis=0)
        if float(np.abs(colour - own).max()) <= 45:
            return False
        blue = float(colour[0])
        green = float(colour[1])
        red = float(colour[2])
        if kind == "ally" and green > 100 and green - red > 20 and green - blue > 20:
            return False
        if kind == "mate" and blue > 120 and blue - red > 40 and green - red > 30:
            return False
    return True


def _track_end(frame, y1: int, y2: int, x2: int, limit: int) -> int:
    """Where the bar's dark track ends to the right of the lit fill.

    A health bar is a dark navy track with a coloured fill from its left
    edge, and only the fill shrinks with damage. Measuring the fill alone made
    a player under half health disappear from the frame entirely - and a
    player who vanishes is a lost match, not a missed bar.

    The test is measured, not guessed: on a real damaged 1080p frame the track
    is BGR 98/48/49 and the pink map right beside it is 83/44/163. So a track
    pixel is dark, blue-led and close to the first track pixel, which is the
    rule in `vanta/track.py`, and that is what stops at the map's red. The lit
    fill itself never reaches this test: the scan starts after its last pixel.
    """
    import numpy as np

    height, width = frame.shape[:2]
    x2 = int(x2)
    stop = min(int(width), int(limit))
    if x2 >= stop - 1:
        return x2
    y = (int(y1) + int(y2)) // 2
    y = max(0, min(height - 1, y))
    # The first pixel decides most candidates: a bar that is not wounded has
    # no track to the right of its fill, and this test used to cost a whole
    # row conversion before saying so, 487 times on one 1080p frame.
    first = frame[y, x2]
    if not track_like(int(first[0]), int(first[1]), int(first[2])):
        return x2
    row = frame[y, x2:stop].astype(np.int16)
    blue, green, red = row[:, 0], row[:, 1], row[:, 2]
    ok = track_like(blue, green, red) & close_to(
        blue, green, red, (row[0][0], row[0][1], row[0][2]))
    # The first unlit pixel is the end. argmin finds it without building an
    # index array for every candidate (472 of them on a 1080p frame).
    index = int(np.argmin(ok))
    return x2 + (index if not ok[index] else len(ok))


def _solid(frame, y1: int, y2: int, x1: int, x2: int, kind: str) -> tuple[int, int] | None:
    """The rows that are one contiguous strip at full resolution, or None.

    Three ammo pips are three runs of the same bright colour that a
    half-scale scan merges into one; at full resolution they are still
    three, and that is what tells a magazine from a health bar.

    Every row of the group is sampled, not one: the health number is printed
    over the bar, and a row that crosses a digit is not solid even though the
    bar is.

    The extent of the solid rows is returned because the outline has to be
    sampled around the bar the fill proves, not around the whole group: the
    trophy counter's glow joins the colour mask above a wounded bar, so the
    group can start several rows above the bar's own border.
    """
    import numpy as np

    height, width = frame.shape[:2]
    x1 = max(0, int(x1))
    x2 = min(width, int(x2))
    y1 = max(0, int(y1))
    # The old loop always sampled at least one row, even for y2 == y1.
    stop = max(y1 + 1, min(height, int(y2)))
    if x2 <= x1 or y1 >= height or stop <= y1:
        return None
    # The block is converted once and the runs are found for all its rows at
    # once: converting every row and calling `_runs` on each cost ~2 ms of a
    # 1080p frame, and this brings it to ~0.4 ms.
    block = frame[y1:stop, x1:x2].astype(np.int16)
    blue, green, red = block[:, :, 0], block[:, :, 1], block[:, :, 2]
    lit = _bar_lit(kind, blue, green, red, strict=True)
    span = x2 - x1
    # The runs of the whole block come back in row order, so the rows are
    # walked with a pointer exactly as `_groups` walks its frame.
    flat = _row_runs(lit, 1)
    position = 0
    total = len(flat)
    top = bottom = None
    for offset in range(lit.shape[0]):
        start = position
        while position < total and flat[position][0] == offset:
            position += 1
        if position - start == 1:
            _row, a, b = flat[start]
            if (b - a + 1) >= span * 0.85:
                if top is None:
                    top = y1 + offset
                bottom = y1 + offset
    return None if top is None else (top, bottom)


def _outlined(frame, y1: int, y2: int, x1: int, x2: int) -> bool:
    """True when the bar is drawn inside its dark border.

    Every real bar carries a near-black outline one or two rows above and
    below the colour. That outline is the one feature a map strip cannot
    fake, and it is what separates a red bar from the red sushi tiles: on the
    real duo capture the ally and mate bars had 29-92% dark pixels in those
    rows while four flat tile strips had 0-1%. The rows are sampled at full
    resolution across the bar's own width, so a tile's darker neighbour does
    not count.

    The border is searched within a few rows of the lit block, not at two
    fixed offsets: above a wounded bar the trophy counter's glow can be part
    of the mask and joins the block, so the bar's real border ends up inside
    the block's own first rows. Four rows of slack on each side find it
    without letting a flat tile through, because the track test has already
    rejected a tile by then.
    """
    import numpy as np

    height, width = frame.shape[:2]
    if x2 <= x1:
        return False
    rows = list(range(y1 - 4, y1 + 2)) + list(range(y2 - 1, y2 + 4))
    for y in rows:
        if y < 0 or y >= height:
            continue
        strip = frame[y, max(0, x1):min(width, x2)].astype(np.int16)
        if strip.size and float((strip.max(axis=1) < 80).mean()) >= 0.25:
            return True
    return False


def _count_pips(frame, bar: Rect) -> int:
    """Ammo pips under a bar: up to three bright runs of about a third each.

    Bright and saturated, in *any* hue: measured on a real 1080p capture the
    lit pip is blue-grey (bgr 182/146/111) and a warm-only mask counted
    zero, which made the player's own bar look like a teammate's and left the
    arming rule unable to ever see a magazine. `read_overhead` already reads
    the pips this way, so this is the same test on the same pixels.

    Only the strip under this one bar is converted to a mask: a full-frame
    mask would cost more than the whole scan for 20 rows of pixels.
    """
    import numpy as np

    span = int(round(bar.width))
    if span < 18:
        return 0
    height, width = frame.shape[:2]
    left = max(0, int(bar.x1) - 4)
    right = min(width, int(bar.x2) + 5)
    top = int(bar.y2) + 2
    bottom = min(height, top + max(6, int(span * 0.22)))
    if bottom <= top or right <= left:
        return 0
    crop = frame[top:bottom, left:right].astype(np.int16)
    top_px = crop.max(axis=2)
    lit = (top_px > 140) & ((top_px - crop.min(axis=2)) > 55)
    slot = span / 3.0
    best = 0
    for y in range(lit.shape[0]):
        runs = _runs(lit[y], 4)
        if 1 <= len(runs) <= 3 and all(
                0.45 * slot <= (b - a + 1) <= 1.45 * slot for a, b in runs):
            # A pip is about a third of the bar and they sit on one line. One
            # lone run is a state (1 of 3), not noise, but it must be pip-sized.
            best = max(best, len(runs))
    return best


def _fill_end(frame, y1: int, y2: int, x1: int, limit: int, kind: str) -> int:
    """Where the bar's lit fill ends, exclusive, at full resolution.

    The half-scale scan quantises the end to two pixels, and a full bar
    whose last four pixels are the rounded cap read 0.964 instead of 1.0.
    This reads the fill on the bar's own rows: every row that starts lit,
    then the first unlit pixel, and the widest end wins (the rounded top
    and bottom are shorter than the centre).
    """
    import numpy as np

    if limit <= x1 or y2 < y1:
        return x1
    block = frame[y1:y2 + 1, x1:limit].astype(np.int16)
    if block.size == 0:
        return x1
    lit = _bar_lit(kind, block[:, :, 0], block[:, :, 1], block[:, :, 2])
    ends = []
    for row in lit:
        if not row[0]:
            continue  # a track row, not a fill row
        off = int(np.argmin(row))
        ends.append((len(row) if off == 0 and row.all() else off, row))
    if not ends:
        return x1
    # The widest row is already read; keep its index so the antialiased edge
    # is measured on that row, not on the row under the counter's glow.
    best = max(ends, key=lambda item: item[0])
    end = x1 + best[0]
    if kind != "enemy" or end >= limit:
        return end
    # An enemy bar's edge is antialiased over two pixels. The strict test
    # stops at the first one (603 on the damaged capture), but the real fill
    # covers 30% of it: health is 38/94 = 0.404, not 36/94 = 0.383. The
    # damaged player's bar is not touched, because its edge is not blended.
    edge_row = y1 + int(np.flatnonzero(lit.any(axis=1))[-1])
    for index, item in enumerate(ends):
        if item[0] == best[0]:
            edge_row = y1 + index
            break
    middle = max(0, min(frame.shape[0] - 1, edge_row))
    fill = frame[middle, min(limit - 1, x1 + 3)].astype(np.int16)
    track = frame[middle, max(x1 + 3, limit - 2)].astype(np.int16)
    span = (fill - track).astype(np.int64)
    norm = int(np.dot(span, span))
    if norm == 0:
        return end
    for x in range(end, min(limit, end + 2)):
        pixel = frame[middle, x].astype(np.int64)
        coverage = int(np.dot(pixel - track.astype(np.int64), span)) / norm
        if coverage < 0.25:
            break
        end = x + 1
    return end


def _confirm(frame, fy1: int, fy2: int, fx1: int, fx2: int, kind: str,
             floor: int, ceiling: int) -> Bar | None:
    """Turn one half-scale candidate into a Bar, or None if it is not one.

    The scan only proposes. At full resolution a bar must widen by its dark
    track, sit isolated from its own colour, be one solid strip, carry a dark
    outline, and - for the player - show ammo pips. Each test is cheap and
    each one rejects a different map shape, so all of them run.
    """
    import numpy as np

    height = int(frame.shape[0])
    # The track first: it is one row scan and the strongest filter, so the map
    # slivers the loose colour mask proposes never reach the rest.
    track_x2 = _track_end(frame, fy1, fy2, fx2,
                          fx2 + int(MAX_BAR_WIDTH * height))
    width_now = track_x2 - fx1
    # The track is the bar's real width. A short fill without one is a leaf
    # or a HUD sliver, and a very wide one is a panel.
    if width_now < floor or width_now > ceiling:
        return None
    if not _isolated(frame, fy1, fy2, fx1, fx2, kind):
        return None
    solid = _solid(frame, fy1, fy2, fx1, fx2, kind)
    if solid is None:
        return None
    # The outline is sampled around the rows the fill really lights, not
    # around the whole group: the counter's glow stretches the group upwards
    # and its border is not the bar's.
    if not _outlined(frame, solid[0], solid[1] + 1, fx1, track_x2):
        return None
    rect = Rect(float(fx1), float(fy1), float(track_x2), float(fy2))
    pips = _count_pips(frame, rect) if kind == "ally" else 0
    # The fill end at full resolution, with the cap rule: a full bar's last
    # few dark pixels are the rounded edge, not health. The edge is only a cap
    # when it does not span every bar row: real dark track, even the last 1 px
    # of a 99% bar, runs from the bottom to the top. The old width-only rule
    # read a 96% bar as 100%, which is the wrong way to round health.
    fill_end = _fill_end(frame, solid[0], solid[1], fx1, track_x2, kind)
    if fill_end < track_x2:
        block = frame[solid[0]:solid[1] + 1, fx1:track_x2].astype(np.int16)
        dark = track_like(block[:, :, 0], block[:, :, 1], block[:, :, 2])
        if dark.size:
            dark[:, :max(0, fill_end - fx1)] = False
            dark_rows = int(dark.any(axis=1).sum())
            if dark_rows < dark.shape[0]:
                fill_end = track_x2
    fill = (fill_end - fx1) / float(max(1, width_now))
    return Bar(rect, kind == "ally", pips, mate=(kind == "mate"),
               fill=max(0.0, min(1.0, fill)))


def _scan_bars(frame) -> list[tuple[Bar, tuple[int, int, int, int, str]]]:
    """A full scan, keeping the exact candidate that confirmed each bar.

    `BarDetector` uses these windows to bound the next fast scan instead of
    scanning the whole frame again. The candidate, not the final bar rect,
    is the cached unit: `_confirm` grows the track from the candidate and
    re-running it with the final rect changed the fill by 1.3 pp at 720p.
    """
    if frame is None or getattr(frame, "shape", (0, 0))[0] < 40:
        return []
    try:
        import numpy as np  # noqa: F401
    except ImportError:      # pragma: no cover - live extras are optional
        return []
    height = int(frame.shape[0])
    width = int(frame.shape[1])
    small = frame[::DETECT_SCALE, ::DETECT_SCALE]
    sheight, swidth = int(small.shape[0]), int(small.shape[1])
    ally_mask, mate_mask, enemy_mask = _masks(small)
    # The scan may propose a short fill: a wounded bar's fill is short and the
    # track behind it is what says it is a bar. The real width is checked
    # after the track is read, at full resolution.
    scan_min = max(4, int(SCAN_MIN_BAR_WIDTH * sheight))
    max_width = max(scan_min + 6, int(MAX_BAR_WIDTH * sheight))
    floor = max(8, int(MIN_BAR_WIDTH * height))
    ceiling = max(floor + 6, int(MAX_BAR_WIDTH * height))
    bars: list[tuple[Bar, tuple[int, int, int, int, str]]] = []
    for mask, kind in ((ally_mask, "ally"), (mate_mask, "mate"),
                       (enemy_mask, "enemy")):
        for y1, y2, x1, x2 in _groups(mask, scan_min, max_width):
            # The control cluster is drawn in the same greens as an ally bar.
            # Only the corner is excluded, not the whole lower-right quadrant:
            # a teammate really can stand at 75% width and 70% height.
            if (kind == "ally" and x1 > swidth * 0.78
                    and y1 > sheight * 0.82):
                continue
            # The score panel in the top-right corner draws the two players'
            # trophy totals on cyan strips: two "teammates" at 81% width and
            # 12% height, on a frame whose real teammate is nowhere near that
            # corner. A teammate that really stands there is lost, and that
            # is the cheaper mistake: a phantom teammate walks the brain
            # toward the HUD.
            if kind == "mate" and x1 > swidth * 0.70 and y2 < sheight * 0.22:
                continue
            # Read the edges and the pips at full resolution: the scan found
            # the candidate, `_confirm` decides whether it is real.
            fx1, fx2 = x1 * DETECT_SCALE, min(width, (x2 + 1) * DETECT_SCALE)
            fy1, fy2 = y1 * DETECT_SCALE, min(height, (y2 + 1) * DETECT_SCALE)
            bar = _confirm(frame, fy1, fy2, fx1, fx2, kind, floor, ceiling)
            if bar is not None:
                bars.append((bar, (fy1, fy2, fx1, fx2, kind)))
    return bars


def find_bars(frame) -> list[Bar]:
    """Every health bar in a frame, player first is not implied."""
    return [bar for bar, _candidate in _scan_bars(frame)]


def pick_player(bars: list[Bar], width: int, height: int) -> Bar | None:
    """The player's bar: pips first, then the bar at the camera's anchor.

    The camera follows the player, so the player's *bar* sits at a fixed spot
    near the middle of the frame (measured at 0.41 of the height on the
    calibration capture), and teammates are elsewhere. A bar is only the
    player if it is close to that anchor.

    When the magazine is empty there are no lit pips, and a teammate standing
    over the anchor must not become the player: that would keep the stage in
    MATCH and send input while the real player is dead or off screen. The
    fallback is therefore tight, and no match at all is a valid answer.
    """
    anchor_x, anchor_y = width * 0.5, height * 0.41
    piped = [bar for bar in bars if bar.pips]
    if piped:
        best = min(piped, key=lambda bar: (
            (bar.rect.center[0] - anchor_x) ** 2
            + (bar.rect.center[1] - anchor_y) ** 2))
        if abs(best.rect.center[0] - anchor_x) <= width * 0.10:
            return best
        return None
    allies = [bar for bar in bars if bar.ally]
    if not allies:
        return None
    best = min(allies, key=lambda bar: (
        (bar.rect.center[0] - anchor_x) ** 2
        + (bar.rect.center[1] - anchor_y) ** 2))
    if (abs(best.rect.center[0] - anchor_x) > width * 0.05
            or abs(best.rect.center[1] - anchor_y) > height * 0.08):
        return None
    return best


class BarDetector:
    """Detector protocol over `find_bars`: player, enemies and teammates.

    It answers the same `Detection` list `build_world` already consumes, so
    the rest of the engine does not know whether a model or this produced a
    frame. Health and ammo still come from `HudReader`; this only says where
    the bodies are.

    On top of one frame it keeps identity across frames, which is the one
    thing a still frame cannot say: `Bar.id` and `Bar.frames`. `hold` is what
    it still remembers of a bar that is missing right now, so a flash over
    the HUD for a frame or three does not turn one enemy into two, and `ids`
    is how many identities it has handed out: two enemies walking for a
    minute should be a handful, not one per frame.
    """

    def __init__(self, width: int = 1280, height: int = 720):
        self.width = width
        self.height = height
        self.bars: list[Bar] = []
        self.frames = 0
        self.ids = 0
        # Bars seen last frame, then bars that are missing now: one dict per
        # body, {"id", "ally", "x", "y", "frames", "missing"}. Position
        # is the identity, never the list order: the scan is row-major and
        # NMS reorders, so an index would hand one body's history to another.
        self.track: list[dict] = []
        self.hold: list[dict] = []
        self.matched = 0        # bars that came back from a held id
        # Exact candidate windows from the last scan, with the frame shape
        # they belong to. The next frames re-run the half-scale group scan on
        # the rows around each window, so the candidate is derived from the
        # current pixels exactly like a full scan; a bar that left its band
        # forces a full scan in the same frame.
        self._candidates: list[tuple[int, int, int, int, str]] | None = None
        self._candidate_shape: tuple[int, int] | None = None
        self._candidate_age = 0

    def _band_scan(self, frame):
        """Re-find the cached bars in their row bands, or None for a full scan.

        This is not a re-confirmation of an old window: `_masks`, `_groups`
        and `_confirm` run on the current frame, restricted to the rows a
        cached bar can have moved into, and only for that bar's colour. The
        result is the same candidate a full scan would build for those bars,
        so the reading is the current frame's, not the cached one. A bar that
        left its band, vanished or changed shape leaves its kind short and
        returns None; the caller then scans the whole frame.
        """
        height = int(frame.shape[0])
        width = int(frame.shape[1])
        small = frame[::DETECT_SCALE, ::DETECT_SCALE]
        sheight, swidth = int(small.shape[0]), int(small.shape[1])
        scan_min = max(4, int(SCAN_MIN_BAR_WIDTH * sheight))
        max_width = max(scan_min + 6, int(MAX_BAR_WIDTH * sheight))
        floor = max(8, int(MIN_BAR_WIDTH * height))
        ceiling = max(floor + 6, int(MAX_BAR_WIDTH * height))
        import numpy as np

        bands: set[tuple[int, int, int, int, str]] = set()
        wanted: dict[str, int] = {}
        for fy1, fy2, fx1, fx2, kind in self._candidates or ():
            bands.add((max(0, fy1 // DETECT_SCALE - BAND_PAD),
                       min(sheight, fy2 // DETECT_SCALE + BAND_PAD + 1),
                       max(0, fx1 // DETECT_SCALE - BAND_PAD_X),
                       min(swidth, fx2 // DETECT_SCALE + BAND_PAD_X + 1),
                       kind))
            wanted[kind] = wanted.get(kind, 0) + 1
        found: dict[str, int] = {}
        pairs: list = []
        seen: set = set()
        bars_seen: set = set()
        for sy1, sy2, sx1, sx2, kind in sorted(bands):
            image = small[sy1:sy2, sx1:sx2].astype(np.int16)
            blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
            # The enemy scan is the loose one at half scale, exactly as in
            # `_masks`; using the strict test here would drop real bars.
            mask = _bar_lit(kind, blue, green, red, strict=(kind != "enemy"))
            for y1, y2, x1, x2 in _groups(mask, scan_min, max_width):
                # A group that touches the crop is cut by it, and a cut bar is
                # not the bar a full scan would read. The cached bar sits
                # `BAND_PAD`/`BAND_PAD_X` away from every edge, so this only
                # drops a stranger; it is re-found by the scheduled scan.
                if ((sy1 > 0 and y1 <= 0)
                        or (sy2 < sheight and y2 >= sy2 - sy1 - 1)
                        or (sx1 > 0 and x1 <= 0)
                        or (sx2 < swidth and x2 >= sx2 - sx1 - 1)):
                    continue
                gy1, gy2 = y1 + sy1, y2 + sy1
                gx1, gx2 = x1 + sx1, x2 + sx1
                if kind == "ally" and gx1 > swidth * 0.78 and gy1 > sheight * 0.82:
                    continue
                if kind == "mate" and gx1 > swidth * 0.70 and gy2 < sheight * 0.22:
                    continue
                candidate = (gy1 * DETECT_SCALE,
                             min(height, (gy2 + 1) * DETECT_SCALE),
                             gx1 * DETECT_SCALE,
                             min(width, (gx2 + 1) * DETECT_SCALE), kind)
                if candidate in seen:
                    continue
                seen.add(candidate)
                bar = _confirm(frame, *candidate, floor, ceiling)
                if bar is None:
                    continue
                key = (bar.kind, bar.rect, bar.fill, bar.pips)
                if key in bars_seen:
                    continue
                bars_seen.add(key)
                found[kind] = found.get(kind, 0) + 1
                pairs.append((bar, candidate))
        if any(found.get(kind, 0) < count for kind, count in wanted.items()):
            return None
        # A count is not enough: one same-kind bar could replace another and
        # keep the total. Every cached bar must be present at its own place.
        if not self._covers(self._candidates or (), pairs):
            return None
        # Same order a full scan produces: colour pass, then row, then left.
        order = {"ally": 0, "mate": 1, "enemy": 2}
        pairs.sort(key=lambda pair: (order[pair[1][4]],
                                     pair[0].rect.y1, pair[0].rect.x1))
        return pairs

    @staticmethod
    def _covers(cached, pairs) -> bool:
        """True when every cached bar has a found bar at its own position.

        Matching is one-to-one, by colour and centre, with a radius of a bar
        and a half. A same-kind stranger that took a vanished bar's place is
        outside that radius and sends the frame to a full scan instead of
        being reported as the missing body.
        """
        used: set[int] = set()
        for fy1, fy2, fx1, fx2, kind in cached:
            cx = (fx1 + fx2) / 2.0
            cy = (fy1 + fy2) / 2.0
            limit = max(80.0, (fx2 - fx1) * 1.5)
            best = None
            for index, (_bar, found) in enumerate(pairs):
                if index in used or found[4] != kind:
                    continue
                distance = (abs((found[2] + found[3]) / 2.0 - cx)
                            + abs((found[0] + found[1]) / 2.0 - cy))
                if distance <= limit and (best is None or distance < best[0]):
                    best = (distance, index)
            if best is None:
                return False
            used.add(best[1])
        return True

    def detect(self, frame) -> list[Detection]:
        height = int(getattr(frame, "shape", (self.height,))[0] or self.height)
        width = int(getattr(frame, "shape", (0, self.width))[1] or self.width)
        shape = (height, width)
        can_cache = width >= CACHE_MIN_WIDTH and height >= CACHE_MIN_HEIGHT
        cache_ready = (can_cache and self._candidates
                       and self._candidate_shape == shape)
        bars = None
        # An empty cache is a menu with no bars, and a changed frame there is
        # a transition: it scans immediately so the first match frame after
        # the launcher is not delayed. With bars cached, two frames in three
        # re-find them in their bands and only every third frame runs the
        # full scan that can discover a bar outside every band.
        if cache_ready and self._candidate_age < SCAN_EVERY - 1:
            pairs = self._band_scan(frame)
            if pairs is not None:
                self._candidates = [candidate for _bar, candidate in pairs]
                self._candidate_age += 1
                bars = [bar for bar, _candidate in pairs]
        if bars is None:
            pairs = _scan_bars(frame)
            self._candidates = [candidate for _bar, candidate in pairs]
            self._candidate_shape = shape
            self._candidate_age = 0
            bars = [bar for bar, _candidate in pairs]
        self._identify(bars)
        self.bars = bars
        self.frames += 1
        player = pick_player(bars, width, height)
        out: list[Detection] = []
        if player is not None:
            # No `fill` here: the player's health comes from `read_overhead`,
            # which walks the bar for ammo anyway. Only the enemy HUD reads
            # a detection's fill, so filling this one would be dead data.
            out.append(Detection(PLAYER, player.body, 0.99))
        for bar in bars:
            if bar is player:
                continue
            cls = TEAMMATE if (bar.ally or bar.mate) else ENEMY
            out.append(Detection(cls, bar.body, 0.90, fill=bar.fill))
        return out

    def _identify(self, bars: list[Bar]) -> None:
        """Give every bar the id it had last frame, by position.

        A bar within `IDENTITY_RADIUS` of last frame's is the same body and
        keeps its id and its frame count. An unmatched bar adopts a held id
        when it is back inside `HOLD_FRAMES` frames, and is given a new id
        otherwise: a bar that reappears across the map is a new brawler, not
        the old one walking there.
        """
        track: list[dict] = []
        for kind in ("ally", "mate", "enemy"):
            mine = [(index, bar) for index, bar in enumerate(bars)
                    if bar.kind == kind]
            track.extend(self._identify_side(mine, kind))
        kept = {entry["id"] for entry in track}
        # Every entry that was not matched ages by one frame, and the ones
        # that pass the hold are forgotten, so an id never lives forever.
        missed: list[dict] = []
        for entry in self.track + self.hold:
            if entry["id"] in kept:
                continue
            entry["missing"] = int(entry.get("missing", 0)) + 1
            if entry["missing"] <= HOLD_FRAMES:
                missed.append(entry)
        self.track = track
        self.hold = missed

    def _identify_side(self, mine: list, kind: str) -> list[dict]:
        """Identify one class of bar: an id never crosses a colour.

        A cyan teammate and a red enemy can stand inside one match radius; the
        colours never swap between frames, so an id that did would make the
        brain's per-enemy history follow a teammate. The three classes are
        matched separately for exactly that reason.
        """
        old = [entry for entry in self.track if entry.get("kind") == kind]
        ghosts = [entry for entry in self.hold if entry.get("kind") == kind
                  and int(entry.get("missing", 0)) <= HOLD_FRAMES]
        centres = [bar.rect.center for _index, bar in mine]
        pairs, fresh = pair([(entry["x"], entry["y"]) for entry in old],
                            centres, IDENTITY_RADIUS)
        seen = {index: old[oi] for oi, index in pairs}
        # Only the bars that are actually back may adopt a held id: pairing
        # every new bar against every ghost would hand one ghost to two bars
        # whenever a detection is split in two.
        if ghosts and fresh:
            adopted, _left = pair([(entry["x"], entry["y"]) for entry in ghosts],
                                   [centres[index] for index in fresh],
                                   IDENTITY_RADIUS)
            for gi, fi in adopted:
                seen[fresh[fi]] = ghosts[gi]
        out: list[dict] = []
        for index, ((_source, bar), position) in enumerate(
                zip(mine, centres, strict=False)):
            entry = seen.get(index)
            if entry is None:
                self.ids += 1
                entry = {"id": self.ids, "kind": kind, "x": position[0],
                         "y": position[1], "frames": 0, "missing": 0}
            elif entry.get("missing"):
                self.matched += 1
            bar.id = int(entry["id"])
            bar.frames = int(entry.get("frames", 0)) + 1
            entry.update({"x": position[0], "y": position[1],
                          "frames": bar.frames, "missing": 0})
            out.append(entry)
        return out

    def reset(self) -> None:
        """Forget every identity: a new session starts at ally#1."""
        self.bars = []
        self.frames = 0
        self.ids = 0
        self.track = []
        self.hold = []
        self.matched = 0
        self._candidates = None
        self._candidate_shape = None
        self._candidate_age = 0


def describe(bars: list[Bar]) -> str:
    """One line for a calibration run."""
    if not bars:
        return "no health bars"
    parts = []
    for bar in bars:
        parts.append("%s %dx%d%s" % (
            bar.kind,
            int(bar.rect.width), int(bar.rect.height),
            " +%dpips" % bar.pips if bar.pips else ""))
    return ", ".join(parts)
