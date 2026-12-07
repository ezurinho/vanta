#!/usr/bin/env python3
"""Reject tool trailers and foreign commit identities.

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
AUTHOR_NAME = "ezurinho"
AUTHOR = "300234059+ezurinho@users.noreply.github.com"
GITHUB = ("GitHub", "noreply@github.com")


def bad_trailers(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith(TRAILERS) or stripped.startswith("🤖"):
            found.append(stripped)
    return found


def git_output(fmt: str) -> str:
    done = subprocess.run(
        ["git", "log", "--use-mailmap", "--format=" + fmt],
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


def wrong_identities(text: str) -> list[str]:
    wrong = []
    for line in text.splitlines():
        raw = line.rstrip("\r\n")
        parts = raw.split("\t")
        if len(parts) != 5:
            wrong.append(raw)
            continue
        name, email, committer_name, committer_email, parents = parts
        github_merge = (name, email) == GITHUB and len(parents.split()) > 1
        if github_merge:
            continue
        if (name, email) != (AUTHOR_NAME, AUTHOR):
            wrong.append(raw)
            continue
        if (committer_name, committer_email) not in (
                (AUTHOR_NAME, AUTHOR), GITHUB):
            wrong.append(raw)
    return wrong


def self_test() -> int:
    dirty = ("Subject\n\nCo-Authored-By: Tool <tool@example.invalid>\n"
             "Generated with Tool\n🤖 Generated with Tool\n")
    clean = "Subject\n\nBody only.\n"
    if len(bad_trailers(dirty)) != 3 or bad_trailers(clean):
        print("commit-trailer self-test failed", file=sys.stderr)
        return 1
    good = "\t".join((AUTHOR_NAME, AUTHOR, AUTHOR_NAME, AUTHOR, "parent"))
    if wrong_identities("someone\tother@example.invalid\t" + good) != [
            "someone\tother@example.invalid\t" + good]:
        print("commit-author self-test failed", file=sys.stderr)
        return 1
    if wrong_identities(good):
        print("commit-author self-test failed", file=sys.stderr)
        return 1
    squash = "\t".join((AUTHOR_NAME, AUTHOR, GITHUB[0], GITHUB[1], "parent"))
    if wrong_identities(squash):
        print("GitHub squash self-test failed", file=sys.stderr)
        return 1
    merge = "\t".join((GITHUB[0], GITHUB[1], GITHUB[0], GITHUB[1],
                       "one two"))
    if wrong_identities(merge):
        print("GitHub merge self-test failed", file=sys.stderr)
        return 1
    print("commit-message self-test holds")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    try:
        text = git_output("%B")
        identities = git_output(
            "%aN%x09%aE%x09%cN%x09%cE%x09%p")
    except (OSError, RuntimeError) as error:
        print("commit check failed: %s" % error, file=sys.stderr)
        return 1
    bad = bad_trailers(text)
    wrong = wrong_identities(identities)
    if bad:
        print("tool attribution in commit messages:", file=sys.stderr)
        for line in bad:
            print("  " + line, file=sys.stderr)
    if wrong:
        print("commits outside the allowed author:", file=sys.stderr)
        for line in wrong:
            print("  " + line, file=sys.stderr)
    if bad or wrong:
        return 1
    print("commit messages and authors are clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
