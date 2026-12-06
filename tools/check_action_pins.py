#!/usr/bin/env python3
"""Una etiqueta verdadera por accion fijada.

Cada `uses:` lleva un commit y la version que dice ser. La etiqueta se compara
con la etiqueta real de ese commit (`git ls-remote --tags`), asi que una version
vieja falla aunque este escrita igual en todos los ficheros. Solo cuentan las
claves `uses:` de verdad: lo que esta comentado o dentro de un `run:` no es una
accion y no se lee.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

WORKFLOWS = (".github",)
USE = re.compile(
    r"^(?P<indent>\s*)(?:-\s+)?uses:\s*(?P<ref>[^\s#]+)\s*(?:#\s*(?P<label>\S+))?\s*$"
)
BLOCK = re.compile(r":\s*[|>][+-]?\s*$")
PINNED = re.compile(r"^(?P<repo>[\w.-]+/[\w.-]+)@(?P<sha>[0-9a-fA-F]{40})$")
RELEASE = re.compile(r"^v\d+(?:\.\d+)*$")


def actions(root: Path):
    """Cada clave `uses:` de los ficheros del repositorio, sin comentarios."""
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


def tags(repo: str) -> dict[str, set[str]] | None:
    """Las etiquetas del repositorio y los commits a los que apuntan."""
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


def main() -> int:
    root = Path(".")
    seen: dict[tuple[str, str], tuple[str, str]] = {}
    known: dict[str, dict[str, set[str]] | None] = {}
    bad: list[str] = []
    for path, number, ref, label in actions(root):
        where = f"{path}:{number}"
        if ref.startswith(("./", "../")):
            continue
        match = PINNED.match(ref)
        if not match:
            bad.append(f"{where}: {ref} is not a full commit")
            continue
        repo, sha = match.group("repo"), match.group("sha").lower()
        if not label or not RELEASE.match(label):
            bad.append(f"{where}: {repo}@{sha[:12]} has no release label")
            continue
        key = (repo, sha)
        if key in seen:
            if seen[key][0] != label:
                bad.append(
                    f"{where}: {repo}@{sha[:12]} is {label} here and "
                    f"{seen[key][0]} at {seen[key][1]}"
                )
            continue
        seen[key] = (label, where)
        if repo not in known:
            known[repo] = tags(repo)
        pinned = known[repo]
        if pinned is None:
            print(f"cannot reach {repo}: {where} is not verified", file=sys.stderr)
            continue
        if label not in pinned:
            bad.append(f"{where}: {repo} has no tag {label}")
        elif sha not in pinned[label]:
            real = sorted(
                (tag for tag, shas in pinned.items() if sha in shas),
                key=lambda tag: [int(part) for part in re.findall(r"\d+", tag)],
            )
            hint = f" (it is {real[-1]})" if real else ""
            bad.append(f"{where}: {repo}@{sha[:12]} is not {label}{hint}")
    for problem in bad:
        print(problem)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
