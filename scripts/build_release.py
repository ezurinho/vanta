"""Build the complete 0.5.13 Windows release in one command.

    python scripts/build_release.py

It runs, in order:

1. scripts/build_exe.py: VANTA.exe and VANTA-Launcher.exe, with icon,
   version resource and a hidden packaged selftest.
2. scripts/package_release.py: the release zip, the launcher repair copy and
   the SHA-256 list.
3. scripts/build_installer.py: the per-user installer and its SHA-256.

The script stops at the first failure and prints the files. It never uploads
anything; publishing is a separate, explicit step.
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hidden():
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": info}


def run(script: str, *args: str) -> None:
    print("== %s ==" % script, flush=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script)]
                   + list(args), cwd=ROOT, check=True, **hidden())


def main() -> int:
    run("build_exe.py")
    run("package_release.py")
    run("build_installer.py")
    dist = os.path.join(ROOT, "dist")
    print("\nrelease files:")
    for name in sorted(os.listdir(dist)):
        if name.startswith("VANTA-") or name in (
                "VANTA.exe", "VANTA-Launcher.exe", "SHA256SUMS.txt"):
            path = os.path.join(dist, name)
            if os.path.isfile(path):
                print("  %-34s %8.1f MB" % (name,
                                            os.path.getsize(path) / (1024 * 1024)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
