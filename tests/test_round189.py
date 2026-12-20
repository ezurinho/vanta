"""0.5.89: a green headless gate on Windows and the real per-user installer.

The Windows gate aborted with `Tcl_AsyncDelete: async handler deleted by the
wrong thread` because Tk objects were finalized off the test thread, and a
render test destroyed its window twice. These checks pin the fixes and the
installer contract (Start Menu, Apps list, shortcut, uninstall, data kept).
"""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class HeadlessGateTests(unittest.TestCase):
    def test_the_gate_collects_on_the_main_thread(self):
        spec = importlib.util.spec_from_file_location(
            "headless_suite_check", os.path.join(ROOT, "scripts", "headless_suite.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = read("scripts", "headless_suite.py")
        self.assertIn("def stopTest(self, test):", source)
        self.assertIn("gc.disable()", source)
        self.assertIn("gc.enable()", source)
        self.assertTrue(hasattr(module, "_MainThreadCollect"))
        self.assertTrue(issubclass(module._Runner, unittest.TextTestRunner))

    def test_the_render_test_never_destroys_a_window_twice(self):
        source = read("tests", "test_ui_render_headless.py")
        self.assertIn("self._setUpApp = self.app", source)
        self.assertIn("self._close_app_safely(self._setUpApp)", source)
        self.assertIn("except (tk.TclError, AttributeError):", source)
        self.assertIn("self.addCleanup(self._close_app_safely, app)", source)
        self.assertNotIn("self.addCleanup(app.destroy)", source)
        self.assertIn("def _check_home_size(self, width, height, app) -> None:", source)

    def test_the_installer_is_english_only_and_per_user(self):
        iss = read("installer", "VANTA.iss")
        self.assertIn('Name: "english"; MessagesFile: "compiler:Default.isl"', iss)
        self.assertIn("PrivilegesRequired=lowest", iss)
        self.assertIn("DefaultDirName={localappdata}\\Programs\\VANTA", iss)
        self.assertIn("UsePreviousAppDir=yes", iss)
        # Start Menu, Apps list, shortcut and uninstall entry.
        self.assertIn('Name: "{autoprograms}\\VANTA"', iss)
        self.assertIn('Name: "{autodesktop}\\VANTA"', iss)
        self.assertIn("UninstallDisplayIcon={app}\\VANTA.exe", iss)
        self.assertIn("AppId={{5E7B2F0C-3A4D-4E6B-9C1D-7A8E2F3B4C5D}", iss)
        self.assertIn('Source: "..\\dist\\VANTA.exe"', iss)
        self.assertIn('Source: "..\\dist\\VANTA-Launcher.exe"', iss)
        # Settings live in %LOCALAPPDATA%\Vanta; no uninstall entry touches it.
        self.assertFalse(any(line.strip().startswith("[UninstallDelete]") for line in iss.splitlines()))
        self.assertIn("data folder", iss.lower())

    def test_the_compiler_writes_the_setup_into_dist(self):
        source = read("scripts", "build_installer.py")
        self.assertIn('SETUP = "VANTA-Setup-%s.exe" % __version__', source)
        self.assertIn('os.path.join(ROOT, "installer",', source)
        self.assertIn("VANTA.iss", source)
        self.assertIn('os.path.join(dist, "SHA256SUMS.txt")', source)

    def test_the_release_job_builds_exe_and_installer_before_publishing(self):
        workflow = read(".github", "workflows", "windows-release.yml")
        order = [
            workflow.index("scripts/build_exe.py --no-smoke"),
            workflow.index("scripts/build_installer.py"),
            workflow.index("gh release upload $tag $files --clobber"),
        ]
        self.assertEqual(order, sorted(order))
        for name in ("VANTA.exe", "VANTA-Setup-$version.exe", "SHA256SUMS.txt", "LICENSE"):
            self.assertIn(name, workflow)


if __name__ == "__main__":
    unittest.main()
