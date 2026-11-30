"""Build dist/BrawlWraith.exe.

One file, no console, playstyles bundled. Run from anywhere:

    python scripts/build_exe.py
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "BrawlWraith"


def main() -> int:
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--add-data", os.path.join(ROOT, "playstyles") + os.pathsep + "playstyles",
        "--add-data", os.path.join(ROOT, "assets") + os.pathsep + "assets",
        # Pillow is only used by scripts/make_icon.py to build the .ico.
        "--exclude-module", "PIL",
    ]
    icon = os.path.join(ROOT, "assets", "icon.ico")
    if os.path.exists(icon):
        args += ["--icon", icon]
    args.append(os.path.join(ROOT, "run_gui.py"))

    print("building %s..." % NAME)
    subprocess.run(args, cwd=ROOT, check=True)
    exe = os.path.join(ROOT, "dist", NAME + ".exe")
    if not os.path.exists(exe):
        print("FAIL: %s was not produced" % exe)
        return 1
    size = os.path.getsize(exe) / (1024 * 1024)
    print("OK: %s (%.1f MB)" % (exe, size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
