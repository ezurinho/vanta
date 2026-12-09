"""Recorded Segoe UI widths, loaded from a JSON table.

Tk on Linux measures its own fallback font, so the Windows fold numbers can
only be checked against a table. The table stays in the repository and the
tests load it on every platform. Values still marked ``needs_windows`` came
from a metric-compatible stand-in and need one pass on Windows.
"""
from __future__ import annotations

import json
from pathlib import Path

TABLE = Path(__file__).with_name("segoe_metrics.json")
SHORTCUT_GAP = 10  # px between the keycap and its action, settings.py


class Metrics:
    def __init__(self, data: dict) -> None:
        self.data = data
        self._widths: dict[tuple[str, int], int] = {}
        for row in data.get("shortcuts", ()):
            key_size = data["sizes"]["keycap"]
            small_size = data["sizes"]["small"]
            self._widths[(row["keys"], key_size)] = int(row["key_px"])
            self._widths[(row["action"], small_size)] = int(row["action_px"])
        for row in data.get("folds", ()):
            self._widths[(row["label"], data["sizes"]["body"])] = int(row["px"])

    @property
    def needs_windows(self) -> bool:
        return bool(self.data.get("needs_windows"))

    def width(self, text: str, size: int) -> int | None:
        return self._widths.get((text, int(size)))

    def column(self, window: int) -> int:
        return int(self.data["columns"][str(window)])

    def shortcut_rows(self):
        return list(self.data.get("shortcuts", ()))

    def fold_rows(self):
        return list(self.data.get("folds", ()))

    def row_fits(self, window: int) -> list[tuple[str, int, int]]:
        """Each shortcut row as (action, used px, column px)."""
        column = self.column(window)
        rows = []
        for row in self.shortcut_rows():
            used = int(row["key_px"]) + SHORTCUT_GAP + int(row["action_px"])
            rows.append((row["action"], used, column))
        return rows


_CACHE: Metrics | None = None


def load(path: Path | None = None) -> Metrics:
    global _CACHE
    if path is None and _CACHE is not None:
        return _CACHE
    data = json.loads((path or TABLE).read_text(encoding="utf-8"))
    metrics = Metrics(data)
    if path is None:
        _CACHE = metrics
    return metrics


def install(metrics: Metrics | None = None) -> Metrics:
    """Point theme.measure at the table. Tests call this and clear it after."""
    from . import theme

    metrics = metrics or load()
    theme.inject_metrics(metrics)
    return metrics


def clear() -> None:
    from . import theme

    theme.inject_metrics(None)
