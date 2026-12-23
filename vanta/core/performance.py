"""Capture profiles: how much of the screen the live route reads.

Pyla-RL ships Balanced, low-end, quality and high-ips presets. VANTA's live
route reads scrcpy at 720p, 60 fps and 4M by default; a slower machine can
drop to 480p, 30 fps and 2M, and a fast one can raise the stream. The
profile only changes the capture flags; the engine, the playstyle and the
farm plan stay the same.
"""
from __future__ import annotations

PROFILES = ("balanced", "low-end", "quality", "high-ips")
DEFAULT_PROFILE = "balanced"

# max-size, max-fps, bit-rate for each profile.
CAPTURE = {
    "balanced": (720, 60, "4M"),
    "low-end": (480, 30, "2M"),
    "quality": (1080, 60, "8M"),
    "high-ips": (720, 90, "6M"),
}


def normalise_profile(value) -> str:
    """Return a supported profile name, or balanced. Never raise."""
    text = str(value or "").strip().lower()
    return text if text in CAPTURE else DEFAULT_PROFILE


def next_profile(value) -> str:
    """The next profile in the one-button cycle."""
    current = normalise_profile(value)
    return PROFILES[(PROFILES.index(current) + 1) % len(PROFILES)]


def capture_args(profile) -> list:
    """The live flags for a profile; balanced keeps the engine defaults."""
    name = normalise_profile(profile)
    if name == DEFAULT_PROFILE:
        return []
    size, fps, rate = CAPTURE[name]
    return ["--max-size", str(size), "--max-fps", str(fps),
            "--bit-rate", rate]
