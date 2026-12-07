#!/usr/bin/env python3
"""Reject tool attribution trailers in commit messages.

Reads git metadata only. No network, no window. A shallow checkout checks the
commits it has; the CI checkout asks for the full history.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from vanta.core.input import hidden_kwargs  # noqa: E402

TRAILERS = ("co-authored-by:", "generated with")


def bad_trailers(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith(TRAILERS) or stripped.startswith("🤖"):
            found.append(stripped)
    return found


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


def self_test() -> int:
    dirty = ("Subject\n\nCo-Authored-By: Tool <tool@example.invalid>\n"
             "Generated with Tool\n🤖 Generated with Tool\n")
    clean = "Subject\n\nBody only.\n"
    if len(bad_trailers(dirty)) != 3 or bad_trailers(clean):
        print("commit-trailer self-test failed", file=sys.stderr)
        return 1
    print("commit-trailer self-test holds")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    try:
        text = messages()
    except (OSError, RuntimeError) as error:
        print("commit check failed: %s" % error, file=sys.stderr)
        return 1
    bad = bad_trailers(text)
    if bad:
        print("tool attribution in commit messages:", file=sys.stderr)
        for line in bad:
            print("  " + line, file=sys.stderr)
        return 1
    print("commit messages are clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
