"""Turn one parsed log into one History row."""
from __future__ import annotations

import csv
import io
import os
import time

from .modes import get


def history_entry(path: str, data: dict) -> dict:
    """One History row: the file and what its end record says it did."""
    when = time.localtime(data["mtime"])
    mode = data["mode"]
    if not mode:
        stem = os.path.basename(path)[:-6]
        parts = stem.split("_", 3)
        mode = parts[3] if len(parts) > 3 else stem
    return {
        "path": path,
        "mode": get(str(mode)).name,
        "when": when,
        "time": time.strftime("%H:%M", when),
        "seconds": data["seconds"],
        "size": data["size"],
        "result": data["result"],
        "brawler": data["brawler"],
        "goals": data["goals"],
        "kills": data["kills"],
        "deaths": data["deaths"],
        "failed": data["failed"],
        "damage": data["damage"],
        "frames": data["frames_real"],
    }


# The columns of the exported file, in the order a reader expects them.
CSV_HEADER = ("file", "mode", "ended", "result", "brawler", "goals",
              "kills", "deaths", "damage", "frames", "seconds", "size")


def _number(value, cast):
    """A number when the log carried one, empty when it did not."""
    if value is None or value == "":
        return ""
    try:
        return cast(value)
    except (TypeError, ValueError):
        return ""


# A spreadsheet runs a cell that starts with one of these as a formula. A
# brawler or file name can start with one, so the text cells are neutralized
# before csv.writer quotes them: quoting alone does not stop the formula.
_CSV_RISK = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")


def _csv_text(value) -> str:
    """Text a spreadsheet reads as text, not as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_CSV_RISK) else text


def history_csv(rows) -> str:
    """The History rows as one CSV document, in the order they are shown.

    An unknown value stays empty: a session with no brawler is not the word
    "none", and a session that did not decide a result is not a loss. The
    numbers are plain, so a spreadsheet reads them as numbers.
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        when = row.get("when")
        ended = (time.strftime("%Y-%m-%d %H:%M:%S", when)
                 if isinstance(when, time.struct_time) else "")
        writer.writerow((
            _csv_text(os.path.basename(str(row.get("path") or ""))),
            _csv_text(row.get("mode")),
            ended,
            _csv_text(row.get("result")),
            _csv_text(row.get("brawler")),
            _number(row.get("goals"), int),
            _number(row.get("kills"), int),
            _number(row.get("deaths"), int),
            _number(row.get("damage"), int),
            _number(row.get("frames"), int),
            _number(row.get("seconds"), lambda value: round(float(value), 1)),
            _number(row.get("size"), int),
        ))
    return buffer.getvalue()


def write_history_csv(rows, directory: str) -> str:
    """Write the CSV beside the logs and return the path it got.

    The bytes go to a temporary name first and are moved into place, so a
    crash or a full disk leaves no half file with a name a reader trusts.
    """
    stamp = time.strftime("%Y%m%dT%H%M%S")
    target = os.path.join(directory, "history-%s.csv" % stamp)
    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(history_csv(rows))
    os.replace(temporary, target)
    return target
