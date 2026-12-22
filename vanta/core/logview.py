"""The visible console, read and kept: filter the lines and name saved logs.

The Logs page holds the engine's own words for one session, up to a couple of
thousand lines. Finding the lines about one brawler, one map or one error
meant scanning by eye. `filter_text` splits the query into words and keeps
every line that contains all of them, case-insensitively; `hidden` gives the
1-based ranges of the lines the view collapses, so the page hides everything
else with one tag and never rewrites the stored text.

`unique_log_name` names a saved console without overwriting an earlier save:
two clicks inside the same second used to write the same `console-<stamp>.txt`.
"""
from __future__ import annotations


def filter_terms(query) -> list[str]:
    """The query's words, case-folded; a non-string or blank query has none."""
    if not isinstance(query, str):
        return []
    return [word.casefold() for word in query.split() if word]


def filter_text(text, query) -> dict:
    """Which lines of `text` contain every word of `query`.

    Lines are 1-based, as Tk counts them; a trailing newline does not open an
    extra empty line and CRLF folds. A blank query is not a filter: every line
    is kept, `lines` and `hidden` are empty and `active` is false. An empty or
    non-string text has no lines. Repeated words do not count twice; a line
    matches when every word appears in it, in any order.
    """
    terms = filter_terms(query)
    lines = text.splitlines() if isinstance(text, str) else []
    total = len(lines)
    if not terms:
        return {"active": False, "terms": [], "total": total, "lines": [],
                "hidden": []}
    matched = []
    hidden = []
    run_start = None
    for number, line in enumerate(lines, 1):
        folded = line.casefold()
        if all(term in folded for term in terms):
            matched.append(number)
            if run_start is not None:
                hidden.append((run_start, number - 1))
                run_start = None
        elif run_start is None:
            run_start = number
    if run_start is not None:
        hidden.append((run_start, total))
    return {"active": True, "terms": terms, "total": total, "lines": matched,
            "hidden": hidden}


def filter_count(result) -> int:
    """The lines the filter keeps: its matches, or every line with no filter."""
    if not isinstance(result, dict):
        return 0
    if not result.get("active"):
        return int(result.get("total") or 0)
    return len(result.get("lines") or [])


def unique_log_name(stamp: str, exists) -> str:
    """`console-<stamp>.txt`, or `-2`, `-3`, ... when that name is taken."""
    base = "console-%s" % stamp
    name = base + ".txt"
    index = 2
    while callable(exists) and exists(name):
        name = "%s-%d.txt" % (base, index)
        index += 1
    return name
