"""The map pool is real data: every lane, name, mode and box checked."""
import json
import os
import struct
import unittest

try:
    from PIL import Image
except ImportError:  # the test gate installs Pillow; the app never needs it
    Image = None

from vanta.core import mapdata
from vanta.core.mapdata import BUSH, WALL, MapDef, parse_boxes
from vanta.ui.map_sizes import MAP_RADII, MAP_RADIUS, MAP_SIZES

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "assets", "maps.json")
MAP_DIR = os.path.join(ROOT, "assets", "maps")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PoolTest(unittest.TestCase):
    def test_the_pool_is_real_and_big_enough(self):
        self.assertGreaterEqual(len(mapdata.ALL_MAPS), 24)
        self.assertEqual(len({entry.id for entry in mapdata.ALL_MAPS}),
                         len(mapdata.ALL_MAPS), "duplicate map ids")
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                self.assertTrue(entry.name.strip())
                self.assertIn(entry.mode, mapdata.MODES)
                self.assertTrue(entry.source.startswith("https://brawlify.com/maps/"))
                self.assertTrue(entry.credit)

    def test_every_mode_the_pool_names_has_maps(self):
        summary = mapdata.summary()
        self.assertEqual(summary["maps"], len(mapdata.ALL_MAPS))
        for mode in mapdata.MODES:
            self.assertTrue(mapdata.for_mode(mode), mode)
        self.assertGreaterEqual(len(mapdata.for_mode("showdown_trio")), 20,
                                "Trio Showdown is the user's training mode")

    def test_every_grid_is_rectangular_and_only_cells(self):
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                self.assertGreaterEqual(entry.rows, 15)
                self.assertGreaterEqual(entry.cols, 15)
                self.assertEqual(len(entry.grid), entry.rows)
                for row in entry.grid:
                    self.assertEqual(len(row), entry.cols)
                    self.assertTrue(set(row) <= set(mapdata.CELLS))
                self.assertGreaterEqual(sum(row.count(WALL) for row in entry.grid), 1,
                                        "a map with no wall is a room")
                self.assertEqual(entry.walls, parse_boxes(entry.grid, WALL,
                                                         entry.tile_px, entry.origin))
                self.assertEqual(entry.bushes, parse_boxes(entry.grid, BUSH,
                                                          entry.tile_px, entry.origin))

    def test_3v3_maps_are_wide_and_showdown_maps_are_square(self):
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                if (entry.mode.startswith("showdown")
                        or entry.mode in ("boss_fight", "gem_grab_5v5")):
                    self.assertEqual(entry.cols, entry.rows)
                else:
                    self.assertGreater(entry.cols, entry.rows)


class GeometryTest(unittest.TestCase):
    def test_parse_boxes_merges_runs_and_keeps_corners_apart(self):
        grid = (
            "....",
            ".##.",
            ".##.",
            "..*.",
            ".*..",
        )
        self.assertEqual(parse_boxes(grid, WALL, 10.0, (0.0, 0.0)),
                         ((10.0, 10.0, 30.0, 30.0),))
        self.assertEqual(parse_boxes(grid, BUSH, 10.0, (0.0, 0.0)),
                         ((20.0, 30.0, 30.0, 40.0), (10.0, 40.0, 20.0, 50.0)))

    def test_boxes_are_in_frame_pixels(self):
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                for boxes, kind in ((entry.walls, "wall"), (entry.bushes, "bush")):
                    for box in boxes:
                        self.assertEqual(len(box), 4, kind)
                        x1, y1, x2, y2 = box
                        self.assertLess(x1, x2)
                        self.assertLess(y1, y2)
                        self.assertGreaterEqual(x1, 0.0)
                        self.assertGreaterEqual(y1, 0.0)
                        self.assertLessEqual(x2, 1280.0)
                        self.assertLessEqual(y2, 720.0)

    def test_spawn_and_objective_are_not_inside_a_wall(self):
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                self.assertNotEqual(entry.cell_at(entry.spawn), WALL)
                self.assertNotEqual(entry.cell_at(entry.objective), WALL)
                for point in entry.enemy_spawns:
                    self.assertNotEqual(entry.cell_at(point), WALL)
                if entry.mode == "brawl_ball":
                    self.assertIsNotNone(entry.own_goal)
                    self.assertIsNotNone(entry.enemy_goal)
                else:
                    self.assertIsNone(entry.own_goal)
                    self.assertIsNone(entry.enemy_goal)

    def test_the_cell_helpers_read_the_same_grid(self):
        entry = mapdata.default("showdown_trio")
        self.assertIsNotNone(entry)
        self.assertGreater(entry.tile_px, 0.0)
        opened = entry.walkable_cells()
        self.assertTrue(opened)
        self.assertTrue(entry.is_open(entry.spawn) or entry.is_bush(entry.spawn))
        self.assertEqual(entry.cell_at((-100.0, -100.0)), WALL)


class PickTest(unittest.TestCase):
    def test_pick_is_deterministic_and_stays_in_the_mode(self):
        for mode in mapdata.MODES:
            with self.subTest(mode=mode):
                first = mapdata.pick(mode, seed=7)
                self.assertIsNotNone(first)
                self.assertEqual(first, mapdata.pick(mode, seed=7))
                self.assertEqual(first.mode, mode)
                for seed in range(12):
                    entry = mapdata.pick(mode, seed=seed)
                    self.assertIsNotNone(entry)
                    self.assertEqual(entry.mode, mode)
                if len(mapdata.for_mode(mode)) > 1:
                    self.assertGreater(len({mapdata.pick(mode, seed=seed).id
                                            for seed in range(24)}), 1,
                                       "the seed never changes the map")

    def test_default_picks_a_known_map_and_unknown_modes_answer_none(self):
        for mode in mapdata.MODES:
            with self.subTest(mode=mode):
                entry = mapdata.default(mode)
                self.assertIsNotNone(entry)
                self.assertEqual(entry.mode, mode)
                self.assertIs(mapdata.pick(mode, seed=None), entry)
        self.assertIsNone(mapdata.default("robo_rumble"))
        self.assertIsNone(mapdata.pick("robo_rumble", seed=1))
        self.assertIsNone(mapdata.by_id("not-a-map"))
        self.assertEqual(mapdata.for_mode("robo_rumble"), ())

    def test_aliases_are_the_same_pool(self):
        trio = mapdata.for_mode("showdown_trio")
        self.assertEqual(mapdata.for_mode("trio"), trio)
        self.assertEqual(mapdata.for_mode("Trio Showdown"), trio)
        self.assertEqual(mapdata.for_mode("brawlball"),
                         mapdata.for_mode("brawl_ball"))

    def test_a_slug_names_the_same_map(self):
        entry = mapdata.default("showdown_trio")
        self.assertIs(mapdata.by_slug(mapdata.slug(entry, full=True)), entry)
        self.assertIn(entry.id, mapdata.MAPS)
        self.assertIs(mapdata.MAPS[entry.id], entry)
        self.assertIs(mapdata.by_id(mapdata.slug(entry, full=True)), entry)


class AssetTest(unittest.TestCase):
    def test_every_map_has_a_png_face(self):
        total = 0
        for entry in mapdata.ALL_MAPS:
            with self.subTest(map=entry.id):
                path = os.path.join(ROOT, entry.image)
                self.assertTrue(os.path.isfile(path), path)
                total += os.path.getsize(path)
                with open(path, "rb") as handle:
                    head = handle.read(24)
                self.assertEqual(head[:8], PNG_SIGNATURE)
                width, height = struct.unpack(">II", head[16:24])
                self.assertLessEqual(max(width, height), 220)
                self.assertGreater(min(width, height), 0)
                self.assertLessEqual(width, height,
                                     "a Brawl Stars map render is portrait")
        self.assertLess(total, 2 * 1024 * 1024, "map faces over 2 MB")

    def test_every_map_has_the_two_ui_faces(self):
        self.assertEqual(len(MAP_SIZES), len(MAP_RADII))
        for entry in mapdata.ALL_MAPS:
            for height, radius in zip(MAP_SIZES, MAP_RADII, strict=True):
                with self.subTest(map=entry.id, height=height):
                    self.assertEqual(MAP_RADIUS[height], radius)
                    path = os.path.join(MAP_DIR, str(height),
                                        "%s.png" % entry.id)
                    self.assertTrue(os.path.isfile(path), path)
                    with open(path, "rb") as handle:
                        head = handle.read(24)
                    self.assertEqual(head[:8], PNG_SIGNATURE)
                    width, image_height = struct.unpack(">II", head[16:24])
                    self.assertEqual(image_height, height)
                    self.assertGreater(width, 0)
                    self.assertLessEqual(width, image_height,
                                         "a map face is never wider than tall")
                    if Image is not None:
                        face = Image.open(path).convert("RGBA")
                        self.assertEqual(face.getpixel((0, 0))[3], 0,
                                         "a square map corner is not rounded")
                        self.assertEqual(face.getpixel((width // 2,
                                                        height // 2))[3], 255)
                        self.assertGreater(radius, 0)
        self.assertLess(os.path.getsize(DATA), 1024 * 1024, "map pool over 1 MB")

    def test_the_pool_file_carries_its_source(self):
        with open(DATA, encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload.get("version"), 1)
        self.assertIn("brawlapi.com", payload.get("source", ""))
        self.assertIn("Brawlify", payload.get("credit", ""))
        self.assertEqual(len(payload.get("maps") or []), len(mapdata.ALL_MAPS))


class FrozenMapTest(unittest.TestCase):
    def test_a_map_cannot_be_mutated(self):
        entry = next(iter(mapdata.ALL_MAPS))
        self.assertIsInstance(entry, MapDef)
        with self.assertRaises(AttributeError):
            entry.name = "changed"


if __name__ == "__main__":
    unittest.main()
