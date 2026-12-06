#!/usr/bin/env python3
"""Las reglas que el YAML no puede comprobar por si solo.

Tres invariantes que este repositorio mantiene a mano y que se pierden en
silencio cuando alguien anade un job:

- Cada job lleva `timeout-minutes`: sin el, un cuelgue espera las seis horas
  del limite por defecto.
- Un workflow que no empuja deja el token fuera del checkout
  (`persist-credentials: false`). El que empuja lo conserva.
- Donde corre la puerta de pines corre actionlint, con su version fijada: un
  `latest` convierte una release del linter en un rojo de este repositorio.

Se lee el YAML por indentacion, como la puerta de pines: sin dependencias y sin
depender de como este escrito el resto del fichero.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

JOB = re.compile(r"^  (?P<name>[A-Za-z0-9_-]+):\s*$")
PUSH = re.compile(r"git push|gh release create|gh release upload|npm publish|git tag ", re.I)
CHECKOUT = re.compile(r"^(\s*)(?:- )?uses: actions/checkout@")
ACTIONLINT = re.compile(r"uses: raven-actions/actionlint@(?P<sha>[0-9a-f]{40})\s*(?:#|$)")
VERSION = re.compile(r"^\s+version:\s*(?P<value>\S+)\s*$")
PIN_GATE = "check_action_pins.py"


def jobs(lines: list[str]) -> list[tuple[str, list[str]]]:
    """Cada job con su bloque, desde `jobs:` hasta el siguiente job."""
    start = next((i for i, line in enumerate(lines) if line.rstrip() == "jobs:"), None)
    if start is None:
        return []
    heads = [(i, JOB.match(lines[i]).group("name")) for i in range(start + 1, len(lines))
             if JOB.match(lines[i])]
    return [
        (name, lines[head: heads[k + 1][0] if k + 1 < len(heads) else len(lines)])
        for k, (head, name) in enumerate(heads)
    ]


def file_problems(path: Path) -> list[str]:
    """Lo que este workflow no cumple, con la linea cuando se puede."""
    text = path.read_text()
    lines = text.splitlines()
    pushes = bool(PUSH.search(text))
    found: list[str] = []

    blocks = jobs(lines)
    if not blocks:
        found.append(f"{path}: no jobs")
    for name, block in blocks:
        if not any(line.startswith("    timeout-minutes:") for line in block):
            found.append(f"{path}: job {name} has no timeout-minutes")

    if not pushes:
        for number, line in enumerate(lines, 1):
            if CHECKOUT.match(line):
                window = lines[number:number + 8]
                if not any("persist-credentials:" in item for item in window):
                    found.append(f"{path}:{number}: checkout keeps the token")

    if PIN_GATE in text:
        match = ACTIONLINT.search(text)
        if not match:
            found.append(f"{path}: the pin job does not run actionlint")
        else:
            after = text[match.end():].splitlines()[:4]
            version = next((VERSION.match(item) for item in after if VERSION.match(item)), None)
            if version is None:
                found.append(f"{path}: the actionlint step has no pinned version")
            elif version.group("value").strip("\"'") == "latest":
                found.append(f"{path}: the actionlint version is latest")
    return found


def scan(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        found.extend(file_problems(path))
    return found


def self_test() -> int:
    """Las tres reglas con ficheros fijos: sin red y sin este repositorio."""
    job = "  build:\n    runs-on: ubuntu-latest\n    timeout-minutes: 20\n"
    checkout = "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n"
    with_token = "        with:\n          persist-credentials: false\n"
    actionlint = (
        "      - uses: raven-actions/actionlint@b2c081142d48083ced1b35912160cab58b91b816 # v2\n"
        "        with:\n          version: 1.7.12\n"
    )
    gate = "      - run: python3 tools/check_action_pins.py\n"
    cases = [
        ("complete", "jobs:\n" + job + "    steps:\n" + checkout + with_token + actionlint + gate, 0),
        ("no timeout", "jobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n" + checkout + with_token, 1),
        ("token kept", "jobs:\n" + job + "    steps:\n" + checkout, 1),
        (
            "pushing workflow keeps the token",
            "jobs:\n" + job + "    steps:\n" + checkout + "      - run: git push origin main\n",
            0,
        ),
        ("no actionlint", "jobs:\n" + job + "    steps:\n" + checkout + with_token + gate, 1),
        (
            "floating actionlint",
            "jobs:\n" + job + "    steps:\n" + checkout + with_token
            + actionlint.replace("1.7.12", "latest") + gate,
            1,
        ),
        (
            "actionlint without a version",
            "jobs:\n" + job + "    steps:\n" + checkout + with_token
            + actionlint.replace("        with:\n          version: 1.7.12\n", "") + gate,
            1,
        ),
    ]
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".github" / "workflows").mkdir(parents=True)
        for name, body, want in cases:
            path = root / ".github" / "workflows" / "case.yml"
            path.write_text(body)
            got = len(scan(root))
            if (1 if got else 0) != want:
                failed += 1
                print(f"self-test: {name}: expected {want}, got {got}", file=sys.stderr)
    if failed:
        return 1
    print(f"self-test: {len(cases)} cases hold")
    return 0


def main() -> int:
    if "--self-test" in sys.argv[1:]:
        return self_test()
    found = scan(Path("."))
    for problem in found:
        print(problem)
    if not found:
        print("workflow hygiene holds: timeouts, credentials and the linter")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
