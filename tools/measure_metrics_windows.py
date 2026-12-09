"""Measure the real Segoe UI widths on Windows and write the metrics table.

Runs on a Windows GitHub runner with Tk available. The output replaces the
provisional stand-in table, so the Linux tests check the same numbers a
Windows user sees.
"""

from __future__ import annotations

import json
import platform
import sys
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STRINGS = ROOT / "vanta" / "ui" / "metrics_strings.json"
OUT = ROOT / "vanta" / "ui" / "metrics_windows.json"


def main() -> int:
    data = json.loads(STRINGS.read_text(encoding="utf-8"))
    root = tk.Tk()
    root.withdraw()
    # 96 DPI is the reference the window sizes in the tests use.
    root.tk.call("tk", "scaling", 96 / 72)

    families = {name.lower() for name in tkfont.families(root)}
    if "segoe ui" not in families:
        print("Segoe UI is not installed; this job must run on Windows", file=sys.stderr)
        return 1

    sizes = data["sizes"]

    def width(text: str, size: int) -> int:
        font = tkfont.Font(root=root, family="Segoe UI", size=size)
        return int(round(font.measure(text)))

    shortcuts = []
    for row in data["shortcuts"]:
        shortcuts.append({
            "keys": row["keys"],
            "action": row["action"],
            "key_px": width(row["keys"], sizes["keycap"]),
            "action_px": width(row["action"], sizes["small"]),
        })

    folds = [{"label": row["label"], "px": width(row["label"], sizes["body"])}
             for row in data["folds"]]

    out = {
        "font": "Segoe UI",
        "dpi": 96,
        "note": "Measured with Segoe UI at 96 DPI on Windows. These are the real widths.",
        "measured_with": "Segoe UI on Windows",
        "measured_on": platform.platform(),
        "needs_windows": False,
        "sizes": sizes,
        "columns": data["columns"],
        "column_note": data["column_note"],
        "shortcuts": shortcuts,
        "folds": folds,
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    root.destroy()
    print("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
