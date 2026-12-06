"""The one heading above a block of content, shared by every card.

Profile and Settings each carried their own `_title`, and the language card
carried a third inline. Three copies are three ways for the eyebrow to
drift; this is the card's one heading.
"""
from __future__ import annotations

from . import theme as T


def card_title(parent, text):
    """Draw a card's heading above its content and return the label."""
    return T.card_heading(parent, text)
