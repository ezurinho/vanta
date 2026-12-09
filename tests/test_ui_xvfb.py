"""Boot the real window on a virtual display and prove the frames have size.

Run it under `xvfb-run -a python -m unittest tests.test_ui_xvfb`, or with a
DISPLAY that already points at an X server. It skips when neither exists:
the headless suite must not pretend it opened a window.
"""

import os
import shutil
import tempfile
import unittest

try:
    import tkinter  # noqa: F401
except ImportError:
    tkinter = None
    TK_ERROR = "this Python has no _tkinter"
else:
    TK_ERROR = "Tk is available"

if tkinter is not None:
    try:
        _probe = tkinter.Tk()
        _probe.destroy()
    except tkinter.TclError as exc:
        TK_ERROR = f"no display: {exc}"


@unittest.skipUnless(tkinter is not None and TK_ERROR == "Tk is available",
                     TK_ERROR)
class WindowSmokeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = os.environ.copy()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        self.tmp.cleanup()

    def test_the_window_and_its_pages_have_size(self):
        os.environ["LOCALAPPDATA"] = self.tmp.name
        from vanta.ui import app as ui

        app = ui.App(persist=False, hidden=True, language="en")
        self.addCleanup(app.destroy)
        app.overrideredirect(True)
        app.geometry("1280x800+0+0")
        app.deiconify()
        for _ in range(4):
            app.update()
        self.assertGreater(app.winfo_width(), 0)
        self.assertGreater(app.winfo_height(), 0)
        for name in ("home", "queue", "profile", "settings"):
            app.show_page(name)
            for _ in range(2):
                app.update()
            page = app.pages[name]
            self.assertGreater(page.winfo_width(), 0, f"{name} has no width")
            self.assertGreater(page.winfo_height(), 0, f"{name} has no height")
        shutil.rmtree(self.tmp.name, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
