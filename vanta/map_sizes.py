"""The two square map-face sizes, shared by the importer, the UI and the tests.

Brawl Stars renders are mostly portrait and a few Showdown maps are square.
A square tile keeps either whole; the sizes live here so a new downloader, a
new card and the asset test cannot silently disagree.
"""
from __future__ import annotations

MAP_SIZES = (30, 44)
MINI_SIZE, ROW_SIZE = MAP_SIZES
