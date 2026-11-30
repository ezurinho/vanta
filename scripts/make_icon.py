"""Write assets/icon.ico and icon.png from brawl_wraith.mark."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from brawl_wraith.mark import render  # noqa: E402


def main() -> int:
    out = os.path.join(ROOT, "assets")
    os.makedirs(out, exist_ok=True)
    base = render(256)
    path = os.path.join(out, "icon.ico")
    base.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                           (128, 128), (256, 256)])
    base.save(os.path.join(out, "icon.png"))
    print("OK: %s" % path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
