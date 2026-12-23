"""Build dist/VANTA.exe.

One file, no console, playstyles bundled, with a Windows version resource so
the exe's properties say what it is. Run from anywhere:

    python scripts/build_exe.py

By default the build ends by launching the new exe with ``--selftest``. Pass
``--no-smoke`` on a machine where nothing may be opened. The release workflow
uses ``--no-smoke`` for the build step, then runs the packaged ``--version``
and ``--ui-smoke`` checks itself. ``--ui-smoke`` opens the real window, proves
Tk mapped it and closes it; a build that cannot show a window is not shipped.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vanta import __version__  # noqa: E402

NAME = "VANTA"
LAUNCHER = "VANTA-Launcher"

VERSION_INFO = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, 0),
    prodvers=({major}, {minor}, {patch}, 0),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'ezur'),
        StringStruct('FileDescription', 'VANTA - screen-only Brawl Stars bot'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', 'VANTA'),
        StringStruct('LegalCopyright', 'MIT'),
        StringStruct('OriginalFilename', '{original}'),
        StringStruct('ProductName', 'VANTA'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def write_version_file(original: str = "VANTA.exe",
                       name: str = "version_info.txt") -> str:
    major, minor, patch = (list(map(int, __version__.split("."))) + [0, 0, 0])[:3]
    folder = os.path.join(ROOT, "build")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(VERSION_INFO.format(major=major, minor=minor, patch=patch,
                                     version=__version__, original=original))
    return path


def hidden():
    """Windows flags that keep a child process off the desktop."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": info}


def smoke(exe: str) -> bool:
    """Run the packaged app's own selftest on a data folder of its own.

    The exe that shipped without roster photos was built and declared OK:
    the one check that would have caught it is the app's own selftest, so
    the build runs it here, on a temporary `%LOCALAPPDATA%`, and fails on a
    report that is not OK.
    """
    with tempfile.TemporaryDirectory() as base:
        env = dict(os.environ, LOCALAPPDATA=base)
        out = os.path.join(base, "ui-selftest.txt")
        try:
            done = subprocess.run([exe, "--selftest", "--out", out], env=env,
                                  capture_output=True, text=True, timeout=300,
                                  **hidden())
        except (OSError, subprocess.SubprocessError) as exc:
            print("FAIL: the packaged selftest did not run: %s" % exc)
            return False
        report = ""
        if os.path.exists(out):
            with open(out, encoding="utf-8") as fh:
                report = fh.read()
        if done.returncode == 0 and report.rstrip().endswith("OK"):
            return True
        print("FAIL: the packaged selftest is not OK")
        print((report.strip() or done.stdout or done.stderr or "").strip())
        return False


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    skip_smoke = "--no-smoke" in argv
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--add-data", os.path.join(ROOT, "playstyles") + os.pathsep + "playstyles",
        "--add-data", os.path.join(ROOT, "assets") + os.pathsep + "assets",
        "--add-data", os.path.join(ROOT, "config") + os.pathsep + "config",
        # The Windows OCR helper is a script, not an import: without it the
        # installed exe cannot read a single number.
        "--add-data", os.path.join(ROOT, "scripts", "ocr_windows.ps1")
        + os.pathsep + "scripts",
        # The cup watch helper runs as its own process, so the import
        # scanner never sees it.
        "--hidden-import", "vanta.core.cupwatch",
        "--version-file", write_version_file(),
    ]
    icon = os.path.join(ROOT, "assets", "icon.ico")
    if os.path.exists(icon):
        args += ["--icon", icon]
    args.append(os.path.join(ROOT, "run_gui.py"))

    print("building %s %s..." % (NAME, __version__))
    subprocess.run(args, cwd=ROOT, check=True, **hidden())
    exe = os.path.join(ROOT, "dist", NAME + ".exe")
    if not os.path.exists(exe):
        print("FAIL: %s was not produced" % exe)
        return 1
    size = os.path.getsize(exe) / (1024 * 1024)
    if skip_smoke:
        print("smoke skipped (--no-smoke): the exe was not launched")
    elif not smoke(exe):
        return 1
    launcher = build_launcher()
    if launcher is None:
        return 1
    print("OK: %s (%.1f MB)" % (exe, size))
    print("OK: %s (%.1f MB)" % (launcher,
                                os.path.getsize(launcher) / (1024 * 1024)))
    return 0


def build_launcher() -> str | None:
    """Build the stable entry point and its repair copy.

    The launcher is a separate one-file, windowed program. It is never
    updated by the app; the release carries the same file under `launcher/`
    only so a missing root launcher can be restored.
    """
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", LAUNCHER,
        # The launcher only reads local files and starts one process. Keep
        # the app's vision and window stacks out of its one-file bundle.
        "--exclude-module", "PIL",
        "--exclude-module", "numpy",
        "--exclude-module", "cv2",
        "--exclude-module", "onnxruntime",
        "--exclude-module", "tkinter",
        "--exclude-module", "_tkinter",
        "--version-file", write_version_file(
            "VANTA-Launcher.exe", "launcher_version_info.txt"),
    ]
    icon = os.path.join(ROOT, "assets", "icon.ico")
    if os.path.exists(icon):
        args += ["--icon", icon]
    args.append(os.path.join(ROOT, "run_launcher.py"))
    print("building %s %s..." % (LAUNCHER, __version__))
    subprocess.run(args, cwd=ROOT, check=True, **hidden())
    exe = os.path.join(ROOT, "dist", LAUNCHER + ".exe")
    if not os.path.exists(exe):
        print("FAIL: %s was not produced" % exe)
        return None
    repair = os.path.join(ROOT, "dist", "launcher")
    os.makedirs(repair, exist_ok=True)
    shutil.copy2(exe, os.path.join(repair, LAUNCHER + ".exe"))
    return exe


if __name__ == "__main__":
    sys.exit(main())
