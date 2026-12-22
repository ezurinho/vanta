"""Check README flags, commands and version against the real CLI.

The three headless entry points are the shipped commands: the helper CLI, the
live route and the window. Each is asked for --help, so the check follows
argparse instead of a copy of the option list. The README must name every
accepted long flag, must not invent one, and must state the same version.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
PYPROJECT = ROOT / "pyproject.toml"
VERSION = re.compile(r"\b(\d+\.\d+\.\d+)\b")
FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9-]*)")
COMMAND = re.compile(r"(?:vanta\.cmd|python -m vanta)\s+([a-z][a-z0-9-]*)")
MODULES = ("vanta", "vanta.live", "vanta.gui")


def _run(module: str, *args: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode != 0:
        raise SystemExit(
            "%s %s failed with exit %d:\n%s%s"
            % (module, " ".join(args), result.returncode, result.stdout, result.stderr)
        )
    return result.stdout


def _flag_lines(text: str) -> set[str]:
    flags: set[str] = set()
    for line in text.splitlines():
        if re.match(r"^ {2,4}(?:-h, )?--", line):
            flags |= set(FLAG.findall(line))
    return flags - {"help"}


def _help(module: str) -> tuple[set[str], str]:
    text = _run(module, "--help")
    return _flag_lines(text), text


def _commands(text: str) -> set[str]:
    match = re.search(r"\[([a-z]+(?:\|[a-z]+)+)\]", text)
    return set(match.group(1).split("|")) if match else set()


def main() -> int:
    readme = README.read_text(encoding="utf-8")
    accepted: set[str] = set()
    commands: set[str] = set()
    for module in MODULES:
        flags, text = _help(module)
        accepted |= flags
        if module == "vanta":
            commands = _commands(text)
    for command in sorted(commands):
        accepted |= _flag_lines(_run("vanta", command, "--help"))

    named = set(FLAG.findall(readme)) - {"help"}
    missing = sorted(accepted - named)
    extra = sorted(named - accepted)
    documented = set(COMMAND.findall(readme))
    absent = sorted(commands - documented)
    version_output = _run("vanta", "--version")
    found = VERSION.search(version_output)
    if not found:
        raise SystemExit("vanta --version did not print a version")
    version = found.group(1)
    pyproject = re.search(
        r'^version\s*=\s*"([^"]+)"', PYPROJECT.read_text(encoding="utf-8"), re.MULTILINE
    )
    release = re.search(r"releases/tag/v(\d+\.\d+\.\d+)", readme)
    badge_label = re.search(r"badge/Download-VANTA%20(\d+\.\d+\.\d+)-", readme)
    badge_setup = re.search(r"releases/latest/download/VANTA-Setup-(\d+\.\d+\.\d+)\.exe", readme)

    failures = []
    if not commands:
        failures.append("the root help lists no commands; refusing to pass")
    if not accepted:
        failures.append("the parsers list no flags; refusing to pass")
    if missing:
        failures.append("README misses flags: %s" % ", ".join("--" + f for f in missing))
    if extra:
        failures.append("README names unknown flags: %s" % ", ".join("--" + f for f in extra))
    if absent:
        failures.append("README misses commands: %s" % ", ".join(absent))
    if pyproject is None or pyproject.group(1) != version:
        failures.append("pyproject version does not match vanta --version")
    if release is None or release.group(1) != version:
        failures.append("README release version does not match vanta --version")
    if badge_label is None or badge_label.group(1) != version:
        failures.append("README download badge does not match vanta --version")
    if badge_setup is None or badge_setup.group(1) != version:
        failures.append("README download link does not point at this version's installer")
    if failures:
        print("readme-cli: the README and the command disagree")
        for failure in failures:
            print("- " + failure)
        return 1
    print(
        "readme-cli: %d flags, %d commands and version %s agree"
        % (len(accepted), len(commands), version)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
