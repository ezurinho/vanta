"""Compile the per-user VANTA installer.

Run after the two exes exist:

    python scripts/build_exe.py
    python scripts/package_release.py
    python scripts/build_installer.py

The installer is built by Inno Setup 6 from installer/VANTA.iss. It installs
under %LOCALAPPDATA%\\Programs\\VANTA, needs no administrator and writes the
desktop and start-menu shortcuts. It never writes %LOCALAPPDATA%\\Vanta, so an
upgrade keeps settings, logs, learning and playstyles.

The Inno compiler is looked up in the usual per-user and machine folders, then
on PATH. Pass --compiler PATH to use another copy.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vanta import __version__  # noqa: E402

NAME = "VANTA"
SETUP = "VANTA-Setup-%s.exe" % __version__


def hidden():
    """Keep the compiler's console off the desktop."""
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": info}


def find_compiler(argv: list[str]) -> str:
    for index, item in enumerate(argv):
        if item == "--compiler" and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith("--compiler="):
            return item.split("=", 1)[1]
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""),
                     "Programs", "Inno Setup 6", "ISCC.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", ""),
                     "Inno Setup 6", "ISCC.exe"),
        os.path.join(os.environ.get("ProgramFiles", ""),
                     "Inno Setup 6", "ISCC.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        path = os.path.join(folder, "ISCC.exe")
        if os.path.isfile(path):
            return path
    return ""


def write_version() -> str:
    major, minor, patch = (list(map(int, __version__.split("."))) + [0, 0, 0])[:3]
    path = os.path.join(ROOT, "build", "installer_version.iss")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="ascii", newline="\n") as handle:
        handle.write('#define MyAppVersion "%s"\n' % __version__)
        handle.write('#define MyAppVersion4 "%d.%d.%d.0"\n'
                     % (major, minor, patch))
    return path


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    dist = os.path.join(ROOT, "dist")
    for name in ("VANTA.exe", "VANTA-Launcher.exe",
                 os.path.join("launcher", "VANTA-Launcher.exe")):
        if not os.path.isfile(os.path.join(dist, name)):
            print("FAIL: missing dist/%s; run scripts/build_exe.py first" % name)
            return 1
    compiler = find_compiler(argv)
    if not compiler:
        print("FAIL: ISCC.exe was not found; install Inno Setup 6 "
              "or pass --compiler PATH")
        return 1
    write_version()
    setup = os.path.join(dist, SETUP)
    print("compiling %s with %s..." % (SETUP, compiler))
    try:
        subprocess.run([compiler, "/Qp", os.path.join(ROOT, "installer",
                                                       "VANTA.iss")],
                       cwd=ROOT, check=True, **hidden())
    except (OSError, subprocess.CalledProcessError) as exc:
        print("FAIL: the installer did not compile: %s" % exc)
        return 1
    if not os.path.isfile(setup):
        print("FAIL: %s was not produced" % setup)
        return 1
    digest = hashlib.sha256(open(setup, "rb").read()).hexdigest()
    sums = os.path.join(dist, SETUP + ".sha256")
    with open(sums, "w", encoding="ascii", newline="\n") as handle:
        handle.write("%s  %s\n" % (digest, SETUP))
    # The published SHA256SUMS.txt is the set the release ships: the exe, the
    # installer and the licence. The release workflow writes the same three
    # lines; writing them here too keeps a local build and CI in one format.
    entries = ["%s  %s\n" % (digest, SETUP)]
    for name in ("VANTA.exe", "LICENSE"):
        path = os.path.join(dist if name.endswith(".exe") else ROOT, name)
        if os.path.isfile(path):
            entries.insert(0 if name == "VANTA.exe" else len(entries),
                           "%s  %s\n" % (hashlib.sha256(open(path, "rb").read()).hexdigest(), name))
    order = {"VANTA.exe": 0, SETUP: 1, "LICENSE": 2}
    entries.sort(key=lambda line: order.get(line.split("  ", 1)[1].strip(), 9))
    with open(os.path.join(dist, "SHA256SUMS.txt"), "w", encoding="ascii", newline="\n") as handle:
        handle.writelines(entries)
    # The release folder is the set the sums name: keep a copy of the licence
    # beside the binaries so `sha256sum -c` and the verifier run in dist.
    licence = os.path.join(ROOT, "LICENSE")
    if os.path.isfile(licence):
        dest = os.path.join(dist, "LICENSE")
        if not os.path.isfile(dest):
            with open(licence, "rb") as source_handle, open(dest, "wb") as out:
                out.write(source_handle.read())
    print("OK: %s (%.1f MB)" % (setup, os.path.getsize(setup) / (1024 * 1024)))
    print("SHA-256: %s" % digest)
    print("sums: %s" % sums)
    return 0


if __name__ == "__main__":
    sys.exit(main())
