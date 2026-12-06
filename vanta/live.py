"""The live route's command; its engine lives in `vanta.core.live`.

`python -m vanta.live` is the documented command, so the entry stays at this
path while the module it runs sits with the rest of the engine.
"""
from .core.live import *  # noqa: F401,F403
from .core.live import main

if __name__ == "__main__":
    raise SystemExit(main())
