"""Window geometers with a stand-in user32, so the branches run everywhere."""

import ctypes
from ctypes import wintypes

if not hasattr(ctypes, "wintypes"):
    ctypes.wintypes = wintypes
if not hasattr(ctypes, "WINFUNCTYPE"):
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE

import os
import tempfile
import unittest
from unittest import mock

from vanta.core import live, recorder


class User32:
    def __init__(self, title="MuMu", minimized=False, visible=True, rect=True,
                 origin=True, size=(1200, 700)):
        self.title = title
        self.minimized = minimized
        self.visible = visible
        self.rect_ok = rect
        self.origin_ok = origin
        self.size = size
        self.seen = []

    def IsWindowVisible(self, hwnd):
        return self.visible

    def GetWindowTextLengthW(self, hwnd):
        return len(self.title)

    def GetWindowTextW(self, hwnd, buffer, size):
        buffer.value = self.title
        return len(self.title)

    def GetClientRect(self, hwnd, ref):
        if not self.rect_ok:
            return False
        ref._obj.right, ref._obj.bottom = self.size
        ref._obj.left = ref._obj.top = 0
        return True

    def ClientToScreen(self, hwnd, ref):
        if not self.origin_ok:
            return False
        ref._obj.x = 30
        ref._obj.y = 40
        return True

    def IsIconic(self, hwnd):
        return self.minimized

    def EnumWindows(self, callback, lparam):
        callback(123, lparam)
        return True

    def FindWindowW(self, _class, title):
        self.seen.append(title)
        return 123 if self.title else 0


class WindowRegionTest(unittest.TestCase):
    def test_find_window_region_from_a_stand_in(self):
        user32 = User32()
        with mock.patch.object(live, "_windows", return_value=user32), \
                mock.patch.object(live, "dpi_aware"), \
                mock.patch.object(live, "_process_image", return_value="C:/MuMuNxDevice.exe"), \
                mock.patch.object(live, "window_processes", return_value=("mumunxdevice.exe",)):
            region = live.find_window_region()
        self.assertEqual(region["width"], 1200)
        self.assertEqual(region["height"], 700)
        self.assertEqual((region["left"], region["top"]), (30, 40))
        self.assertEqual(region["title"], "MuMu")

    def test_find_window_region_skips_rejected_windows(self):
        cases = [User32(visible=False), User32(title=""), User32(rect=False),
                 User32(origin=False), User32(size=(100, 100)),
                 User32(minimized=True)]
        for user32 in cases:
            with mock.patch.object(live, "_windows", return_value=user32), \
                    mock.patch.object(live, "dpi_aware"), \
                    mock.patch.object(live, "_process_image", return_value="C:/MuMuNxDevice.exe"), \
                    mock.patch.object(live, "window_processes", return_value=("mumunxdevice.exe",)):
                self.assertIsNone(live.find_window_region())
        with mock.patch.object(live, "_windows", return_value=None):
            self.assertIsNone(live.find_window_region())
        with mock.patch.object(live, "_windows", return_value=User32()), \
                mock.patch.object(live, "dpi_aware"), \
                mock.patch.object(live, "_process_image", return_value="other.exe"), \
                mock.patch.object(live, "window_processes", return_value=("mumunxdevice.exe",)):
            self.assertIsNone(live.find_window_region())

    def test_window_processes_uses_the_profiles_or_the_fallback(self):
        profile = type("Profile", (), {"processes": ["MuMuNx", "Other"]})()
        with mock.patch("vanta.core.emulators.load_profiles", return_value=[profile]):
            self.assertEqual(live.window_processes(), ("mumunx", "other"))
        with mock.patch("vanta.core.emulators.load_profiles", side_effect=OSError("no")):
            self.assertEqual(live.window_processes(), live.WINDOW_PROCESS_FALLBACK)
        with mock.patch("vanta.core.emulators.load_profiles", return_value=[]):
            self.assertEqual(live.window_processes(), live.WINDOW_PROCESS_FALLBACK)

    def test_recorder_window_region(self):
        user32 = User32()
        with mock.patch("ctypes.windll", mock.Mock(user32=user32), create=True):
            region = recorder.window_region("MuMu")
        self.assertEqual(region, {"left": 30, "top": 40, "width": 1200, "height": 700})

    def test_recorder_window_errors(self):
        cases = [User32(title=""), User32(minimized=True), User32(rect=False),
                 User32(size=(0, 0))]
        for user32 in cases:
            with mock.patch("ctypes.windll", mock.Mock(user32=user32), create=True):
                with self.assertRaises(SystemExit):
                    recorder.window_region("MuMu")
