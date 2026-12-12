"""Package the built exe for a release.

Run after ``scripts/build_exe.py``:

    python scripts/package_release.py

Writes ``dist/VANTA-<version>-win64.zip`` (the app, the stable launcher, the
launcher repair copy, README, LICENSE and a SHA256SUMS.txt for them) and
``dist/SHA256SUMS.txt`` for the app, the launcher, the zip and the published
licence. The GitHub workflow runs the same script, so a local package and the
published one are made by one owner.
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from vanta import __version__  # noqa: E402

NAME = "VANTA"
LAUNCHER = "VANTA-Launcher.exe"


def digest(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def main() -> int:
    dist = os.path.join(ROOT, "dist")
    exe = os.path.join(dist, NAME + ".exe")
    launcher = os.path.join(dist, LAUNCHER)
    repair = os.path.join(dist, "launcher", LAUNCHER)
    docs = [("README.md", os.path.join(ROOT, "README.md")),
            ("LICENSE", os.path.join(ROOT, "LICENSE"))]
    for name, path in [("the executable", exe), ("the launcher", launcher),
                       ("the launcher repair copy", repair)] + docs:
        if not os.path.isfile(path):
            print("FAIL: missing %s: %s" % (name, path))
            return 1

    bundle = "%s-%s-win64" % (NAME, __version__)
    zip_path = os.path.join(dist, bundle + ".zip")
    inner = "\n".join(
        ["%s  %s" % (digest(exe), NAME + ".exe"),
         "%s  %s" % (digest(launcher), LAUNCHER),
         "%s  launcher/%s" % (digest(repair), LAUNCHER)]
        + ["%s  %s" % (digest(path), name) for name, path in docs]
    ) + "\n"

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        archive.write(exe, NAME + ".exe")
        archive.write(launcher, LAUNCHER)
        archive.write(repair, "launcher/" + LAUNCHER)
        for name, path in docs:
            archive.write(path, name)
        archive.writestr("SHA256SUMS.txt", inner)

    # Only the assets the release publishes. The launcher travels inside the
    # ZIP and has its own SHA256SUMS.txt there; naming it here promised a
    # separate download that the workflow never uploaded.
    sums = "\n".join([
        "%s  %s" % (digest(exe), NAME + ".exe"),
        "%s  %s" % (digest(zip_path), os.path.basename(zip_path)),
        "%s  LICENSE" % digest(os.path.join(ROOT, "LICENSE")),
    ]) + "\n"
    sums_path = os.path.join(dist, "SHA256SUMS.txt")
    with open(sums_path, "w", encoding="ascii", newline="\n") as handle:
        handle.write(sums)

    print("exe:  %s (%.1f MB)" % (exe, os.path.getsize(exe) / (1024 * 1024)))
    print("zip:  %s (%.1f MB)" % (zip_path,
                                  os.path.getsize(zip_path) / (1024 * 1024)))
    print("sums: %s" % sums_path)
    print(sums, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
