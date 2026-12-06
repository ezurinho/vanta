"""The words the window and the CLI share: version line, magazine, field keys.

Nothing here prints, draws or touches a device. `report.py` and `live.py` own
the CLI's voice and `ui.py` owns the window; both import the vocabulary from
here, so the GUI never has to depend on the CLI's report and the shape of the
field's frame message has one owner.
"""
from __future__ import annotations

from .. import APP_NAME, __version__

# The snapshot fields the live field draws. The runner's frame message must
# carry every one of them (tested), so a reading cannot be silently dropped
# between the engine and the screen, the exact bug that hid `stale` once.
FIELD_KEYS = ("player", "enemies", "ball", "gems", "safes", "zone",
              "teammates", "aim", "objective", "hp", "ammo", "super", "move",
              "stale")


def banner(*parts) -> str:
    """`VANTA <version> · section`: the first line of every report."""
    line = "%s %s" % (APP_NAME, __version__)
    if parts:
        line += " \u00b7 " + " \u00b7 ".join(str(part) for part in parts)
    return line


def ammo_pips(value) -> tuple:
    """Three pips for a magazine fraction: the field and the CLI share one rule."""
    if value is None:
        return ()
    full = int(round(max(0.0, min(1.0, float(value))) * 3))
    return tuple(index < full for index in range(3))


def ammo(value) -> str:
    """`2/3` for a magazine fraction, or `n/a` when the HUD had none."""
    return "n/a" if value is None else "%d/3" % sum(ammo_pips(value))
