"""Enemy identity across frames: position, never list order.

NMS reorders detections between frames, so an index would hand one enemy's
health or velocity to another. Every matcher in the engine pairs by
proximity through this module, with one radius for the whole pipeline.
"""
from __future__ import annotations

import math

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
    """One-to-one pairing: as many matches as possible, then nearest.

    Returns (pairs, unmatched_new), the pairs being (old_index, new_index)
    in old order. An old entry is never reused, so two enemies close
    together cannot both claim the same detection. A closest-edge-first
    pass could drop a second valid pair (old1 picks the only new1, old0 has
    no new0), and a maximum-cardinality pass alone could take a nearer
    edge that makes the total distance worse. This is a min-cost,
    maximum-cardinality assignment: fewer unmatched bodies first, lower
    total distance second.
    """
    limit = radius * radius
    n_old, n_new = len(old), len(new)
    if not n_old or not n_new:
        return [], list(range(n_new))
    source = 0
    old_start = 1
    new_start = old_start + n_old
    sink = new_start + n_new
    graph: list[list[list]] = [[] for _ in range(sink + 1)]

    def add_edge(u: int, v: int, cost: float) -> None:
        graph[u].append([v, 1, cost, len(graph[v])])
        graph[v].append([u, 0, -cost, len(graph[u]) - 1])

    for oi in range(n_old):
        add_edge(source, old_start + oi, 0.0)
    for ni in range(n_new):
        add_edge(new_start + ni, sink, 0.0)
    for oi, point in enumerate(old):
        for ni, cand in enumerate(new):
            gap = (cand[0] - point[0]) ** 2 + (cand[1] - point[1]) ** 2
            if gap <= limit:
                # The cost is distance, not squared distance: minimising
                # squares can prefer a nearer individual edge and a worse
                # total (168.634 px instead of 164.654 on the regression).
                add_edge(old_start + oi, new_start + ni,
                         math.hypot(cand[0] - point[0], cand[1] - point[1]))

    # Successive shortest augmenting paths: the first paths are the most
    # matches possible, and each path is the cheapest one left. The graph
    # is tiny (a handful of bodies), so Bellman-Ford is the right tool.
    while True:
        dist = [math.inf] * len(graph)
        prev_node = [-1] * len(graph)
        prev_edge = [-1] * len(graph)
        dist[source] = 0.0
        queue = [source]
        queued = [False] * len(graph)
        queued[source] = True
        while queue:
            u = queue.pop(0)
            queued[u] = False
            for ei, edge in enumerate(graph[u]):
                v, cap, cost, _rev = edge
                if cap <= 0:
                    continue
                candidate = dist[u] + cost
                if candidate < dist[v] - 1e-12:
                    dist[v] = candidate
                    prev_node[v] = u
                    prev_edge[v] = ei
                    if not queued[v]:
                        queued[v] = True
                        queue.append(v)
        if dist[sink] == math.inf:
            break
        v = sink
        while v != source:
            u = prev_node[v]
            ei = prev_edge[v]
            edge = graph[u][ei]
            edge[1] -= 1
            graph[v][edge[3]][1] += 1
            v = u

    pairs = []
    for oi in range(n_old):
        for edge in graph[old_start + oi]:
            v, cap, _cost, _rev = edge
            if new_start <= v < sink and cap == 0:
                pairs.append((oi, v - new_start))
    pairs.sort()
    matched = {ni for _oi, ni in pairs}
    return pairs, [ni for ni in range(n_new) if ni not in matched]
