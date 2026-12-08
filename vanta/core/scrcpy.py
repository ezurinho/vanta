"""The one headless scrcpy command line.

Both the live capture source and `scripts/extract_frames.py` record with the
same flags. Keeping the list here means a new safety flag (such as
`--no-control`) cannot be added to one path and forgotten in the other.
"""
from __future__ import annotations


def scrcpy_argv(executable: str, record: str, seconds: float | None = None,
                serial: str | None = None) -> list[str]:
    """Build `scrcpy` flags: no window, no playback, no control, one file.

    `seconds` adds scrcpy's own `--time-limit`; without it the live source
    records until it is closed. No process here can focus a window or send
    input.
    """
    # `--display-id=0` is the physical landscape display. Without it,
    # scrcpy 5 can record a private virtual display; adb input then reaches
    # the main display and the game reports NO_INPUT_CHANNEL.
    argv = [executable, "--display-id=0", "--no-audio", "--no-control",
            "--no-window", "--no-playback", "--record", record]
    if seconds is not None:
        argv.append("--time-limit=%.3f" % float(seconds))
    if serial:
        argv += ["-s", serial]
    return argv
