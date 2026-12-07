"""The public name is VANTA, never the old one.

The check is deliberately offline: the release fixture stands in for the
GitHub API, and the docs, README and i18n are read from this checkout.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD_BRAND = "wraith"


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _docs():
    yield "README.md", _read(os.path.join(ROOT, "README.md"))
    folder = os.path.join(ROOT, "docs")
    for base, _dirs, files in os.walk(folder):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(base, name)
            yield os.path.relpath(path, ROOT).replace(os.sep, "/"), _read(path)


class BrandTest(unittest.TestCase):
    def test_readme_and_docs_name_only_vanta(self):
        for name, text in _docs():
            with self.subTest(doc=name):
                self.assertNotIn(OLD_BRAND, text.lower(),
                                 "%s still names the old brand" % name)

    def test_i18n_names_only_vanta(self):
        text = _read(os.path.join(ROOT, "vanta", "ui", "i18n.py"))
        self.assertNotIn(OLD_BRAND, text.lower(),
                         "the translated UI still contains the old brand")

    def test_release_titles_name_only_vanta(self):
        path = os.path.join(ROOT, "tests", "fixtures", "releases.json")
        releases = json.loads(_read(path))["releases"]
        self.assertTrue(releases, "the release fixture is empty")
        for release in releases:
            with self.subTest(tag=release["tag"]):
                self.assertNotIn(OLD_BRAND, release["name"].lower(),
                                 "%s still names the old brand" % release["tag"])
                self.assertTrue(release["name"].startswith("VANTA "),
                                "%s does not use the VANTA prefix" % release["tag"])


if __name__ == "__main__":
    unittest.main()
