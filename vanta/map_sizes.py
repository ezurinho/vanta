"""The two square map-face sizes, shared by the importer, the UI and the tests.

Brawl Stars renders are mostly portrait and a few Showdown maps are square.
A square tile keeps either whole; the sizes live here so a new downloader, a
new card and the asset test cannot silently disagree.
"""
from __future__ import annotations

MAP_SIZES = (30, 44)
MINI_SIZE, ROW_SIZE = MAP_SIZES
# The alpha mask of the assets and the tile's rounded edge have to be the
# same radius, or a square Showdown map leaves a hard corner on the card.
MAP_RADII = (7, 8)
MINI_RADIUS, ROW_RADIUS = MAP_RADII
# A size and its radius are one pair, not two independent choices: a
# caller cannot ask for the 30 px asset with the 44 px corner.
MAP_RADIUS = dict(zip(MAP_SIZES, MAP_RADII, strict=True))
