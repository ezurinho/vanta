"""Shells in the air.

A brawler that only sees bodies plays like a brawler that cannot read a shot:
it walks into the line of fire and calls it a retreat. This module turns the
projectiles a detector reports into the two things a good player actually uses:

* where each shell *will* be, and whether it will reach this body (a closest
  approach test, not a distance test);
* where to step so it will not: off the line of *every* shell that reaches
  this body, not just the nearest one. The perpendicular to one shell is the
  line of the other when two converge, so the step is searched around the
  body and the worst shell decides what is safe.

It also keeps the enemy's firing cadence: a brawler that just emptied its
magazine is a brawler that cannot answer for the next reload, and that window
is the one worth pushing into.

Pure maths over plain tuples, so the bench and the tests exercise the same
code the live loop does.
"""
from __future__ import annotations

import math

from .tracking import pair

# A shell matched to a previous one further than this is a new shell, not the
# same one moved: enemy shots travel about ten tiles a frame at 30 fps.
MATCH_GAP = 220.0
# Closest-approach horizon: how far ahead a shell is still worth reacting to.
HORIZON = 1.2
# The body is hit inside this many body radii of the flight path.
HIT_MARGIN = 1.35
# A dodge searches directions around the body, because a shell is a line and
# two crossing lines have no perpendicular that clears both: the step that
# survives a crossfire is a diagonal between them, further than one shell
# needs. Sixteen directions and three lengths keep the search cheap enough
# to run every frame.
STEPS = 16
SCALES = (1.0, 1.4, 1.9)


def centers(boxes) -> list[tuple[float, float]]:
    return [box.center if hasattr(box, "center") else (box[0], box[1]) for box in boxes]


def track(previous, boxes, dt: float, now: float | None = None) -> list[dict]:
    """Advance the shell tracks by one frame.

    Identity is position, as everywhere else in this project: a detector
    reorders boxes, so an index would hand one shell's velocity to another.
    """
    older = list(previous or [])
    fresh = centers(boxes)
    if dt is None or dt <= 0.0:
        dt = 1.0 / 30.0
    kept: list[dict] = []
    for point in fresh:
        best = None
        best_gap = None
        for index, shot in enumerate(older):
            gap = math.hypot(point[0] - shot["x"], point[1] - shot["y"])
            if gap <= MATCH_GAP and (best_gap is None or gap < best_gap):
                best, best_gap = index, gap
        if best is None:
            kept.append({"x": point[0], "y": point[1], "vx": 0.0, "vy": 0.0,
                         "seen": now if now is not None else 0.0, "frames": 1})
            continue
        shot = older.pop(best)
        vx = (point[0] - shot["x"]) / dt
        vy = (point[1] - shot["y"]) / dt
        speed = math.hypot(vx, vy)
        # A shell standing still between two frames is a detector flicker, not
        # a stopped bullet: keep the velocity it had instead of zeroing it.
        if speed < 1.0:
            vx, vy = shot.get("vx", 0.0), shot.get("vy", 0.0)
        kept.append({"x": point[0], "y": point[1], "vx": vx, "vy": vy,
                     "seen": now if now is not None else shot.get("seen", 0.0),
                     "frames": int(shot.get("frames", 1)) + 1})
    return kept


def incoming(shots, origin, radius: float, horizon: float = HORIZON) -> list[dict]:
    """Shells whose path reaches this body within `horizon` seconds.

    Closest approach, not current distance: a shell aimed at where the body
    was already misses a body that moved, and one aimed ahead can hit from a
    distance that looks safe right now.
    """
    if not shots or origin is None:
        return []
    hits = []
    for shot in shots:
        vx, vy = shot.get("vx") or 0.0, shot.get("vy") or 0.0
        speed2 = vx * vx + vy * vy
        if speed2 < 1.0:
            continue
        dx, dy = origin[0] - shot["x"], origin[1] - shot["y"]
        t = (dx * vx + dy * vy) / speed2
        if t < 0.0 or t > horizon:
            continue
        miss = math.hypot(dx - vx * t, dy - vy * t)
        if miss > radius * HIT_MARGIN:
            continue
        hits.append({"x": shot["x"], "y": shot["y"], "vx": vx, "vy": vy,
                     "ttc": t, "miss": miss})
    hits.sort(key=lambda shot: shot["ttc"])
    return hits


def dodge(origin, shots, radius: float, tile_px: float, walls=(),
          step_tiles: float = 2.2,
          close_in: bool = False) -> tuple[float, float] | None:
    """Where to step to get off the line of every shell that reaches us.

    One shell is a line, and the shortest way off it is the perpendicular:
    that is the step measured on the sandbox and there is no reason to look
    further. Two shells that converge are a different question, because the
    perpendicular to one is the line of the other: standing there is not a
    dodge, it is stepping in front of the second shooter. So a crossfire is
    searched around the body, with the worst shell deciding, and a single
    shell that clears everything keeps the plain step it always had.

    The fallback is still the old one: both flanks wall means back along the
    nearest shell, which is a smaller improvement than standing still.
    """
    threats = incoming(shots, origin, radius)
    if not threats:
        return None
    step = max(tile_px, 1.0) * step_tiles
    lead = threats[0]
    speed = math.hypot(lead["vx"], lead["vy"])
    if speed < 1.0:
        return None
    ux, uy = lead["vx"] / speed, lead["vy"] / speed
    plain = _one_shell(origin, lead, step, walls, close_in, ux, uy, tile_px)
    safe = radius * HIT_MARGIN
    if plain is not None and _clearance(plain, threats) >= safe:
        # The perpendicular clears every shell on screen: a volley on one line
        # is not a crossfire, and the plain step is the one already measured.
        return plain
    best = None
    best_key = None
    for scale in SCALES:
        for k in range(STEPS):
            angle = 2.0 * math.pi * k / STEPS
            cx, cy = math.cos(angle), math.sin(angle)
            if close_in and cx * ux + cy * uy > -0.05:
                # A shotgun that dodges backwards never gets to shoot: the
                # step that is worth taking reaches towards the shooter.
                continue
            point = (origin[0] + cx * step * scale,
                     origin[1] + cy * step * scale)
            if _blocked(point, walls):
                continue
            clearance = _clearance(point, threats)
            # The worst shell decides, not the first one: a step that clears
            # the nearest shell and sits on another one's line is not a dodge,
            # it is standing in front of the second shooter.
            penalty = max(0.0, safe - clearance)
            travel = math.hypot(point[0] - origin[0], point[1] - origin[1])
            # Of two steps that clear everything, the one nearest the old
            # perpendicular is the smaller change to how the bot already moves.
            turn = abs(_wrap(angle - math.atan2(ux, -uy)))
            key = (round(penalty, 6), round(travel, 6), round(turn, 6))
            if best_key is None or key < best_key:
                best, best_key = point, key
    if best is not None:
        return best
    back = max(tile_px, 1.0) * 1.6
    return (origin[0] - ux * back, origin[1] - uy * back)


def _one_shell(origin, shot, step: float, walls, close_in: bool,
               ux: float, uy: float,
               tile_px: float) -> tuple[float, float] | None:
    """The step the single-shell rule measured: one perpendicular, one side.

    Kept verbatim, because it is the path every measured match in the bench
    took: a crossfire fix that also moved the ordinary dodge would be a new
    bot measured against the old numbers.
    """
    best = None
    best_score = None
    for side in (1.0, -1.0):
        point = (origin[0] - uy * side * step, origin[1] + ux * side * step)
        if close_in:
            # The shell travels from the shooter towards this body, so the way
            # to close the gap is against its own direction.
            point = (point[0] - ux * step * 0.5, point[1] - uy * step * 0.5)
        blocked = _blocked(point, walls)
        # Closer to the shell's current position is worse: the shell is not a
        # point, it is a line, and leaving along it is the slowest way out.
        gap = math.hypot(point[0] - shot["x"], point[1] - shot["y"])
        score = (1000.0 if blocked else 0.0) - gap * 0.01 + (0.0 if side > 0 else 0.5)
        if best_score is None or score < best_score:
            best, best_score = point, score
    if best is not None and best_score is not None and best_score < 1000.0:
        return best
    back = max(tile_px, 1.0) * 1.6
    return (origin[0] - ux * back, origin[1] - uy * back)


def _wrap(angle: float) -> float:
    """An angle between two steps, in [0, pi]: a turn has no sign here."""
    angle = abs(angle) % (2.0 * math.pi)
    return angle if angle <= math.pi else 2.0 * math.pi - angle


def _clearance(point, threats) -> float:
    """How far a still body at `point` is from every shell's line.

    A shell is a line, not a point: the body is hit if its distance to that
    line is inside the hit margin, and the line that comes closest decides.
    The shell that has already gone past the point cannot come back, so it is
    not counted.
    """
    best = None
    for shot in threats:
        speed = math.hypot(shot["vx"], shot["vy"])
        if speed < 1.0:
            continue
        dx, dy = point[0] - shot["x"], point[1] - shot["y"]
        ahead = (dx * shot["vx"] + dy * shot["vy"]) / speed
        if ahead < 0.0:
            continue
        miss = abs(dx * shot["vy"] - dy * shot["vx"]) / speed
        if best is None or miss < best:
            best = miss
    return math.inf if best is None else best


def _blocked(point, walls) -> bool:
    for wall in walls or ():
        try:
            if wall.contains(point):
                return True
        except AttributeError:
            continue
    return False


def escape_area(origin, areas, tile_px: float) -> tuple[float, float] | None:
    """Nearest way out of a super's ground area (a zone, a turret's field)."""
    if origin is None:
        return None
    for area in areas or ():
        try:
            if not area.contains(origin):
                continue
        except AttributeError:
            continue
        gaps = (
            (abs(origin[0] - area.x1), (area.x1 - tile_px, origin[1])),
            (abs(area.x2 - origin[0]), (area.x2 + tile_px, origin[1])),
            (abs(origin[1] - area.y1), (origin[0], area.y1 - tile_px)),
            (abs(area.y2 - origin[1]), (origin[0], area.y2 + tile_px)),
        )
        return min(gaps, key=lambda item: item[0])[1]
    return None


class Guns:
    """One firing model per enemy body.

    The cadence below answers "did somebody shoot", which in a fight against
    two bodies is almost always yes: the bot walks in while the second gun is
    still loaded. Each body keeps its own last shot and reload estimate, and a
    new shell is attributed to the body it could have come from - the nearest
    one behind it. Bodies are matched one to one through `tracking.pair`, the
    same matcher every other track uses, so two enemies close together cannot
    both inherit one gun.
    """

    # A shell appears at the muzzle. Further than this from every body and it
    # is a detector flicker or a ground effect, not a shot.
    SEEN_TILES = 3.5
    # A body that moved further than this between two frames is a different
    # body: its gun is forgotten rather than handed to a stranger.
    TRACK_TILES = 3.0
    # A shell is born with no velocity - there is no previous frame to
    # difference - so at birth the only evidence is the muzzle: a body this
    # close to it. After that the direction test does the work.
    BIRTH_TILES = 2.0

    def __init__(self, alpha: float = 0.25, prior: float | None = None):
        self.alpha = alpha
        try:
            self.prior = float(prior) if prior else None
        except (TypeError, ValueError):
            self.prior = None
        self.tracks: list[dict] = []

    def observe(self, now: float, shots, enemies, tile_px: float,
                player=None, mates=()) -> None:
        """Advance every gun by a frame: move its body, then count its shots."""
        points = centers(enemies)
        old = [(gun["x"], gun["y"]) for gun in self.tracks]
        pairs, _fresh = pair(old, points, self.TRACK_TILES * tile_px)
        carried = {ni: self.tracks[oi] for oi, ni in pairs}
        tracks = []
        for index, point in enumerate(points):
            gun = carried.get(index)
            tracks.append({"x": point[0], "y": point[1],
                           "last": gun["last"] if gun else None,
                           "interval": gun["interval"] if gun else self.prior})
        self.tracks = tracks

        for shot in shots:
            # Only the frame a shell appears: a shell already tracked was
            # counted when it was born.
            if int(shot.get("frames", 1)) > 1:
                continue
            vx, vy = shot.get("vx") or 0.0, shot.get("vy") or 0.0
            speed = math.hypot(vx, vy)
            # A shell born at a friendly body can be a friendly shot: the
            # player's or the teammate's. It belongs to an enemy only when
            # that body is the closest one, which is still true point-blank.
            born_to_friend = None
            friends = centers(mates or ())
            if player is not None:
                friends.append((player[0], player[1]))
            for friend in friends:
                gap = math.hypot(shot["x"] - friend[0], shot["y"] - friend[1])
                if born_to_friend is None or gap < born_to_friend:
                    born_to_friend = gap
            best, gap = None, None
            for gun in self.tracks:
                dx, dy = shot["x"] - gun["x"], shot["y"] - gun["y"]
                dist = math.hypot(dx, dy)
                reach = (self.SEEN_TILES if speed >= 1.0 else self.BIRTH_TILES) * tile_px
                if dist > reach:
                    continue
                if born_to_friend is not None and born_to_friend < dist:
                    continue
                # The body has to be behind the shell: a shell flying at a
                # body did not come out of it. Without a velocity yet the
                # muzzle distance is all there is, which is why birth uses a
                # tighter radius instead of a direction.
                if speed >= 1.0 and dx * vx + dy * vy < -0.15 * dist * speed:
                    continue
                if gap is None or dist < gap:
                    best, gap = gun, dist
            if best is not None:
                self._note(best, now)

    def _note(self, gun: dict, now: float) -> None:
        last = gun["last"]
        gun["last"] = now
        if last is None:
            return
        gap = now - last
        # One volley is not a reload: a burst of shells shares a frame or a few.
        if gap < 0.12 or gap > 10.0:
            return
        interval = gun["interval"]
        gun["interval"] = (gap if interval is None
                           else interval * (1.0 - self.alpha) + gap * self.alpha)

    def reloading(self, now: float, share: float = 0.65) -> list[list[float]]:
        """Centres of the bodies whose gun should still be empty."""
        out = []
        for gun in self.tracks:
            if gun["last"] is None or gun["interval"] is None:
                continue
            if now - gun["last"] >= gun["interval"] * share:
                out.append([gun["x"], gun["y"]])
        return out


class Cadence:
    """How often the enemies actually fire.

    A reload is the only time a brawler cannot answer, so its length is the
    difference between trading damage and walking into a loaded gun. Learned
    in the match from the shells that appear, with a slow average so one quiet
    second does not rewrite it.
    """

    def __init__(self, alpha: float = 0.25, prior: float | None = None):
        self.alpha = alpha
        # A previous match's rhythm, so the first push of this one already
        # knows roughly how long a magazine lasts.
        try:
            self.interval: float | None = float(prior) if prior else None
        except (TypeError, ValueError):
            self.interval = None
        self.last = None
        self._seen = 0

    def observe(self, now: float, shells: int) -> None:
        """Call once per frame with the number of enemy shells on screen."""
        if shells <= self._seen:
            self._seen = shells
            return
        self._seen = shells
        if self.last is None:
            self.last = now
            return
        gap = now - self.last
        # Anything under a frame or over ten seconds is a stale count, not a
        # reload: a wave of three shells from one volley is not three volleys.
        # The clock keeps the *start* of a volley, so the burst after it cannot
        # shorten the interval it measures.
        if gap < 0.12 or gap > 10.0:
            return
        self.last = now
        if self.interval is None:
            self.interval = gap
        else:
            self.interval = self.interval * (1.0 - self.alpha) + gap * self.alpha

    def since(self, now: float) -> float | None:
        if self.last is None:
            return None
        return max(0.0, now - self.last)

    def punish_window(self, now: float, share: float = 0.65) -> bool:
        """True while the enemy is most likely still reloading."""
        if self.interval is None:
            return False
        gap = self.since(now)
        return gap is not None and gap >= self.interval * share
