"""The playstyle CLI, NMS and the recorder command line."""

import os
import shutil
import tempfile
import unittest
from unittest import mock

import numpy as np

from vanta import pyla
from vanta.core import recorder, vision
from vanta.core.geometry import Rect


class NmsTest(unittest.TestCase):
    def test_iou_and_areas(self):
        a = vision.Detection("enemy", Rect(0, 0, 10, 10))
        b = vision.Detection("enemy", Rect(5, 0, 15, 10))
        self.assertEqual(a.area, 100.0)
        self.assertAlmostEqual(vision.iou(a.box, b.box), 50.0 / 150.0)
        self.assertEqual(vision.iou(Rect(0, 0, 1, 1), Rect(2, 2, 3, 3)), 0.0)

    def test_greedy_and_matrix_paths(self):
        boxes = [vision.Detection("enemy", Rect(0, 0, 10, 10), 0.9),
                 vision.Detection("enemy", Rect(1, 1, 11, 11), 0.8),
                 vision.Detection("enemy", Rect(50, 50, 60, 60), 0.7),
                 vision.Detection("ally", Rect(0, 0, 10, 10), 0.6)]
        kept = vision.nms(boxes, 0.45)
        self.assertEqual(len(kept), 3)
        python = vision._nms_python(list(boxes), 0.45)
        self.assertEqual(len(python), 2)
        self.assertIs(vision.nms(boxes)[0], kept[0])
        self.assertEqual(vision.nms([]), [])


class PylaCliTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.bundled = os.path.join(os.path.dirname(__file__), "..",
                                    "playstyles", "universal.pyla")
        shutil.copy(self.bundled, os.path.join(self.folder, "universal.pyla"))

    def tearDown(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def run_cli(self, *args):
        return pyla.main(list(args) + ["--dir", self.folder])

    def test_create_duplicate_edit_and_list(self):
        self.assertEqual(self.run_cli("create", "--id", "one", "--name", "One",
                                      "--author", "Ezurinho"), 0)
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "one.pyla")))
        self.assertEqual(self.run_cli("create", "--id", "one", "--name", "One"), 2)
        self.assertEqual(pyla.main(["create", "--dir", self.folder, "--id", "x", "--name", "X"]), 0)
        self.assertEqual(self.run_cli("duplicate", "one", "--as", "two",
                                      "--name", "Two"), 0)
        self.assertEqual(self.run_cli("duplicate", "one", "--as", "two"), 2)
        self.assertEqual(self.run_cli("edit", "one", "--set", "aggression=1.2"), 0)
        self.assertEqual(self.run_cli("edit", "one", "--set", "broken"), 2)
        self.assertEqual(self.run_cli("list"), 0)
        self.assertEqual(self.run_cli("list", "--json"), 0)
        self.assertEqual(self.run_cli("validate", os.path.join(self.folder,
                                                               "one.pyla")), 0)

    def test_export_prints_and_writes(self):
        self.assertEqual(self.run_cli("export"), 0)
        out = os.path.join(self.folder, "exported.pyla")
        self.assertEqual(self.run_cli("export", "--out", out), 0)
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(self.run_cli("export", "--out", out), 2)
        self.assertEqual(self.run_cli("export", "--out", out, "--force"), 0)

    def test_create_without_a_template_and_export_errors(self):
        empty = tempfile.mkdtemp()
        try:
            self.assertEqual(pyla.main(["create", "--dir", empty, "--id", "new", "--name", "New"]), 0)
            self.assertEqual(pyla.main(["export", "--dir", empty]), 0)
            self.assertEqual(pyla.main(["validate", os.path.join(empty, "absent.pyla")]), 2)
        finally:
            shutil.rmtree(empty, ignore_errors=True)
        self.assertEqual(self.run_cli("list"), 0)

    def test_main_reports_a_bad_document(self):
        path = os.path.join(self.folder, "bad.pyla")
        open(path, "w", encoding="utf-8").write("not a playstyle")
        self.assertEqual(self.run_cli("validate", path), 2)


class RecorderCliTest(unittest.TestCase):
    def test_video_main_saves_frames(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            video = os.path.join(folder, "clip.avi")
            writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 5.0,
                                     (64, 48))
            if not writer.isOpened():
                self.skipTest("no MJPG encoder")
            for value in (0, 60, 120, 180):
                writer.write(np.full((48, 64, 3), value, np.uint8))
            writer.release()
            out = os.path.join(folder, "dataset")
            self.assertEqual(recorder.main(["--out", out, "--video", video,
                                            "--max", "2", "--fps", "5"]), 0)
            self.assertTrue(os.path.isdir(os.path.join(out, "frames")))
