"""The roster UI is only as good as its assets: every brawler, every size."""
import os
import struct
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.core.brawlers import ROSTER
from vanta.core.resources import asset_path
from vanta.ui.portraits import SIZES, path_for

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PortraitAssetsTest(unittest.TestCase):
    def test_every_brawler_has_every_portrait_size(self):
        missing = []
        bad_header = []
        bad_size = []
        for size in SIZES:
            for brawler in ROSTER:
                path = path_for(brawler.id, size)
                if not os.path.isfile(path):
                    missing.append(path)
                    continue
                with open(path, "rb") as fh:
                    head = fh.read(24)
                if head[:8] != PNG_SIGNATURE:
                    bad_header.append(path)
                    continue
                width, height = struct.unpack(">II", head[16:24])
                if (width, height) != (size, size):
                    bad_size.append((path, width, height))
        self.assertEqual(missing, [], "missing portraits")
        self.assertEqual(bad_header, [], "files without a PNG header")
        self.assertEqual(bad_size, [], "portraits with the wrong dimensions")

    def test_source_faces_are_kept(self):
        for brawler in ROSTER:
            path = asset_path("assets", "brawlers", brawler.id + ".png")
            self.assertTrue(os.path.isfile(path), path)
