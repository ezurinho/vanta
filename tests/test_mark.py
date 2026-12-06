"""The VANTA mark: one gold, one geometry, two renderers.

The mark is the app's face: the .ico, the window icon and the rail all
draw from the same constants, so a colour changed once changes them all.
"""
import unittest

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: the GUI modules need a real Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:  # headless: vanta.theme imports Tk
    raise unittest.SkipTest("Tk is unavailable") from exc

from vanta.ui import mark
from vanta.ui import theme as T

try:
    import PIL  # noqa: F401  (only the icon build needs it)
except ImportError:                             # pragma: no cover - optional
    PIL = None


class MarkColourTest(unittest.TestCase):
    def test_the_marks_gold_is_the_apps_copper(self):
        self.assertEqual(mark.GOLD, T.ACCENT,
                         "the .ico's gold and the rail's gold are two")

    @unittest.skipUnless(PIL is not None, "Pillow is in the test extra")
    def test_the_rendered_mark_is_the_marks_own_gold(self):
        image = mark.render(64)
        # The hood's centre, well inside the twenty-point body and clear of
        # both eye slits: the pixel a person recognises the mark by.
        self.assertEqual(image.getpixel((32, 25)), mark.rgb(mark.GOLD) + (255,))

    @unittest.skipUnless(PIL is not None, "Pillow is in the test extra")
    def test_the_rendered_mark_is_the_marks_own_border(self):
        image = mark.render(64)
        self.assertEqual(image.getpixel((32, 0)), mark.rgb(mark.BORDER) + (255,))

    @unittest.skipUnless(PIL is not None, "Pillow is in the test extra")
    def test_the_rendered_mark_is_the_marks_own_ink_at_its_eyes(self):
        image = mark.render(64)
        self.assertEqual(image.getpixel((26, 31)), mark.rgb(mark.INK) + (255,))


class MarkDrawTest(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.canvas = tk.Canvas(self.root, width=64, height=64)

    def test_the_mark_is_the_hood_and_its_two_eyes(self):
        mark.draw(self.canvas, 64, 2, 3, color="#F2764A")
        items = self.canvas.find_all()
        self.assertEqual(len(items), 3)
        body = self.canvas.coords(items[0])
        self.assertEqual(len(body), 2 * 20, "the hood lost a point")
        self.assertEqual(self.canvas.itemcget(items[0], "fill").lower(),
                         "#f2764a")
        self.assertAlmostEqual(min(body[0::2]), 2 + 54 * 0.25, places=6)
        for eye in items[1:]:
            self.assertEqual(len(self.canvas.coords(eye)), 8)
            self.assertEqual(self.canvas.itemcget(eye, "fill").lower(),
                             mark.INK.lower())
