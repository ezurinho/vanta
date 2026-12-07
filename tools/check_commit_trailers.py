#!/usr/bin/env python3
"""Reject tool attribution trailers in commit messages.

Reads git metadata only. No network, no window. A shallow checkout checks the
commits it has; a full checkout checks the whole reachable history.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hidden_kwargs() -> dict:
    """Keep the git child off the desktop on Windows."""
    if os.name != "nt":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": startupinfo,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def messages() -> str:
    done = subprocess.run(
        ["git", "log", "--format=%B"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_kwargs(),
    )
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "").strip()
        raise RuntimeError("git log failed: %s" % (detail or "unknown error"))
    return done.stdout


def main() -> int:
    try:
        text = messages()
    except (OSError, RuntimeError) as error:
        print("commit check failed: %s" % error, file=sys.stderr)
        return 1
    bad = []
    for line in text.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith("co-authored-by:"):
            bad.append(stripped)
        elif lower.startswith("generated with"):
            bad.append(stripped)
        elif stripped.startswith("🤖"):
            bad.append(stripped)
    if bad:
        print("tool attribution in commit messages:", file=sys.stderr)
        for line in bad:
            print("  " + line, file=sys.stderr)
        return 1
    print("commit messages are clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
