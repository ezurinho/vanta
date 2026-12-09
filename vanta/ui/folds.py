"""Which part of a fixed page gives way, as a pure height decision.

Tk reports the height a panel asks for; the font behind that number is not
part of the rule. Keeping the rule here lets a Linux test drive it with a
recorded table of Segoe UI heights, and lets the window use the live ones.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

# Below this height a scaled window shows the two-row column even when its
# measured compact column would fit: its values wrap and ask for one row more.
TIGHT_BELOW = 660


def column_need(heights: Sequence[int], gap: int = 0) -> int:
    """The room a stacked column needs, with the gaps it really has."""
    return sum(heights) + gap * max(0, len(heights) - 1)


def left_state(height: int, needs: Mapping[str, int], scaled: bool) -> str:
    """Pick the densest column that still fits, or the tight fallback."""
    if height <= 1:
        return "tight"
    if scaled and height < TIGHT_BELOW:
        return "tight"
    state = "all" if height >= needs["all"] else "compact"
    if state == "compact" and height < needs["compact"]:
        state = "tight"
    return state


def shortcuts_fit(height: int, need_all: int, shortcuts_height: int) -> bool:
    """The shortcuts are judged against the full column, never the folded one."""
    return height >= need_all + 2 + shortcuts_height


def edge_state(height: int, fixed: int, full_req: int, copy_height: int) -> str:
    """The edge keeps its numbers: the paragraph goes first, then the panel."""
    if height >= fixed + full_req:
        return "full"
    if height >= fixed + full_req - copy_height:
        return "light"
    return "hidden"
