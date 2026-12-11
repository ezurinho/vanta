"""The numbers a history or result row shows, in the page's words."""
from __future__ import annotations

from .ui_tokens import fmt_count


def record_numbers(app, entry) -> str:
    """The goals, kills, deaths and damage of a record, in the page's words."""
    parts = []
    for key in ("goals", "kills", "deaths"):
        count = entry.get(key) or 0
        if count:
            parts.append(app.t("history." + key, count=fmt_count(count),
                               es="" if count == 1 else "es",
                               s="" if count == 1 else "s"))
    if entry.get("damage"):
        parts.append(app.t("history.damage", count=fmt_count(entry["damage"])))
    return "  \u00b7  ".join(parts)
