"""The world: everything the bot knows about one frame, already normalised."""
from __future__ import annotations

import math
from dataclasses import dataclass
from dataclasses import field as dc_field

from .geometry import Rect

# Brawl Stars frames come in many resolutions. Everything is stored in the
# captured frame's pixels and converted with `scale`, so a 1080p capture and a
# 720p one produce the same decisions.
REFERENCE_HEIGHT = 720.0
# One map tile at the reference height. The paid client ships 36 px at 720p.
REFERENCE_TILE = 36.0
# The engine's hit circle is 53 px radius at 720p.
REFERENCE_BODY_RADIUS = 53.0
# What the planner blocks a walk with: half the hit circle. The sandbox and
# `nav.is_path_blocked` read it from here, so the two never disagree again.
WALK_RADIUS_SHARE = 0.5


def walk_radius(height: float) -> float:
    """The body the planner walks with, at a frame of `height` pixels."""
    return REFERENCE_BODY_RADIUS * WALK_RADIUS_SHARE * (height / REFERENCE_HEIGHT)


@dataclass
class World:
    width: int = 1280
    height: int = 720
    player: Rect | None = None
    enemies: list[Rect] = dc_field(default_factory=list)
    teammates: list[Rect] = dc_field(default_factory=list)
    walls: list[Rect] = dc_field(default_factory=list)
    bushes: list[Rect] = dc_field(default_factory=list)
    ball: tuple[float, float] | None = None
    # Mode objectives. Any mode that is not Brawl Ball lives in these.
    gems: list[Rect] = dc_field(default_factory=list)
    safes: list[Rect] = dc_field(default_factory=list)
    zones: list[Rect] = dc_field(default_factory=list)
    trophy: tuple[float, float] | None = None
    # Shells in the air, the ground an enemy super covers, and the pets that
    # outlive their owner. The brain dodges on the first and steps out of the
    # second; both used to be invisible to it.
    shots: list[Rect] = dc_field(default_factory=list)
    areas: list[Rect] = dc_field(default_factory=list)
    pets: list[Rect] = dc_field(default_factory=list)
    # New information the paid client never exposes to a playstyle.
    player_hp: float | None = None
    ammo: float | None = None
    super_charge: float | None = None
    # One entry per enemy, same order. None means the bar was not read.
    enemy_hp: list[float | None] = dc_field(default_factory=list)
    # Showdown, read as a player reads it: the boxes still standing, the power
    # cubes on the floor, the gas fronts closing in, and the map the frame is
    # on. A live frame without those detections leaves them empty, and the API
    # then says "nothing there" instead of inventing a cube or a gas front.
    field: object | None = None
    gas: list[Rect] = dc_field(default_factory=list)
    power_cubes: list[Rect] = dc_field(default_factory=list)
    cube_boxes: list[Rect] = dc_field(default_factory=list)
    spawnables: list[Rect] = dc_field(default_factory=list)
    enemy_spawnables: list[Rect] = dc_field(default_factory=list)
    teammate_spawnables: list[Rect] = dc_field(default_factory=list)

    @property
    def map_name(self) -> str:
        return str(getattr(self.field, "name", "") or "")

    @property
    def map_id(self) -> str:
        return str(getattr(self.field, "id", "") or "")

    @property
    def grid(self) -> tuple[int, int]:
        """(cols, rows) of the map this frame is on, or of the frame."""
        field_ = self.field
        if field_ is not None and getattr(field_, "cols", 0):
            return (int(field_.cols), int(field_.rows))
        return self.grid_size()

    # ---------- scale ----------
    @property
    def scale(self) -> float:
        return self.height / REFERENCE_HEIGHT if self.height else 1.0

    @property
    def tile_px(self) -> float:
        return REFERENCE_TILE * self.scale

    @property
    def body_radius(self) -> float:
        return REFERENCE_BODY_RADIUS * self.scale

    @property
    def walk_radius(self) -> float:
        return walk_radius(self.height)

    def to_tiles(self, px: float) -> float:
        return px / self.tile_px if self.tile_px else 0.0

    def to_px(self, tiles: float) -> float:
        return tiles * self.tile_px

    # ---------- helpers ----------
    @property
    def player_pos(self) -> tuple[float, float] | None:
        return self.player.center if self.player else None

    def tile_of(self, pt: tuple[float, float]) -> tuple[int, int]:
        return (int(pt[0] // self.tile_px), int(pt[1] // self.tile_px))

    def grid_size(self) -> tuple[int, int]:
        return (int(math.ceil(self.width / self.tile_px)),
                int(math.ceil(self.height / self.tile_px)))

    def is_in_bush(self, pt: tuple[float, float]) -> bool:
        return any(b.contains(pt) for b in self.bushes)

    def wall_at(self, pt: tuple[float, float]) -> bool:
        return any(w.inflated(self.body_radius * 0.6).contains(pt) for w in self.walls)
