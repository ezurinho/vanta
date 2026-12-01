"""Build the play pipeline once, the same way for the app and the bench."""
from __future__ import annotations

import time

from .brawlers import kit_for
from .defaults import ARENA
from .hud import HudReader
from .loop import Bot
from .sandbox import load
from .sim import SimDetector, SimHud
from .stage import StageManager


def build(mode_id: str, playstyle_path: str, device=None,
          clock=time.monotonic, detector=None, brawler: str = "bull",
          options: dict | None = None):
    """Load a playstyle and wire it to the simulator: (song, detector, bot).

    `clock` is the bot's time source. The app uses the wall clock; the bench
    passes simulated time, so a seed plays the same on any machine.
    """
    song = load(playstyle_path)
    detector = detector if detector is not None else SimDetector(mode_id)
    brawler = str(brawler or "bull").lower()
    bot = Bot(song, SimHud(detector), detector, device=device, brawler=brawler,
              brawlers_info={brawler: kit_for(brawler)}, humanize=False, mode=mode_id,
              clock=clock, stage=StageManager(lobby_after=30),
              hud_reader=HudReader(), arena=dict(ARENA), options=options)
    return song, detector, bot
