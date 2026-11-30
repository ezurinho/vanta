"""Rebuild Pyla's farm queue from the brawlers the account actually owns.

Pyla's queue lives in the running worker's memory and is not persisted, so it is
lost on any restart (and it accepts any name from the 109-brawler catalogue,
owned or not - a name the account does not have stalls the run). This keeps a
snapshot in `.pyla-queue.json` that `pyla_guard.py` replays after a crash, and
that you can restore by hand:

    python scripts/pyla_queue.py --show
    python scripts/pyla_queue.py --rebuild --target 2000
    python scripts/pyla_queue.py --restore      # snapshot -> Pyla
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pyla_api  # noqa: E402

SNAPSHOT = pyla_api.ROOT / ".pyla-queue.json"


def item(brawler, stats, target, automatically_pick=True):
    """One queue row, in the shape the UI's own "add to queue" sends."""
    stats = stats or {}
    return {
        "brawler": brawler,
        "type": "trophies",
        "push_until": target,
        "trophies": int(stats.get("trophies") or 0),
        "wins": 0,
        "win_streak": int(stats.get("win_streak") or 0),
        "automatically_pick": automatically_pick,
        "playstyle": None,
    }


def build(owned, target, auto_pick=True):
    """Owned brawlers, closest to the target first, so the run starts with the
    ones that are nearly done instead of the level-1 end of the list."""
    order = sorted(owned.items(), key=lambda kv: (-int((kv[1] or {}).get("trophies") or 0), kv[0]))
    return [item(name, stats, target, auto_pick) for name, stats in order
            if int((stats or {}).get("trophies") or 0) < target]


def write_snapshot(items):
    SNAPSHOT.write_text(json.dumps({"items": items}, indent=2), encoding="utf-8")


def read_snapshot():
    try:
        return json.loads(SNAPSHOT.read_text(encoding="utf-8")).get("items") or []
    except (OSError, ValueError):
        return []


def push(items):
    """Replace the queue. Pyla refuses to edit it while running, so this is a
    pre-start operation: clear, then add each row in order."""
    pyla_api.delete("/api/queue")
    added = 0
    for row in items:
        pyla_api.post("/api/queue", row)
        added += 1
    return added


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", type=int, default=2000, help="trophies per brawler (default 2000)")
    parser.add_argument("--rebuild", action="store_true", help="owned brawlers -> snapshot -> queue")
    parser.add_argument("--restore", action="store_true", help="snapshot -> queue")
    parser.add_argument("--show", action="store_true", help="print the queue Pyla has now")
    parser.add_argument("--only", default="", help="comma separated brawlers to keep")
    parser.add_argument("--no-auto-pick", action="store_true",
                        help="do not open the brawler menu: play whatever is already selected")
    args = parser.parse_args(argv)

    token = pyla_api.read_token()

    if args.show:
        items = pyla_api.queue_items(token=token)
        print("%d in queue" % len(items))
        for row in items:
            print("  %-10s %s %s" % (row.get("brawler"), row.get("type"), row.get("push_until")))
        return 0

    if args.rebuild:
        player = pyla_api.player_stats(token=token)
        owned = player["brawlers"]
        only = [name.strip().lower() for name in args.only.split(",") if name.strip()]
        if only:
            owned = {name: owned.get(name) for name in only if name in owned}
        items = build(owned, args.target, auto_pick=not args.no_auto_pick)
        if not items:
            print("nothing to queue: every owned brawler is already at %d" % args.target)
            return 1
        write_snapshot(items)
        done = push(items)
        print("%d owned brawlers, %d queued at target %d" % (len(owned), done, args.target))
        print(", ".join(row["brawler"] for row in items))
        return 0

    if args.restore:
        items = read_snapshot()
        if not items:
            print("no snapshot at %s" % SNAPSHOT)
            return 1
        done = push(items)
        print("restored %d rows from the snapshot" % done)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
