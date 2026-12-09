"""Practice on the maps and kits that ship with the app.

The bench answers "is this playstyle better than the baseline"; this module
answers "what did this playstyle learn on the real pool". It plays seeded
matches on each mode's own maps, records every match in the same learning
file the desktop app uses, and prints the map beside the result, so a run is
also a readable log of where the brawler actually played.
"""
from __future__ import annotations

import os

from . import brawlers, mapdata
from .bench import BENCH_MODES, run_match
from .learning import Learning

# Every mode the map pool actually has, not a hand-kept subset: adding a
# map mode to mapdata used to leave it out of `--practice --mode all`.
PRACTICE_MODES = tuple(mapdata.modes())


def practice(playstyle_path: str, modes=("showdown_trio",), matches: int = 1,
             seed: int = 1, brawler: str = "bull", map_id: str | None = None,
             learning: Learning | None = None, record: bool = True,
             lead: bool = True, ally: bool = True) -> int:
    """Play seeded matches on real maps and teach the learning file."""
    if not brawlers.known(brawler):
        print("unknown brawler: %s" % brawler)
        return 2
    unknown = [mode for mode in modes if mode not in PRACTICE_MODES + BENCH_MODES]
    if unknown:
        print("unknown mode: %s" % ", ".join(unknown))
        return 2
    if map_id:
        found = mapdata.by_id(map_id) or mapdata.by_slug(map_id)
        if found is None:
            print("unknown map: %s" % map_id)
            return 2
        map_id = found.id
    coach = learning if learning is not None else Learning(enabled=record)
    print("playstyle: %s" % os.path.basename(playstyle_path))
    print("brawler: %s" % brawler)
    print("%-14s %-22s %-6s %7s %5s %5s %6s %6s" %
          ("mode", "map", "result", "seconds", "goals", "kills", "deaths",
           "dealt"))
    played = 0
    for mode_id in modes:
        for index in range(max(1, matches)):
            chosen = map_id or ""
            if not chosen:
                found = mapdata.pick(mode_id, seed + index)
                chosen = found.id if found is not None else ""
            result = run_match(mode_id, playstyle_path, seed=seed + index,
                               brawler=brawler, lead=lead, ally=ally,
                               map_id=chosen or None, learning=coach,
                               train=True)
            played += 1
            label = "win" if result.won else ("loss" if result.finished
                                              else "open")
            print("%-14s %-22s %-6s %7.1f %5d %5d %6d %6.2f" %
                  (mode_id, result.map_name or "sandbox", label,
                   result.seconds, result.goals, result.kills, result.deaths,
                   result.dealt))
    if record and coach.last_save_error:
        print("could not save the learning file: %s" % coach.last_save_error)
        return 1
    print("played %d match(es) on the real pool; the learning file is at %s"
          % (played, coach.path))
    return 0
