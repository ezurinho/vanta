"""HOME, force-stop and relaunch Brawl Stars, only with --arm.

This is the same recovery the farm loop uses for an Idle Disconnect.  It is a
separate entry point so a run stuck on a shop page can be brought back to the
lobby without a blind tap on a card or a price.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

ADB = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
SERIAL = "127.0.0.1:16384"
PACKAGE = "com.supercell.brawlstars"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", action="store_true",
                        help="send real input; refused without it")
    parser.add_argument("--serial", default=SERIAL)
    args = parser.parse_args()
    if not args.arm:
        print("refused: --arm is required")
        return 2
    base = [ADB, "-s", args.serial]
    for command in (["shell", "input", "keyevent", "3"],
                    ["shell", "am", "force-stop", PACKAGE],
                    ["shell", "monkey", "-p", PACKAGE, "1"]):
        result = subprocess.run(base + command, capture_output=True,
                                text=True, timeout=30)
        print(" ".join(command), result.returncode)
        if result.returncode:
            print(result.stderr.strip())
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
