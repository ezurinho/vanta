"""The writes that failed, in one sentence for the page."""
from __future__ import annotations

from ...core import resources


def save_error_text(app) -> str:
    """The failed writes currently being reported, ready for one line."""
    learning = getattr(app, "learning", None)
    errors = [error for error in (resources.LAST_SAVE_ERROR,
                                  getattr(learning, "last_save_error", None))
              if error]
    return " | ".join(errors)
