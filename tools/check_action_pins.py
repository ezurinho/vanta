#!/usr/bin/env python3
"""Una etiqueta verdadera por accion fijada.

Cada `uses:` lleva un commit y la version que dice ser. La etiqueta se compara
con la etiqueta real de ese commit (`git ls-remote --tags`), asi que una version
vieja falla aunque este escrita igual en todos los ficheros. Solo cuentan las
claves `uses:` de verdad: lo que esta comentado o dentro de un `run:` no es una
accion y no se lee.

Tres reglas no obvias:

- Un repositorio que no se puede consultar es un fallo, no un aviso. Una
  etiqueta que no se pudo comprobar no es una etiqueta verdadera, y un typo o
  una caida de red no pueden dejar pasar el resto de los pines.
- La referencia puede traer subruta (`owner/repo/actions/setup@sha`) o ser un
  workflow reutilizable (`owner/repo/.github/workflows/ci.yml@sha`). Las dos
  se anclan al mismo repositorio y se validan contra sus etiquetas.
- Una accion local que no existe es un fallo: el `uses:` apunta a un fichero
  que el runner no va a encontrar.

`--self-test` comprueba las reglas con casos fijos y sin red, para que la
politica tenga una prueba que corra en el mismo job que la aplica.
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
# La subruta es opcional: `owner/repo`, `owner/repo/action`, o un workflow.
PINNED = re.compile(
    r"^(?P<repo>[\w.-]+/[\w.-]+)(?P<sub>/[^@\s]*)?@(?P<sha>[0-9a-fA-F]{40})$"
)
RELEASE = re.compile(r"^v\d+(?:\.\d+)*$")
PLACEHOLDER = "0" * 40

Resolver = Callable[[str], "dict[str, set[str]] | None"]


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


def ls_remote(repo: str) -> "dict[str, set[str]] | None":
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


def fetch_tags(
    fetch: Callable[[], "dict[str, set[str]] | None"],
    attempts: int = 2,
    pause: float = 1.0,
) -> "dict[str, set[str]] | None":
    """Un fallo de red no decide una politica: se reintenta antes de fallar.

    La puerta sigue cerrada cuando el segundo intento tampoco responde; lo que
    se evita es que un parpadeo de DNS ponga en rojo un repositorio sano.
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
    """Los fallos de una referencia y, cuando la nombra, la accion y su commit.

    Una sola lectura: quien necesite el repositorio para comprobar que un mismo
    commit no lleva dos etiquetas lo recibe aqui, sin volver a interpretar la
    referencia.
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
    """La politica con casos fijos: sin red, para correr junto a la regla."""
    first, second = "a" * 40, "b" * 40
    pinned = {"o/r": {"v1.2.3": {first}, "v2.0.0": {second}}}

    def resolve(repo: str) -> "dict[str, set[str]] | None":
        return pinned.get(repo)

    # El reintento: un fallo de red no se convierte en una etiqueta falsa, pero
    # tampoco tumba el job al primer parpadeo.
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
        # El mismo commit no puede llevar dos etiquetas: una de las dos es falsa.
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
