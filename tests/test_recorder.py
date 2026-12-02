import json
import os
import struct
import tempfile
import unittest
import zlib

from vanta.recorder import LABELS, Recorder, _difference, _rows, _thumbnail, write_png


def pixel_rows(width, height, color=(40, 90, 160)):
    return [[color] * width for _ in range(height)]


def flat_frame(width, height, squares=()):
    buf = bytearray(width * height * 3)
    for x0, y0, w, h, color in squares:
        row = bytes(color) * w
        for y in range(y0, y0 + h):
            i = (y * width + x0) * 3
            buf[i:i + len(row)] = row
    return buf


def read_png(path):
    """Signature, size and the first row's pixels, without an image library."""
    with open(path, "rb") as fh:
        blob = fh.read()
    assert blob[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", blob[16:24])
    pos, data = 8, b""
    while pos < len(blob):
        length = struct.unpack(">I", blob[pos:pos + 4])[0]
        tag = blob[pos + 4:pos + 8]
        chunk = blob[pos + 8:pos + 8 + length]
        if tag == b"IDAT":
            data += chunk
        pos += 12 + length
    raw = zlib.decompress(data)
    first = raw[1:1 + width * 3]        # filter byte 0, then RGB
    return width, height, [tuple(first[i:i + 3]) for i in range(0, len(first), 3)]


class PngTest(unittest.TestCase):
    def test_png_is_rgb_and_has_the_right_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "one.png")
            write_png(path, [bytes((255, 0, 0)) * 4] * 3, 4, 3)
            width, height, first = read_png(path)
            self.assertEqual((width, height), (4, 3))
            self.assertEqual(first[0], (255, 0, 0))
            self.assertEqual(len(first), 4)


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, "dataset")

    def recorder(self, **kwargs):
        rec = Recorder(self.out, **kwargs)
        self.addCleanup(rec.close)
        return rec

    def files(self):
        return sorted(os.listdir(os.path.join(self.out, "frames")))

    def lines(self, name):
        with open(os.path.join(self.out, name), encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def test_bgr_pixels_are_stored_as_rgb(self):
        rec = self.recorder()
        path = rec.capture(pixel_rows(4, 3, (10, 20, 30)))
        self.assertTrue(os.path.exists(path))
        _, _, first = read_png(path)
        self.assertEqual(first[0], (30, 20, 10))

    def test_identical_frames_are_skipped(self):
        rec = self.recorder()
        self.assertIsNotNone(rec.capture(pixel_rows(32, 18)))
        self.assertIsNone(rec.capture(pixel_rows(32, 18)))
        self.assertEqual(rec.saved, 1)
        self.assertEqual(self.files(), ["000001.png"])

    def test_a_changed_frame_is_kept(self):
        rec = self.recorder()
        rec.capture(pixel_rows(32, 18, (0, 0, 0)))
        rec.capture(pixel_rows(32, 18, (200, 200, 200)))
        self.assertEqual(rec.saved, 2)

    def test_manifest_and_labels_stay_aligned(self):
        rec = self.recorder()
        rec.capture(pixel_rows(32, 18, (0, 0, 0)))
        rec.capture(pixel_rows(32, 18, (200, 200, 200)))
        manifest = self.lines("manifest.jsonl")
        labels = self.lines("labels.jsonl")
        self.assertEqual([m["file"] for m in manifest],
                         [line["file"] for line in labels])
        self.assertEqual(manifest[0]["file"], "frames/000001.png")
        self.assertEqual(manifest[1]["skipped_before"], 0)
        self.assertEqual(labels[0]["objects"], [])
        self.assertEqual((labels[0]["width"], labels[0]["height"]), (32, 18))

    def test_session_file_lists_the_classes_to_label(self):
        self.recorder()
        with open(os.path.join(self.out, "session.json"), encoding="utf-8") as fh:
            session = json.load(fh)
        self.assertEqual(session["classes"], list(LABELS))
        self.assertIn("enemy", session["classes"])

    def test_flat_bgr_buffer_with_its_size(self):
        rec = self.recorder()
        buffer = bytearray(bytes((10, 20, 30)) * (8 * 4))
        path = rec.capture(buffer, width=8, height=4)
        _, _, first = read_png(path)
        self.assertEqual(first[0], (30, 20, 10))

    def test_flat_buffer_without_size_is_refused(self):
        rec = self.recorder()
        with self.assertRaises(ValueError):
            rec.capture(bytearray(12))

    def test_second_run_in_the_same_folder_is_refused(self):
        self.recorder().capture(pixel_rows(8, 4))
        with self.assertRaises(SystemExit):
            Recorder(self.out)

    def test_max_frames_stops_the_capture(self):
        class Source:
            def __init__(self):
                self.grabs = 0

            def grab(self):
                self.grabs += 1
                return pixel_rows(32, 18, (self.grabs * 30 % 255,) * 3)
        source = Source()
        rec = self.recorder()
        rec.run(source, max_frames=3)
        self.assertEqual(rec.saved, 3)
        self.assertEqual(source.grabs, 3)


class ThumbnailTest(unittest.TestCase):
    def test_a_mismatched_pair_is_an_error_not_a_denominator(self):
        # The two frames are a before/after of one screen: a size change is a
        # bug upstream, and the ratio must not be taken over the wrong frame.
        with self.assertRaises(ValueError):
            _difference(b"\x00" * 4, b"\x00" * 8)

    def test_difference_flags_change(self):
        dark, width, height = _rows(pixel_rows(32, 18, (0, 0, 0)))
        light, _, _ = _rows(pixel_rows(32, 18, (255, 255, 255)))
        a = _thumbnail(dark, width, height)
        self.assertEqual(_difference(a, a), 0.0)
        self.assertGreater(_difference(a, _thumbnail(light, width, height)), 0.5)

    def test_a_small_object_moving_is_not_dropped(self):
        # A brawler is a small part of a 1280x720 frame; the mean would hide it.
        square = (40, 120, 70, 80, (220, 30, 30))
        moved = (70, 120, 70, 80, (220, 30, 30))
        a = _thumbnail(*_rows(flat_frame(640, 360, [square]), 640, 360))
        b = _thumbnail(*_rows(flat_frame(640, 360, [moved]), 640, 360))
        self.assertGreater(_difference(a, b), 0.005)

    def test_a_tiny_change_is_still_a_duplicate(self):
        a = _thumbnail(*_rows(flat_frame(640, 360, [(40, 120, 70, 80, (220, 30, 30))]),
                              640, 360))
        b = _thumbnail(*_rows(flat_frame(640, 360, [(40, 120, 70, 80, (220, 30, 30)),
                                                   (300, 300, 6, 6, (255, 255, 255))]),
                              640, 360))
        self.assertLess(_difference(a, b), 0.005)


if __name__ == "__main__":
    unittest.main()
