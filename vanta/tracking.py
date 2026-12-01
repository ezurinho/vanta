"""Enemy identity across frames: position, never list order.

NMS reorders detections between frames, so an index would hand one enemy's
health or velocity to another. Every matcher in the engine pairs by
proximity through this module, with one radius for the whole pipeline.
"""
from __future__ import annotations

# px between frames. A brawler at 2.4 tiles/s moves ~1.5 px per frame at
# 60 Hz, so 120 px is generous for animation and still far below the gap
# between two different enemies on screen.
MATCH_RADIUS = 120.0


def nearest(point, candidates, radius: float = MATCH_RADIUS, skip=None):
    """Index of the candidate closest to `point`, or None outside `radius`."""
    best, best_gap = None, radius * radius
    used = skip or ()
    for i, cand in enumerate(candidates):
        if i in used:
            continue
        gap = (cand[0] - point[0]) ** 2 + (cand[1] - point[1]) ** 2
        if gap <= best_gap:
            best, best_gap = i, gap
    return best


def pair(old, new, radius: float = MATCH_RADIUS):
    """Greedy one-to-one pairing by proximity.

    Returns (pairs, unmatched_new), the pairs being (old_index, new_index)
    in old order. An old entry is never reused, so two enemies close
    together cannot both claim the same detection.
    """
    used = set()
    pairs = []
    for oi, point in enumerate(old):
        ni = nearest(point, new, radius, used)
        if ni is not None:
            used.add(ni)
            pairs.append((oi, ni))
    return pairs, [ni for ni in range(len(new)) if ni not in used]
