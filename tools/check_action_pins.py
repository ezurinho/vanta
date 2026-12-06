#!/usr/bin/env python3
"""Un solo label por accion fijada.

Cada `uses:` lleva un commit y la version que dice ser. El mismo commit
etiquetado de dos formas significa que una de las dos esta vieja, asi que se
comparan entre si en todo el repositorio y falla el que no coincida. Una accion
fijada sin label tampoco pasa: nadie puede revisar que version es.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PIN = re.compile(r"uses:\s*([\w.-]+/[\w.-]+)@([0-9a-f]{40})(?:\s*#\s*(\S+))?")


def main() -> int:
    labels: dict[str, tuple[str, str]] = {}
    bad: list[str] = []
    for path in sorted(Path(".github").rglob("*.yml")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            match = PIN.search(line)
            if not match:
                continue
            name, sha, label = match.groups()
            where = f"{path}:{number}"
            if not label or not re.fullmatch(r"v\d+(?:\.\d+)*", label):
                bad.append(f"{where}: {name}@{sha[:12]} has no release label")
                continue
            if sha not in labels:
                labels[sha] = (label, where)
            elif labels[sha][0] != label:
                bad.append(
                    f"{where}: {name}@{sha[:12]} is {label} here and "
                    f"{labels[sha][0]} at {labels[sha][1]}"
                )
    for problem in bad:
        print(problem)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
