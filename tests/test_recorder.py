"""The dataset's frames: a corrupt PNG or a false duplicate loses data.

The recorder is the model's only source of data, so its two file formats and
its dedup are pinned here: a PNG that does not round-trip, a frame counted
twice, or a used folder mixed with a new run is data lost before training.
"""
import json
import os
import shutil
import struct
import tempfile
import unittest
import zlib

from vanta.recorder import (
    Recorder,
    _bgr_to_rgb,
    _difference,
    _rows,
    _thumbnail,
    parse_region,
    write_png,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def frame(width, height, pixel=(10, 20, 30)):
    return bytes(pixel) * (width * height)


def read_png(path):
    """Decode a PNG this code wrote: no library, just its chunks."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[:8] != PNG_MAGIC:
        raise AssertionError("not a png")
    at, chunks = 8, {}
    while at < len(blob):
        length = struct.unpack(">I", blob[at:at + 4])[0]
        tag = blob[at + 4:at + 8]
        chunks[tag] = blob[at + 8:at + 8 + length]
        at += 12 + length
    width, height, depth, kind = struct.unpack(">IIBB", chunks[b"IHDR"][:10])
    return zlib.decompress(chunks[b"IDAT"]), width, height, depth, kind


class PixelsTest(unittest.TestCase):
    def test_blue_and_red_are_swapped_not_dropped(self):
        self.assertEqual(_bgr_to_rgb(bytes((1, 2, 3, 4, 5, 6))),
                         bytes((3, 2, 1, 6, 5, 4)))

    def test_a_flat_frame_is_split_into_its_rows(self):
        rows, width, height = _rows(bytes((1, 2, 3, 4, 5, 6, 7, 8, 9)), 3, 3)
        self.assertEqual((width, height, len(rows)), (3, 3, 3))
        self.assertEqual(rows[0], bytes((3, 2, 1)))
        self.assertEqual(rows[2], bytes((9, 8, 7)))

    def test_a_list_of_rows_is_swapped_too(self):
        rows, width, height = _rows([[(1, 2, 3), (4, 5, 6)]])
        self.assertEqual((width, height), (2, 1))
        self.assertEqual(rows[0], bytes((3, 2, 1, 6, 5, 4)))

    def test_a_flat_frame_without_its_size_is_refused(self):
        with self.assertRaises(ValueError):
            _rows(bytes(9))

    def test_a_frame_with_two_channels_is_refused(self):
        class Frame:
            shape = (4, 4, 2)

        with self.assertRaises(ValueError):
            _rows(Frame())


class ThumbnailTest(unittest.TestCase):
    def test_the_grid_is_the_frames_own_cells(self):
        rows = [bytes((v, v, v)) * 4 for v in (0, 10, 20, 30)]
        # The grid samples rows 0 and 2 and columns 0 and 2 of the frame.
        self.assertEqual(_thumbnail(rows, 4, 4, cols=2, lines=2),
                         bytes((0, 0, 20, 20)))

    def test_a_grid_that_overshoots_never_leaves_the_frame(self):
        rows = [bytes((1, 2, 3)) * 4 for _ in range(4)]
        self.assertEqual(len(_thumbnail(rows, 4, 4, cols=8, lines=8)), 64)


class DifferenceTest(unittest.TestCase):
    def test_one_changed_cell_in_a_hundred_is_a_hundredth(self):
        changed = bytearray(100)
        changed[7] = 40
        self.assertAlmostEqual(_difference(bytes(100), bytes(changed)), 0.01)

    def test_a_small_move_on_a_still_map_still_counts(self):
        # A mean over the frame would call this nothing; changed cells keep
        # a brawler walking across a mostly static map visible.
        changed = bytearray(64)
        for i in range(3):
            changed[i] = 200
        self.assertEqual(_difference(bytes(64), bytes(changed)), 3 / 64)


class PngTest(unittest.TestCase):
    def test_a_png_round_trips_every_row(self):
        rows = [bytes((1, 2, 3, 250, 251, 252)), bytes((7, 8, 9, 10, 11, 12))]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "frame.png")
            write_png(path, rows, 2, 2)
            raw, width, height, depth, kind = read_png(path)
        self.assertEqual((width, height, depth, kind), (2, 2, 8, 2))
        self.assertEqual(raw, b"\x00" + rows[0] + b"\x00" + rows[1])


class RegionTest(unittest.TestCase):
    def test_the_region_is_read_in_screen_order(self):
        self.assertEqual(parse_region("10,20,300,200"),
                         {"left": 10, "top": 20,
                          "width": 300, "height": 200})

    def test_a_short_region_is_refused(self):
        with self.assertRaises(SystemExit):
            parse_region("10,20,300")


def video_frame(pixel=(10, 20, 30)):
    """A BGR frame the way the screen sources hand it over: with its shape."""
    import numpy as np
    return np.zeros((6, 8, 3), dtype=np.uint8) + np.array(pixel, dtype=np.uint8)


class FakeSource:
    def __init__(self, frames):
        self.frames = list(frames)

    def grab(self):
        return self.frames.pop(0) if self.frames else None


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def open(self, **kw):
        rec = Recorder(os.path.join(self.tmp, "run01"), **kw)
        self.addCleanup(rec.close)
        return rec

    def lines(self, name):
        path = os.path.join(self.tmp, "run01", name)
        with open(path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]

    def test_a_frame_is_a_png_with_a_manifest_and_a_label(self):
        rec = self.open()
        path = rec.capture(frame(8, 6), 8, 6, t=1.25)
        rec.close()
        self.assertTrue(os.path.isfile(path))
        manifest = self.lines("manifest.jsonl")
        labels = self.lines("labels.jsonl")
        self.assertEqual(len(manifest), 1)
        self.assertEqual(manifest[0]["file"], "frames/000001.png")
        self.assertEqual((manifest[0]["width"], manifest[0]["height"]), (8, 6))
        self.assertEqual(manifest[0]["t"], 1.25)
        self.assertEqual(labels[0]["file"], manifest[0]["file"])
        self.assertEqual(labels[0]["objects"], [])

    def test_the_session_names_the_classes_and_the_box_format(self):
        self.open().close()
        with open(os.path.join(self.tmp, "run01", "session.json"),
                  encoding="utf-8") as fh:
            session = json.load(fh)
        self.assertIn("player", session["classes"])
        self.assertIn("x1,y1,x2,y2", session["boxes"])

    def test_the_same_frame_twice_is_saved_once(self):
        rec = self.open()
        self.assertTrue(rec.capture(frame(8, 6), 8, 6, t=1.0))
        self.assertIsNone(rec.capture(frame(8, 6), 8, 6, t=1.1))
        self.assertEqual((rec.saved, rec.skipped), (1, 1))
        rec.capture(frame(8, 6, (90, 20, 30)), 8, 6, t=1.2)
        manifest = self.lines("manifest.jsonl")
        self.assertEqual(manifest[1]["skipped_before"], 1)

    def test_a_used_folder_is_refused_instead_of_mixed(self):
        rec = self.open()
        rec.capture(frame(8, 6), 8, 6, t=1.0)
        rec.close()
        with self.assertRaises(SystemExit):
            Recorder(rec.dir)

    def test_a_run_stops_at_the_frame_cap(self):
        rec = self.open(fps=100.0)
        source = FakeSource([video_frame(), video_frame((90, 20, 30))])
        self.assertEqual(rec.run(source, max_frames=2), 2)

    def test_a_run_stops_when_the_source_is_done(self):
        rec = self.open(fps=100.0)
        self.assertEqual(rec.run(FakeSource([video_frame()]), max_frames=5), 1)

    def test_a_run_stops_when_its_time_is_up(self):
        rec = self.open(fps=100.0)
        self.assertEqual(rec.run(FakeSource([video_frame()]), seconds=0.0), 0)
