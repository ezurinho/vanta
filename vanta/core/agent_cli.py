"""`python -m vanta agent`: run the repo agent, read its memory or reset it.

One cycle observes the repo's own checks, ranks safe actions with rules,
applies the best one and learns from the outcome in `.agent/memory.json`.
`--dry-run` observes, decides and reports without writing files or memory.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import repo_agent


def main(argv=None, root=None) -> int:
    parser = argparse.ArgumentParser(
        prog="vanta agent",
        description="Run the repo agent: observe, decide, act and learn on "
                    "the repo's own checks. No LLM and no window.")
    parser.add_argument("action", nargs="?", default="run",
                        choices=("run", "status", "reset-memory"),
                        help="run: one cycle (default); status: memory summary; "
                             "reset-memory: archive memory and start fresh")
    parser.add_argument("--dry-run", action="store_true",
                        help="observe and decide without writing files or memory")
    parser.add_argument("--json", action="store_true",
                        help="print one JSON object instead of text")
    args = parser.parse_args(argv)
    base = root or repo_agent.default_root()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    if args.action == "run":
        report = repo_agent.run_cycle({"dryRun": args.dry_run, "root": base})
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0
        print(report["report_line"])
        if report.get("result") is not None:
            print("result: %s" % report["result"].get("detail", ""))
        failed = [c["name"] for c in report["observation"].get("checks", [])
                  if not c.get("ok")]
        if failed:
            print("failing checks: %s" % ", ".join(failed))
        return 0
    if args.action == "status":
        data = repo_agent.status(base)
        if args.json:
            print(json.dumps(data, indent=2, ensure_ascii=False))
            return 0
        print(data["report_line"])
        print("memory: %s (%s)" % (data["memory_path"], data.get("memory_state", "ok")))
        for kind, row in sorted(data["per_kind"].items()):
            print("  %-24s %d/%d wins (rate %.2f, recent %.2f, decayed %.2f, trend %s, "
                  "conf %.2f %s, streak %d, ucb %.2f)" % (
                      kind, row["wins"], row["tries"], row["rate"], row["recent_rate"],
                      row["decayed_rate"], row["trend"], row["confidence"],
                      row["confidence_level"], row["streak"], row["ucb_bonus"]))
        for row in data["blocked"]:
            print("  blocked: %s %s (%d failures, retry after %s)" % (
                row["kind"], row["context"], row["failures"],
                row.get("cooldown_until") or "?"))
        for row in data.get("retry_ready", []):
            print("  ready to retry: %s %s (%d failures, cooldown ended)" % (
                row["kind"], row["context"], row["failures"]))
        return 0
    result = repo_agent.reset_memory(base)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(result["detail"])
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
