"""One measured tap, only with --arm.  Diagnostic for the input mapping."""
from __future__ import annotations

import argparse
import subprocess
import sys

ADB = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
SERIAL = "127.0.0.1:16384"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", action="store_true")
    parser.add_argument("x", type=int)
    parser.add_argument("y", type=int)
    args = parser.parse_args()
    if not args.arm:
        print("refused: --arm is required")
        return 2
    result = subprocess.run(
        [ADB, "-s", SERIAL, "shell", "input", "touchscreen", "tap",
         str(args.x), str(args.y)],
        capture_output=True, text=True, timeout=15)
    print(result.returncode, result.stderr.strip())
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
