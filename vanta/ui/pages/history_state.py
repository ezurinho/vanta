"""Which block the History page shows after a scan."""
from __future__ import annotations


def history_placeholder(failed: bool, has_rows: bool) -> str | None:
    """The block to show: painted rows stay, then an error, then empty.

    A failed scan is not "no sessions yet": the page could not read the
    folder, and the empty state's own Start button would hide that. The
    error block offers Retry instead.
    """
    if has_rows:
        return None
    return "error" if failed else "empty"
