"""Compare playstyles on the same seeded bench matches.

`vanta compare` runs the headless bench for each playstyle you name with the
same seed and modes, then prints one table with completion rate, kills,
deaths and objective progress. No Tk, no device, no game: the bench's own
synthetic world and seed handling.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .bench import BENCH_EXTRA, BENCH_MODES, _progress, run_match
from .pyla import PylaError
from .pyla import resolve_path as _resolve_pyla_path
from .sandbox import PlaystyleError, load

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STYLES_DIR = os.path.join(ROOT, "playstyles")
DEFAULT_PLAYSTYLES = ("ball_hawk", "universal")


def resolve_path(value: str, folder: str | None = None) -> str:
    try:
        return _resolve_pyla_path(value, folder)
    except (PylaError, OSError, ValueError) as error:
        raise PlaystyleError(str(error)) from None


def _metrics(runs) -> dict:
    won = [r for r in runs if r.won]
    shots = sum(r.shots for r in runs)
    hits = sum(r.hits for r in runs)
    return {
        "runs": len(runs),
        "done": len(won),
        "done_pct": 100.0 * len(won) / len(runs) if runs else 0.0,
        "kills": sum(r.kills for r in runs) / len(runs) if runs else 0.0,
        "deaths": sum(r.deaths for r in runs) / len(runs) if runs else 0.0,
        "hit_pct": 100.0 * hits / shots if shots else 0.0,
        "obj_pct": 100.0 * sum(_progress(r) for r in runs) / len(runs) if runs else 0.0,
        "seconds": min(r.seconds for r in won) if won else None,
    }


def summarize(path: str, modes, matches: int, seed: int, lead: bool = True,
              ally: bool = True, brawler: str = "bull") -> dict:
    song = load(path)
    runs = []
    mode_rows = []
    for mode_id in modes:
        mode_runs = []
        for i in range(max(1, matches)):
            result = run_match(mode_id, path, seed=seed + i, lead=lead,
                               ally=ally, brawler=brawler)
            runs.append(result)
            mode_runs.append(result)
        row = {"mode": mode_id}
        row.update(_metrics(mode_runs))
        mode_rows.append(row)
    summary = {
        "name": song.name or os.path.basename(path),
        "path": path,
        "modes": mode_rows,
    }
    summary.update(_metrics(runs))
    return summary


def format_table(rows: list) -> str:
    if not rows:
        return "no playstyles compared"
    width = max(len("playstyle"), max(len(str(r["name"])) for r in rows))
    header = "%-*s %5s %5s %5s %5s %5s %7s %8s" % (
        width, "playstyle", "runs", "done", "done%", "kills", "deaths", "hit%", "obj%")
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append("%-*s %5d %5d %5.0f %5.2f %5.2f %6.0f%% %7.0f%%" % (
            width, r["name"], r["runs"], r["done"], r["done_pct"], r["kills"],
            r["deaths"], r["hit_pct"], r["obj_pct"]))
    best = max(rows, key=lambda r: (r["done_pct"], r["obj_pct"], r["kills"]))
    lines.append("best: %s (%.0f%% done, %.0f%% obj)" % (best["name"], best["done_pct"], best["obj_pct"]))
    return "\n".join(lines)


def _best(rows: list) -> dict | None:
    if not rows:
        return None
    best = max(rows, key=lambda r: (r["done_pct"], r["obj_pct"], r["kills"]))
    return {
        "name": best["name"],
        "done_pct": best["done_pct"],
        "obj_pct": best["obj_pct"],
        "kills": best["kills"],
    }


def run_compare(playstyles, modes, matches: int, seed: int, lead: bool = True,
                ally: bool = True, brawler: str = "bull",
                json_output: bool = False) -> int:
    if not playstyles:
        playstyles = list(DEFAULT_PLAYSTYLES)
    known = BENCH_MODES + BENCH_EXTRA
    unknown = [m for m in modes if m not in known]
    if unknown:
        print("unknown mode: %s (choose from %s)" % (", ".join(unknown), ", ".join(known)), file=sys.stderr)
        return 2
    rows = []
    for value in playstyles:
        try:
            path = resolve_path(value)
        except PlaystyleError as error:
            print("cannot load: %s" % error, file=sys.stderr)
            return 2
        rows.append(summarize(path, modes, matches, seed, lead=lead, ally=ally, brawler=brawler))
    if json_output:
        payload = {
            "schema": 1,
            "modes": list(modes),
            "matches": max(1, matches),
            "seed": seed,
            "brawler": brawler,
            "lead": lead,
            "ally": ally,
            "playstyles": rows,
            "best": _best(rows),
        }
        print(json.dumps(payload, indent=2))
        return 0
    print(format_table(rows))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vanta compare",
        description="Run the same seeded bench matches for several playstyles and print one table.",
    )
    parser.add_argument("playstyles", nargs="*",
                        help="playstyle names or paths; default: ball_hawk and universal")
    parser.add_argument("--modes", default="all", help="comma list of modes; default all")
    parser.add_argument("--matches", type=int, default=2, help="matches per mode per playstyle")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--no-lead", action="store_true", help="aim at the body like the bench baseline")
    parser.add_argument("--solo", action="store_true", help="no teammate")
    parser.add_argument("--brawler", default="bull")
    parser.add_argument("--json", action="store_true",
                        help="print one JSON object instead of the table")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    modes = BENCH_MODES if args.modes == "all" else tuple(m.strip() for m in args.modes.split(",") if m.strip())
    if not modes:
        print("modes must name at least one mode", file=sys.stderr)
        return 2
    if args.matches < 1:
        print("matches must be at least 1", file=sys.stderr)
        return 2
    return run_compare(args.playstyles, modes, args.matches, args.seed,
                       lead=not args.no_lead, ally=not args.solo, brawler=args.brawler,
                       json_output=args.json)


if __name__ == "__main__":
    raise SystemExit(main())
