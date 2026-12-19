"""The installer's pure logic, plus a Windows read-only run of both modes.

The bootstrap that downloads Python is PowerShell; the decisions that can be
tested without a machine (which archive, which paths, ADB rows, what is
missing) live in installer.py. The integration test runs the real script on
Windows with the install root in a temporary folder and asserts that neither
mode writes to the checkout.
"""
import contextlib
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import installer

ROOT = Path(__file__).resolve().parent.parent
POWERSHELL = "powershell.exe"


class ManifestTests(unittest.TestCase):
    def test_the_manifest_pins_official_python_and_pip(self):
        manifest = installer.load_manifest()
        self.assertEqual(manifest["python"]["version"], "3.12.10")
        for arch in ("amd64", "arm64"):
            build = installer.select_build(manifest, arch)
            self.assertIn("python.org/ftp/python/3.12.10/", build.embeddable.url)
            self.assertIn("embeddable-%s" % arch, build.embeddable.url)
            self.assertIn("python.org/ftp/python/3.12.10/", build.full.url)
            self.assertRegex(build.embeddable.sha256, r"^[0-9a-f]{64}$")
            self.assertRegex(build.full.sha256, r"^[0-9a-f]{64}$")
        pip = installer.pip_archive(manifest)
        self.assertIn("pythonhosted.org", pip.url)
        self.assertRegex(pip.sha256, r"^[0-9a-f]{64}$")

    def test_manifest_hashes_are_sha256(self):
        manifest = installer.load_manifest()
        archives = [manifest["pip"]]
        for arch in ("amd64", "arm64"):
            archives.extend(manifest["python"]["builds"][arch].values())
        for archive in archives:
            value = archive["sha256"]
            self.assertEqual(len(value), 64, value)
            int(value, 16)
            self.assertTrue(archive["url"].startswith("https://"))

    def test_the_full_zip_is_named_as_an_extra_tk_source(self):
        manifest = installer.load_manifest()
        self.assertIn("Tk", manifest["python"]["note"])
        self.assertIn("Lib/tkinter/", manifest["tk_entries"])
        self.assertIn("tcl/", manifest["tk_entries"])


class ArchitectureAndPythonTests(unittest.TestCase):
    def test_architecture_names(self):
        self.assertEqual(installer.detect_arch("AMD64"), "amd64")
        self.assertEqual(installer.detect_arch("x86_64"), "amd64")
        self.assertEqual(installer.detect_arch("ARM64"), "arm64")
        with self.assertRaises(installer.InstallerError):
            installer.detect_arch("x86")

    def test_paths_with_spaces_use_the_private_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "VANTA App"
            paths = installer.resolve_paths(root)
            self.assertEqual(paths.python_dir.name, "python-3.12.10-amd64")
            self.assertEqual(paths.root.name, "VANTA App")
            self.assertEqual(paths.launcher, paths.root / "vanta.cmd")
            self.assertEqual(paths.embedded_python,
                             paths.python_dir / "python.exe")
            explicit = installer.resolve_paths(
                root, embedded_python=paths.python_dir / "python.exe")
            self.assertEqual(explicit.python_dir, paths.python_dir)

    def test_find_supported_python_uses_py_launcher(self):
        def run(argv, **_kwargs):
            if "-3.12" in argv:
                return 0, "3.12\n"
            if "-3.11" in argv:
                return 0, "3.11\n"
            return 1, ""

        candidate, seen = installer.probe_pythons(
            env={}, which=lambda name: r"C:\Windows\py.exe" if name == "py" else None,
            run=run, include_current=False)
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate.version, (3, 12))
        self.assertEqual(candidate.prefix, ("-3.12",))
        self.assertIn("py -3.12 (3.12)", seen)

    def test_unsupported_python_is_reported_not_used(self):
        def run(argv, **_kwargs):
            if any("python.exe" in str(item) for item in argv):
                return 0, "3.14\n"
            return 1, ""

        candidate, seen = installer.probe_pythons(
            env={}, which=lambda name: r"C:\Python314\python.exe"
            if name == "python" else None, run=run, include_current=False)
        self.assertIsNone(candidate)
        self.assertIn("python (3.14)", seen)

    def test_32_bit_python_is_not_used(self):
        def run(_argv, **_kwargs):
            return 0, "3.12 32\n"

        candidate, seen = installer.probe_pythons(
            env={}, which=lambda name: r"C:\Python312-32\python.exe"
            if name == "python" else None, run=run, include_current=False)
        self.assertIsNone(candidate)
        self.assertEqual(seen, [])

    def test_parse_version(self):
        self.assertEqual(installer.parse_version("Python 3.12.10"),
                         (3, 12))
        self.assertIsNone(installer.parse_version("no version"))


class AdbAndMessageTests(unittest.TestCase):
    def test_parse_adb_devices_ignores_banners(self):
        text = (
            "* daemon not running; starting now\n"
            "List of devices attached\n"
            "127.0.0.1:16384\tdevice\n"
            "emulator-5554\tunauthorized\n"
            "phone\tdevice\n"
        )
        self.assertEqual(installer.parse_adb_devices(text), [
            ("127.0.0.1:16384", "device"),
            ("emulator-5554", "unauthorized"),
            ("phone", "device"),
        ])

    def test_discover_adb_reuses_an_emulator_copy(self):
        env = {
            "ProgramFiles": r"C:\Program Files",
            "ProgramFiles(x86)": r"C:\Program Files (x86)",
            "ProgramData": r"C:\ProgramData",
            "SystemDrive": r"C:",
        }
        wanted = os.path.join(r"C:\Program Files", "Netease", "MuMuPlayer",
                              "nx_main", "adb.exe")
        found, source = installer.discover_adb(
            env, which=lambda _name: None, exists=lambda path: path == wanted)
        self.assertEqual(found, wanted)
        self.assertEqual(source, "MuMu")

    def test_emulator_install_dir_is_detected_without_an_adb_binary(self):
        env = {
            "ProgramFiles": r"C:\Program Files",
            "ProgramFiles(x86)": r"C:\Program Files (x86)",
            "SystemDrive": "C:",
        }
        found = installer.detect_emulators(
            env, exists=lambda _path: False,
            isdir=lambda path: path.endswith("BlueStacks_nxt"))
        self.assertEqual(found, ["BlueStacks"])

    def test_missing_messages_name_the_fix_and_the_official_link(self):
        manifest = installer.load_manifest()
        adb = installer.missing_hint("adb", manifest)
        self.assertIn("winget install --id Google.PlatformTools -e", adb)
        self.assertIn("developer.android.com", adb)
        scrcpy = installer.missing_hint("scrcpy", manifest)
        self.assertIn("Genymobile.scrcpy", scrcpy)
        self.assertIn("github.com/Genymobile/scrcpy", scrcpy)
        onnx = installer.missing_hint("onnxruntime", manifest)
        self.assertIn("pip install onnxruntime", onnx)
        self.assertIn("onnxruntime.ai", onnx)
        self.assertIn("models", installer.missing_hint("model", manifest))

    def test_no_adb_is_a_named_missing_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = installer.resolve_paths(Path(temporary) / "VANTA App")
            report = installer.environment_report(
                paths, installer.load_manifest(), env={},
                which=lambda _name: None, exists=lambda _path: False, adb="")
            checks = {check.name: check for check in report.checks}
            self.assertEqual(checks["adb"].state, "missing")
            self.assertIn("Google.PlatformTools", checks["adb"].hint)
            self.assertEqual(checks["python"].state, "missing")

    def test_adb_with_a_device_is_reported_as_ready_for_the_emulator(self):
        def run(argv, **_kwargs):
            if argv[-1] == "devices":
                return 0, "List of devices attached\n127.0.0.1:16384\tdevice\n"
            return 1, ""

        with tempfile.TemporaryDirectory() as temporary:
            paths = installer.resolve_paths(Path(temporary) / "VANTA App")
            report = installer.environment_report(
                paths, installer.load_manifest(), env={},
                which=lambda _name: None, exists=lambda _path: False,
                adb=r"C:\tools\adb.exe", run=run, probe_devices=True)
            checks = {check.name: check for check in report.checks}
            self.assertEqual(checks["adb"].state, "ok")
            self.assertEqual(checks["device"].state, "ok")
            self.assertIn("127.0.0.1:16384", checks["device"].detail)
            self.assertEqual(checks["phone"].state, "warn")


class PlanAndLauncherTests(unittest.TestCase):
    def test_plan_names_both_downloads_and_their_hashes(self):
        manifest = installer.load_manifest()
        with tempfile.TemporaryDirectory() as temporary:
            paths = installer.resolve_paths(Path(temporary) / "VANTA App")
            actions = "\n".join(installer.plan_actions(
                manifest, "amd64", None, paths))
        self.assertIn(manifest["python"]["builds"]["amd64"]["embeddable"]["url"],
                      actions)
        self.assertIn(manifest["python"]["builds"]["amd64"]["full"]["sha256"],
                      actions)
        self.assertIn("Tk", actions)
        self.assertIn("vanta.cmd", actions)
        self.assertIn("Copy vanta", actions)
        self.assertIn("install.log", actions)

    def test_system_python_plan_does_not_download_python(self):
        manifest = installer.load_manifest()
        candidate = installer.Candidate(sys.executable, (), (3, 12), "test")
        with tempfile.TemporaryDirectory() as temporary:
            paths = installer.resolve_paths(Path(temporary) / "VANTA App")
            actions = "\n".join(installer.plan_actions(
                manifest, "amd64", candidate, paths))
        self.assertIn("Python is not downloaded", actions)
        self.assertIn("pip install -e", actions)
        self.assertIn("vanta_boot.py", actions)

    def test_explicit_python_reaches_the_module_plan(self):
        if os.name != "nt":
            self.skipTest("PowerShell forwarding is Windows-only")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "VANTA App"
            done = subprocess.run(
                [POWERSHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy",
                 "Bypass", "-File", str(ROOT / "install.ps1"), "-Python",
                 sys.executable, "-DryRun", "-InstallRoot", str(root)],
                cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("vanta_boot.py", done.stdout)
            self.assertFalse(root.exists())

    def test_install_cmd_dry_run_does_not_pause_or_install(self):
        if os.name != "nt":
            self.skipTest("install.cmd is Windows-only")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "VANTA App"
            env = os.environ.copy()
            env["HTTP_PROXY"] = env["HTTPS_PROXY"] = "http://127.0.0.1:9"
            done = subprocess.run(
                ["cmd.exe", "/d", "/c", str(ROOT / "install.cmd"),
                 "-DryRun", "-InstallRoot", str(root)],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("DryRun", done.stdout)
            self.assertNotIn("Presione una tecla", done.stdout)
            self.assertFalse(root.exists())

    def test_launcher_opens_the_app_with_pythonw(self):
        text = installer.launcher_text(
            r"C:\Users\Ana\VANTA App",
            r"C:\Users\Ana\VANTA App\.vanta\python-3.12.10-amd64\python.exe",
            r"C:\Users\Ana\VANTA App\.vanta\python-3.12.10-amd64\pythonw.exe")
        self.assertIn('cd /d "%~dp0"', text)
        self.assertIn("pythonw.exe", text)
        self.assertIn("--ui", text)
        self.assertIn('start "VANTA" /b', text)
        self.assertIn("vanta_boot.py", text)
        self.assertIn("%*", text)
        boot = installer.boot_text()
        self.assertIn("sys.path.insert", boot)
        self.assertIn("from vanta.live import main", boot)

    def test_dry_run_prints_its_plan_without_writing(self):
        manifest = installer.load_manifest()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "VANTA App"
            paths = installer.resolve_paths(root)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                installer.print_dry_run(paths, manifest, "amd64", None, env={})
            self.assertIn("DryRun", output.getvalue())
            self.assertIn("embeddable-amd64.zip", output.getvalue())
            self.assertFalse(root.exists())
            self.assertFalse(paths.venv.exists())


def _snapshot(root):
    """The installer's own files, by content, for the read-only check.

    Hashing content avoids a false failure from another test's mtime changes
    or from Windows coverage data; the install root and redirected profile are
    checked separately and must not exist either.
    """
    names = ("install.ps1", "install.cmd", "installer.py",
             "installer-manifest.json")
    result = {}
    for name in names:
        path = root / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        result[name] = (len(data), hashlib.sha256(data).hexdigest())
    return result


@unittest.skipUnless(os.name == "nt", "install.ps1 is a Windows path")
class WindowsReadOnlyModesTests(unittest.TestCase):
    def test_dry_run_and_check_leave_the_checkout_alone(self):
        with tempfile.TemporaryDirectory() as temporary:
            outer = Path(temporary)
            install_root = outer / "VANTA App"
            home = outer / "home"
            home.mkdir()
            env = os.environ.copy()
            env.update({
                "LOCALAPPDATA": str(outer / "local"),
                "USERPROFILE": str(home),
                "HOME": str(home),
                "TEMP": str(outer / "temp"),
                "TMP": str(outer / "temp"),
                "HTTP_PROXY": "http://127.0.0.1:9",
                "HTTPS_PROXY": "http://127.0.0.1:9",
                "PYTHONDONTWRITEBYTECODE": "1",
            })
            (outer / "temp").mkdir()
            before = _snapshot(ROOT)
            for mode in ("-DryRun", "-Check"):
                done = subprocess.run(
                    [POWERSHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy",
                     "Bypass", "-File", str(ROOT / "install.ps1"), mode,
                     "-InstallRoot", str(install_root)],
                    cwd=ROOT, env=env, capture_output=True, text=True,
                    timeout=120)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertIn("VANTA installer", done.stdout)
                self.assertIn("Read-only" if mode == "-Check" else "DryRun",
                              done.stdout)
                self.assertNotIn("Downloading", done.stdout)
                self.assertFalse(install_root.exists(),
                                 "%s wrote into the install root" % mode)
            # A machine with no py/python must still explain the bootstrap
            # without downloading or creating anything.
            no_python = env.copy()
            no_python["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
            for mode in ("-DryRun", "-Check"):
                done = subprocess.run(
                    [POWERSHELL, "-NoLogo", "-NoProfile", "-ExecutionPolicy",
                     "Bypass", "-File", str(ROOT / "install.ps1"), mode,
                     "-InstallRoot", str(install_root)],
                    cwd=ROOT, env=no_python, capture_output=True, text=True,
                    timeout=120)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                if mode == "-DryRun":
                    self.assertIn("embeddable", done.stdout)
                else:
                    self.assertIn("no Python", done.stdout)
                self.assertNotIn("Downloading", done.stdout)
                self.assertFalse(install_root.exists())
            self.assertEqual(_snapshot(ROOT), before)
            self.assertFalse((outer / "local").exists())
            self.assertFalse((outer / "temp" / "VANTA").exists())


if __name__ == "__main__":
    unittest.main()


def test_inno_setup_script_ships_english_only():
    """The installer wizard, buttons and messages are English-only."""
    script = (ROOT / "installer" / "VANTA.iss").read_text(encoding="utf-8")
    section = script.split("[Languages]", 1)[1].split("\n[", 1)[0]
    assert 'Name: "english"' in section
    assert "Spanish" not in section and "spanish" not in section


if __name__ == "__main__":
    unittest.main()
