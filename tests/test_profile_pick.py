"""The measured SELECT point lives in the device profile."""
import os
import tempfile
import unittest

from vanta.core import profiles


class PickProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_a_pick_point_survives_a_save_and_a_load(self):
        profile = profiles.DeviceProfile(
            "127.0.0.1:16384", "mumu", "C:/adb.exe", 1920, 1080, 240, 0,
            pick_button=(0.1354, 0.9111))
        profiles.save_profile(profile, self.tmp.name)
        loaded = profiles.load_profile("127.0.0.1:16384", self.tmp.name)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.pick_button, (0.1354, 0.9111))

    def test_the_helper_updates_only_the_pick_point(self):
        profile = profiles.DeviceProfile(
            "phone", "usb", "C:/adb.exe", 1080, 1920, 420, 0)
        profiles.save_profile(profile, self.tmp.name)
        profiles.save_pick_button("phone", (0.14, 0.91), self.tmp.name)
        loaded = profiles.load_profile("phone", self.tmp.name)
        self.assertEqual(loaded.pick_button, (0.14, 0.91))
        self.assertEqual((loaded.width, loaded.height), (1080, 1920))

    def test_a_point_outside_the_frame_is_refused(self):
        self.assertFalse(os.path.exists(
            profiles.profile_path("missing", self.tmp.name)))
        with self.assertRaises(profiles.ProfileError):
            profiles.save_pick_button("missing", (0.14, 0.91), self.tmp.name)
        profile = profiles.DeviceProfile(
            "phone", "usb", "C:/adb.exe", 1080, 1920, 420, 0)
        profiles.save_profile(profile, self.tmp.name)
        with self.assertRaises(profiles.ProfileError):
            profiles.save_pick_button("phone", (1.4, 0.91), self.tmp.name)


if __name__ == "__main__":
    unittest.main()
