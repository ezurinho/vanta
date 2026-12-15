"""A non-object det field is malformed input, not a traceback."""

import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest

from vanta.harness import replay_logs  # noqa: E402


class DetShapeTest(unittest.TestCase):
    def test_every_non_object_det_field_is_malformed_not_a_crash(self):
        for value in (["not an object"], 0, "", False, True):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "bad-det.jsonl.gz")
                with gzip.open(path, "wt", encoding="utf-8") as handle:
                    handle.write(json.dumps({"det": value, "state": "match"}) + "\n")
                out = io.StringIO()
                err = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = replay_logs.main(["vanta.harness.replay_logs", "--list", path])
                self.assertEqual(code, 1)
                self.assertIn("malformed", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())

if __name__ == "__main__":
    unittest.main()
