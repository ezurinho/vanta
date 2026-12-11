"""The playstyle index and the files it names must agree."""
import json
import pathlib
import re
import unittest

FOLDER = pathlib.Path(__file__).resolve().parents[1] / "playstyles"
INDEX_FILE = FOLDER / "index.json"


def _header(path):
    with path.open(encoding="utf-8") as handle:
        return json.loads(handle.readline())


def _version(meta):
    """The version the file declares, or the one its name carries."""
    raw = str(meta.get("version") or "")
    if raw:
        match = re.match(r"\s*(\d+(?:\.\d+)*)", raw)
    else:
        match = re.search(r"\bv(\d+(?:\.\d+)*)\b", str(meta.get("name") or ""))
    return match.group(1) if match else ""


class PlaystyleIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
        cls.rows = cls.index["playstyles"]

    def test_the_index_names_every_file_once(self):
        files = [row["file"] for row in self.rows]
        self.assertEqual(len(files), len(set(files)))
        on_disk = sorted(path.name for path in FOLDER.glob("*.pyla"))
        self.assertEqual(sorted(files), on_disk)

    def test_each_row_matches_its_file(self):
        for row in self.rows:
            path = FOLDER / row["file"]
            self.assertTrue(path.is_file(), row["file"])
            meta = _header(path)
            self.assertEqual(row["name"], meta.get("name"), row["file"])
            self.assertEqual(row["version"], _version(meta), row["file"])

    def test_names_are_unique_and_described(self):
        names = [row["name"] for row in self.rows]
        self.assertEqual(len(names), len(set(names)))
        for row in self.rows:
            self.assertTrue(row["summary"].strip(), row["file"])
            self.assertTrue(row["mode"].strip(), row["file"])

    def test_one_active_and_it_is_universal(self):
        active = [row["file"] for row in self.rows if row["active"]]
        self.assertEqual(active, ["universal.pyla"])
        self.assertEqual(self.index["active"], "universal.pyla")

    def test_the_app_reads_the_same_names(self):
        from vanta.core.sandbox import read_meta

        for row in self.rows:
            meta, _code = read_meta(str(FOLDER / row["file"]))
            self.assertEqual(meta.get("name"), row["name"], row["file"])


if __name__ == "__main__":
    unittest.main()
