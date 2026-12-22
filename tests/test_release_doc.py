"""The release pages against the version the tree ships.

`docs/RELEASES.md` is the page a person opens before downloading an asset, and
it drifted: it still called 0.5.3 current while the tree and the release page
were at 0.5.8, and four released versions never reached the table. Nothing read
it, so nothing noticed.

The numbers here come from the files, not from a copy: `pyproject.toml`,
`.github/version`, `vanta/__init__.py`, the release-notes heading and the
history table have to state the same version, every row has to carry a commit,
and the rows have to be newest first.
"""

from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# `version = "0.5.8"` under `[project]`, and the dunder the package exports.
VERSION = re.compile(r"^version = \"(\d+\.\d+\.\d+)\"$", re.MULTILINE)
DUNDER = re.compile(r"__version__ = \"(\d+\.\d+\.\d+)\"")
# `Release [0.5.8](...) carries ...`
README_RELEASE = re.compile(r"^Release \[(\d+\.\d+\.\d+)\]", re.MULTILINE)
# `# VANTA 0.5.8`
NOTES_HEADING = re.compile(r"^# VANTA (\d+\.\d+\.\d+)$", re.MULTILINE)
# `The current release is **v0.5.8**.`, however the line wraps.
CURRENT = re.compile(r"The current release\s+is \*\*v(\d+\.\d+\.\d+)\*\*")
# `| v0.5.8 | `b8377a5d9ba0` | VANTA 0.5.8 |`
ROW = re.compile(r"^\| (v\d+\.\d+\.\d+) \| `([0-9a-f]{12})` \| (.+?) \|$", re.MULTILINE)


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def _version(name, pattern):
    found = pattern.search(_read(name))
    if not found:
        raise AssertionError("%s states no version for %r" % (name, pattern.pattern))
    return found.group(1)


def _key(version):
    return tuple(int(part) for part in version.lstrip("v").split("."))


def _rows():
    return ROW.findall(_read("docs/RELEASES.md"))


class ReleaseDocTest(unittest.TestCase):
    def test_every_page_states_the_version_the_tree_ships(self):
        shipped = _version("pyproject.toml", VERSION)
        stated = {
            "pyproject.toml": shipped,
            ".github/version": _read(".github/version").strip(),
            "vanta/__init__.py": _version("vanta/__init__.py", DUNDER),
            "README.md": _version("README.md", README_RELEASE),
            "docs/RELEASE_NOTES.md": _version("docs/RELEASE_NOTES.md", NOTES_HEADING),
            "docs/RELEASES.md": _version("docs/RELEASES.md", CURRENT),
        }
        for name, version in stated.items():
            with self.subTest(page=name):
                self.assertEqual(
                    version, shipped, "%s says %s, the tree ships %s" % (name, version, shipped)
                )
        # The security policy names the release that gets fixes, so a stale
        # floor cannot promise support for a snapshot nobody will patch.
        current = re.search(r"currently `v(\d+\.\d+\.\d+)`", _read("SECURITY.md"))
        self.assertIsNotNone(current, "SECURITY.md does not name the supported release")
        self.assertEqual(current.group(1), shipped)

    def test_the_history_starts_with_the_current_version(self):
        shipped = _version("pyproject.toml", VERSION)
        rows = _rows()
        self.assertTrue(rows, "docs/RELEASES.md has no tag table")
        self.assertEqual(
            rows[0][0],
            "v" + shipped,
            "the first row is %s, the tree ships %s" % (rows[0][0], shipped),
        )

    def test_the_history_is_newest_first(self):
        keys = [_key(tag) for tag, _commit, _release in _rows()]
        self.assertEqual(
            keys, sorted(keys, reverse=True), "the tag table is not in descending order"
        )

    def test_every_row_names_the_release_it_points_at(self):
        for tag, commit, release in _rows():
            with self.subTest(tag=tag):
                self.assertRegex(commit, r"^[0-9a-f]{12}$")
                if release.startswith("none"):
                    self.assertIn("source-only tag", release)
                    continue
                self.assertTrue(
                    release.startswith("VANTA " + tag.lstrip("v")),
                    "%s points at %r, a row for another version" % (tag, release),
                )

    def test_each_version_has_one_tag_row(self):
        tags = [tag for tag, _commit, _release in _rows()]
        duplicates = sorted({tag for tag in tags if tags.count(tag) > 1})
        self.assertFalse(duplicates, "docs/RELEASES.md repeats %s" % ", ".join(duplicates))

    def test_the_readme_names_the_assets_the_release_publishes(self):
        line = re.search(r"^Release \[.*$", _read("README.md"), re.MULTILINE)
        self.assertIsNotNone(line, "README.md has no release line")
        text = line.group(0)
        for asset in ("VANTA.exe", "LICENSE", "SHA256SUMS.txt"):
            with self.subTest(asset=asset):
                self.assertIn("`%s`" % asset, text)
        # The release ships the one-file exe and the per-user installer, not a
        # zip that repeats the same bytes.
        self.assertNotIn("win64.zip", text)
        # The launcher travels inside the installer, never as a separate asset.
        self.assertNotIn("VANTA-Launcher.exe", text)
        # 0.5.80 started publishing the installer the README names.
        self.assertRegex(text, r"`VANTA-Setup-\d+\.\d+\.\d+\.exe`")
        # Every release line and release-notes section names the installer
        # for its own version, never the current one copied down the page.
        readme = _read("README.md")
        # Back-to-back release lines collapse into one rendered paragraph.
        lines = readme.splitlines()
        for index, row in enumerate(lines):
            if row.startswith("Release ["):
                version = re.match(r"Release \[(\d+\.\d+\.\d+)\]", row).group(1)
                with self.subTest(version=version, source="README.md paragraph"):
                    self.assertTrue(
                        index > 0 and lines[index - 1] == "",
                        "release %s has no blank line before it" % version,
                    )
        for row in re.findall(r"^Release \[.*$", readme, re.MULTILINE):
            version = re.match(r"Release \[(\d+\.\d+\.\d+)\]", row).group(1)
            for named in re.findall(r"VANTA-Setup-(\d+\.\d+\.\d+)\.exe", row):
                with self.subTest(version=version, named=named, source="README.md"):
                    self.assertEqual(named, version)
        heading = None
        for notes_line in _read("docs/RELEASE_NOTES.md").splitlines():
            found = re.match(r"^# VANTA (\d+\.\d+\.\d+)$", notes_line)
            if found:
                heading = found.group(1)
            elif heading and notes_line.startswith("- Assets:"):
                for named in re.findall(r"VANTA-Setup-(\d+\.\d+\.\d+)\.exe", notes_line):
                    with self.subTest(version=heading, named=named, source="docs/RELEASE_NOTES.md"):
                        self.assertEqual(named, heading)
        # The install steps point at the current release's installer.
        version = re.search(
            r'^__version__ = "(\d+\.\d+\.\d+)"', _read("vanta/__init__.py"), re.MULTILINE
        ).group(1)
        install = re.search(r"^## Install\n.*?(?=^## )", readme, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(install, "README.md has no Install section")
        self.assertIn("`VANTA-Setup-%s.exe`" % version, install.group(0))


if __name__ == "__main__":
    unittest.main()
