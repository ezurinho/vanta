"""`python -m vanta.doctor`: the same report as `vanta doctor`."""
from __future__ import annotations

import sys

from .core.doctor import EXIT_MISSING, EXIT_READY, DoctorReport, inspect, main

__all__ = ["EXIT_MISSING", "EXIT_READY", "DoctorReport", "inspect", "main"]

if __name__ == "__main__":
    sys.exit(main())
