"""The writes that failed and the files that needed repair, in one line each."""
from __future__ import annotations

from ...core import resources


def save_error_text(app) -> str:
    """The failed writes currently being reported, ready for one line."""
    learning = getattr(app, "learning", None)
    errors = [error for error in (resources.LAST_SAVE_ERROR,
                                  getattr(learning, "last_save_error", None))
              if error]
    return " | ".join(errors)


def load_notice(app) -> tuple[str, str]:
    """The last data-file repair, as `(status, message)`.

    `status` is `"recovered"` when a backup was restored or `"corrupt"` when
    a damaged file was skipped and defaults loaded. Both empty when the last
    reads were clean.
    """
    learning = getattr(app, "learning", None)
    entries = [(resources.LAST_LOAD_STATUS, resources.LAST_LOAD_NOTICE)]
    if learning is not None:
        entries.append((getattr(learning, "last_load_status", None),
                        getattr(learning, "last_load_notice", None)))
    messages = [message for _status, message in entries if message]
    if not messages:
        return "", ""
    status = ("corrupt" if any(state == "corrupt"
                               for state, message in entries if message)
              else "recovered")
    return status, " | ".join(messages)
