#!/usr/bin/env python3
"""One true tag per pinned action.

Every `uses:` has a commit and the version it claims to be. The label is
compared with the real tag of that commit (`git ls-remote --tags`), so an old
version fails even when every file writes it the same way. Only real `uses:`
keys count: a comment or a line inside a `run:` is not an action and is not
read.

Three non-obvious rules:

- A repo that cannot be reached is a failure, not a warning. A tag that could
  not be checked is not a true tag, and a typo or a network drop cannot let
  the other pins pass.
- A reference may carry a subpath (`owner/repo/actions/setup@sha`) or be a
  reusable workflow (`owner/repo/.github/workflows/ci.yml@sha`). Both anchor
  to the same repo and are checked against its tags.
- A local action that does not exist is a failure: the `uses:` points to a
  file the runner will not find.

`--self-test` checks the rules on fixed cases with no network, so the policy
has a test in the same job that applies it.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

WORKFLOWS = (".github",)
USE = re.compile(
    r"^(?P<indent>\s*)(?:-\s+)?uses:\s*(?P<ref>[^\s#]+)\s*(?:#\s*(?P<label>\S+))?\s*$"
)
BLOCK = re.compile(r":\s*[|>][+-]?\s*$")
# The subpath is optional: `owner/repo`, `owner/repo/action`, or a workflow.
PINNED = re.compile(
    r"^(?P<repo>[\w.-]+/[\w.-]+)(?P<sub>/[^@\s]*)?@(?P<sha>[0-9a-fA-F]{40})$"
)
RELEASE = re.compile(r"^v\d+(?:\.\d+)*$")
PLACEHOLDER = "0" * 40

Resolver = Callable[[str], "dict[str, set[str]] | None"]


def actions(root: Path):
    """Every `uses:` key in the repo files, without comments."""
    for folder in WORKFLOWS:
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.yml")) + sorted(base.rglob("*.yaml")):
            block = None
            for number, line in enumerate(path.read_text().splitlines(), 1):
                stripped = line.strip()
                if block is not None:
                    if stripped and len(line) - len(line.lstrip()) <= block:
                        block = None
                    else:
                        continue
                if not stripped or stripped.startswith("#"):
                    continue
                if BLOCK.search(line):
                    block = len(line) - len(line.lstrip())
                    continue
                match = USE.match(line)
                if match:
                    yield path, number, match.group("ref"), match.group("label")


def ls_remote(repo: str) -> "dict[str, set[str]] | None":
    """The repo tags and the commits they point to."""
    result = subprocess.run(
        ["git", "ls-remote", "--tags", f"https://github.com/{repo}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        return None
    found: dict[str, set[str]] = {}
    for line in result.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        name = ref.split("refs/tags/")[-1]
        base = name[:-3] if name.endswith("^{}") else name
        found.setdefault(base, set()).add(sha.lower())
    return found


def fetch_tags(
    fetch: Callable[[], "dict[str, set[str]] | None"],
    attempts: int = 2,
    pause: float = 1.0,
) -> "dict[str, set[str]] | None":
    """A network drop does not decide a policy: retry before failing.

    The gate stays closed when the second try also fails; the point is that
    a DNS blink does not turn a healthy repo red.
    """
    for attempt in range(attempts):
        found = fetch()
        if found is not None:
            return found
        if attempt + 1 < attempts:
            time.sleep(pause)
    return None


def tags(repo: str) -> "dict[str, set[str]] | None":
    return fetch_tags(lambda: ls_remote(repo))


def classify(
    ref: str, label: "str | None", resolve: Resolver, root: Path = Path(".")
) -> tuple[list[str], "str | None", "str | None"]:
    """The failures of a reference and, when it names one, its action and commit.

    One read: a caller that needs the repo to check that one commit does not
    carry two labels gets it here, without parsing the reference again.
    """
    if ref.startswith(("./", "../")):
        return ([] if (root / ref).exists() else [f"{ref} does not exist"]), None, None
    match = PINNED.match(ref)
    if not match:
        return [f"{ref} is not a full commit"], None, None
    repo, sha = match.group("repo"), match.group("sha").lower()
    if not label or not RELEASE.match(label):
        return [f"{repo}@{sha[:12]} has no release label"], repo, sha
    if sha == PLACEHOLDER:
        return [f"{repo}@{sha[:12]} is a placeholder commit"], repo, sha
    pinned = resolve(repo)
    if pinned is None:
        return [f"cannot reach {repo}: the pin is not verified"], repo, sha
    if label not in pinned:
        return [f"{repo} has no tag {label}"], repo, sha
    if sha not in pinned[label]:
        real = sorted(
            (tag for tag, shas in pinned.items() if sha in shas),
            key=lambda tag: [int(part) for part in re.findall(r"\d+", tag)],
        )
        hint = f" (it is {real[-1]})" if real else ""
        return [f"{repo}@{sha[:12]} is not {label}{hint}"], repo, sha
    return [], repo, sha


def self_test() -> int:
    """The policy on fixed cases: no network, so it runs with the rule."""
    first, second = "a" * 40, "b" * 40
    pinned = {"o/r": {"v1.2.3": {first}, "v2.0.0": {second}}}

    def resolve(repo: str) -> "dict[str, set[str]] | None":
        return pinned.get(repo)

    # The retry: a network drop does not become a false tag, but it also does
    # not fail the job on the first blink.
    extra = 0
    calls = {"n": 0}

    def flaky() -> "dict[str, set[str]] | None":
        calls["n"] += 1
        return None if calls["n"] == 1 else {"v1.2.3": {first}}

    if fetch_tags(flaky, pause=0) != {"v1.2.3": {first}} or calls["n"] != 2:
        extra += 1
        print("self-test: retry: an outage did not recover on the second try", file=sys.stderr)
    if fetch_tags(lambda: None, pause=0) is not None:
        extra += 1
        print("self-test: retry: two outages have to stay unreachable", file=sys.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / "action"
        local.mkdir()
        cases: list[tuple[str, str, "str | None", Resolver, Path, int]] = [
            ("right label", f"o/r@{first}", "v1.2.3", resolve, Path("."), 0),
            ("wrong label", f"o/r@{second}", "v1.2.3", resolve, Path("."), 1),
            ("other release", f"o/r@{first}", "v2.0.0", resolve, Path("."), 1),
            ("no label", f"o/r@{first}", None, resolve, Path("."), 1),
            ("short sha", "o/r@abc123", "v1.2.3", resolve, Path("."), 1),
            ("placeholder", f"o/r@{PLACEHOLDER}", "v1.2.3", resolve, Path("."), 1),
            ("subpath", f"o/r/actions/setup@{first}", "v1.2.3", resolve, Path("."), 0),
            (
                "reusable workflow",
                f"o/r/.github/workflows/ci.yml@{first}",
                "v1.2.3",
                resolve,
                Path("."),
                0,
            ),
            ("local action", "./action", None, resolve, Path(tmp), 0),
            ("missing local action", "./gone", None, resolve, Path(tmp), 1),
            ("unreachable repo", f"gone/repo@{first}", "v1.2.3", resolve, Path("."), 1),
        ]
        failed = 0
        for name, ref, label, resolver, root, want in cases:
            got = 1 if classify(ref, label, resolver, root)[0] else 0
            if got != want:
                failed += 1
                print(f"self-test: {name}: expected {want}, got {got}", file=sys.stderr)
    if failed or extra:
        return 1
    print(f"self-test: {len(cases) + 2} cases hold")
    return 0


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        return self_test()
    root = Path(".")
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    known: dict[str, dict[str, set[str]] | None] = {}
    bad: list[str] = []

    def resolve(repo: str) -> "dict[str, set[str]] | None":
        if repo not in known:
            known[repo] = tags(repo)
        return known[repo]

    for path, number, ref, label in actions(root):
        where = f"{path}:{number}"
        problems, repo, sha = classify(ref, label, resolve, root)
        for problem in problems:
            bad.append(f"{where}: {problem}")
        if repo is None or sha is None or not label:
            continue
        # One commit cannot carry two labels: one of them is false.
        key = (repo, sha)
        if key in seen and seen[key][0] != label:
            bad.append(
                f"{where}: {key[0]}@{key[1][:12]} is {label} here and "
                f"{seen[key][0]} at {seen[key][1]}"
            )
        seen.setdefault(key, (label, where))
    for problem in bad:
        print(problem)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
