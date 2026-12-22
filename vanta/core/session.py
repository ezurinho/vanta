"""Build the play pipeline once, the same way for the app and the bench."""
from __future__ import annotations

import time

from . import mapdata
from .brawlers import kit_for
from .defaults import ARENA
from .hud import HudReader
from .loop import Bot
from .pyla import apply_dodge_config, apply_playstyle_options
from .sandbox import load
from .sim import SimDetector, SimHud
from .stage import StageManager


def build(mode_id: str, playstyle_path: str, device=None,
          clock=time.monotonic, detector=None, brawler: str = "bull",
          options: dict | None = None, map_id: str | None = None,
          use_saved: bool = False, saved: dict | None = None):
    """Load a playstyle and wire it to the simulator: (song, detector, bot).

    `clock` is the bot's time source. The app uses the wall clock; the bench
    passes simulated time, so a seed plays the same on any machine. Saved
    option values are read only when `use_saved` is on (the app's own
    session), so a bench stays the same on every machine.
    """
    song = load(playstyle_path)
    if saved is None and use_saved:
        from . import playstyle_options
        saved = playstyle_options.saved_for(song)
    options = apply_playstyle_options(song, options, saved=saved)
    projectile_config = apply_dodge_config(song)
    if detector is None:
        if map_id is None:
            chosen = mapdata.default(mode_id)
            map_id = chosen.id if chosen is not None else None
        detector = SimDetector(mode_id, map_id=map_id)
    brawler = str(brawler or "bull").lower()
    arena = dict(ARENA)
    field = getattr(detector, "field", None)
    if field is not None:
        # A Brawl Ball map's goal is where its own render puts it, not the
        # generic strip: the brain would otherwise kick at the top of a map
        # whose goal is on the bottom.
        if getattr(field, "enemy_goal", None):
            arena["enemy_goal"] = tuple(field.enemy_goal)
            x1, y1, x2, y2 = field.enemy_goal
            arena["enemy_goal_center"] = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        if getattr(field, "own_goal", None):
            arena["own_goal"] = tuple(field.own_goal)
    bot = Bot(song, SimHud(detector), detector, device=device, brawler=brawler,
              brawlers_info={brawler: kit_for(brawler)}, humanize=False, mode=mode_id,
              clock=clock, stage=StageManager(lobby_after=30),
              hud_reader=HudReader(), arena=arena, options=options,
              projectile_config=projectile_config)
    return song, detector, bot
