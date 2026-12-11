"""PyInstaller entry point for the stable launcher.

Built as `VANTA-Launcher.exe` next to `VANTA.exe`. It stays in place while
updates replace the app, so the shortcut always has something to run.
"""
import sys

from vanta.core.launcher import run

if __name__ == "__main__":
    sys.exit(run(argv=sys.argv[1:]))
