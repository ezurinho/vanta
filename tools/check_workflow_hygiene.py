#!/usr/bin/env python3
"""Las reglas que el YAML no puede comprobar por si solo.

Tres invariantes que este repositorio mantiene a mano y que se pierden en
silencio cuando alguien anade un job:

- Cada job lleva `timeout-minutes` con un valor: sin el, un cuelgue espera las
  seis horas del limite por defecto.
- Un workflow que no empuja deja el token fuera del checkout
  (`persist-credentials: false`). El que empuja lo conserva.
- El repositorio lintea sus workflows con actionlint, con la version fijada: un
  `latest` convierte una release del linter en un rojo de este repositorio.

Se lee el YAML por indentacion, como la puerta de pines: sin dependencias y sin
depender de como este escrito el resto del fichero. Un comentario no cuenta
como codigo: ni un `git push` comentado exime al checkout, ni un `uses:`
comentado satisface la regla del linter.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

JOB = re.compile(r"^  (?P<name>[^\s:#][^:#]*?):\s*$")
PUSH = re.compile(r"git push|gh release create|gh release upload|npm publish|git tag ", re.I)
CHECKOUT = re.compile(r"^(\s*)(?:- )?uses: actions/checkout@")
ACTIONLINT = re.compile(r"uses: raven-actions/actionlint@(?P<sha>[0-9a-f]{40})(?:\s|$)")
TIMEOUT = re.compile(r"^    timeout-minutes:\s*[1-9]\d*\s*$")
VERSION = re.compile(r"^\s+version:\s*(?P<value>\S+)\s*$")
PIN_GATE = "check_action_pins.py"


def is_comment(line: str) -> bool:
    return line.lstrip().startswith("#")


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


def pushes(lines: list[str]) -> bool:
    """Un comentario no empuja: solo cuenta el codigo."""
    return any(PUSH.search(line) for line in lines if not is_comment(line))


def lint_step(lines: list[str]) -> tuple[bool, list[str]]:
    """La linea de actionlint y el bloque de su step (`with:` incluido)."""
    for index, line in enumerate(lines):
        if is_comment(line) or not ACTIONLINT.search(line):
            continue
        indent = len(line) - len(line.lstrip())
        block: list[str] = []
        for follower in lines[index + 1:]:
            stripped = follower.strip()
            if not stripped:
                continue
            deeper = len(follower) - len(follower.lstrip()) > indent
            if not deeper and not stripped.startswith("-"):
                break
            block.append(follower)
        return True, block
    return False, []


def file_problems(path: Path) -> list[str]:
    """Lo que este workflow no cumple, con la linea cuando se puede."""
    text = path.read_text()
    lines = text.splitlines()
    found: list[str] = []

    blocks = jobs(lines)
    if not blocks:
        found.append(f"{path}: no jobs")
    for name, block in blocks:
        if not any(TIMEOUT.match(line) for line in block):
            found.append(f"{path}: job {name} has no timeout-minutes with a value")

    if not pushes(lines):
        for number, line in enumerate(lines, 1):
            if is_comment(line) or not CHECKOUT.match(line):
                continue
            window = lines[number:number + 8]
            if not any("persist-credentials:" in item for item in window if not is_comment(item)):
                found.append(f"{path}:{number}: checkout keeps the token")

    if PIN_GATE in text:
        present, block = lint_step(lines)
        if not present:
            found.append(f"{path}: no actionlint step lints the workflows")
        else:
            version = next((VERSION.match(item) for item in block
                            if not is_comment(item) and VERSION.match(item)), None)
            if version is None:
                found.append(f"{path}: the actionlint step has no pinned version")
            elif version.group("value").strip("\"'") in ("latest", ""):
                found.append(f"{path}: the actionlint version is not pinned")
    return found


def scan(root: Path) -> list[str]:
    found: list[str] = []
    for path in sorted((root / ".github" / "workflows").glob("*.yml")):
        found.extend(file_problems(path))
    return found


def self_test() -> int:
    """Las reglas con ficheros fijos: sin red y sin este repositorio."""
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
        ("empty timeout", "jobs:\n  build:\n    runs-on: ubuntu-latest\n    timeout-minutes:\n"
         "    steps:\n" + checkout + with_token, 1),
        ("quoted job name", "jobs:\n  \"deploy job\":\n    runs-on: ubuntu-latest\n"
         "    steps:\n" + checkout + with_token, 1),
        ("token kept", "jobs:\n" + job + "    steps:\n" + checkout, 1),
        (
            "commented push does not exempt the checkout",
            "jobs:\n" + job + "    steps:\n" + checkout
            + "      # This workflow never runs git push.\n",
            1,
        ),
        (
            "pushing workflow keeps the token",
            "jobs:\n" + job + "    steps:\n" + checkout + "      - run: git push origin main\n",
            0,
        ),
        ("no actionlint", "jobs:\n" + job + "    steps:\n" + checkout + with_token + gate, 1),
        (
            "commented actionlint does not count",
            "jobs:\n" + job + "    steps:\n" + checkout + with_token
            + "      # - uses: raven-actions/actionlint@b2c081142d48083ced1b35912160cab58b91b816\n"
            + "      #   with:\n      #     version: 1.7.12\n" + gate,
            1,
        ),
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
        print("workflow hygiene holds: timeouts, credentials and the pinned linter")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
