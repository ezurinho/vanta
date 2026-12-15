"""The version footer and the update check, without a network in the suite."""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from unittest import mock

from vanta.harness import (
    check_env,  # noqa: E402
    movement_chart,  # noqa: E402
    pyla_harness,  # noqa: E402
)


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

class VersionLineTest(unittest.TestCase):
    def test_the_chart_names_the_bundled_versions_and_changelog(self):
        html = movement_chart.render([("ball_free", 8, 1, 0)])
        self.assertIn('class="meta"', html)
        version = movement_chart.version_info()["version"]
        self.assertIn("vanta harness v" + version, html)
        self.assertIn("ball_hawk v2.33", html)
        self.assertIn("RELEASES.md", html)
        self.assertIn("releases", html)
        self.assertNotIn("goal", html.lower())

    def test_a_missing_version_file_leaves_the_chart_without_a_footer(self):
        html = movement_chart.render([("ball_free", 8, 1, 0)])
        self.assertEqual(movement_chart.version_info("/does/not/exist.json"), {})
        self.assertIn('class="row"', html)

    def test_the_bundled_version_matches_the_harness(self):
        info = movement_chart.version_info()
        self.assertEqual(info["version"], pyla_harness.VERSION)

class UpdateCheckTest(unittest.TestCase):
    def test_a_newer_release_is_named(self):
        seen = {}

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            return _Response({"tag_name": "v99.0.0"})

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_env.check_update(opener)
        self.assertEqual(code, 0)
        self.assertIn("latest v99.0.0 · update available", out.getvalue())
        self.assertIn("releases/latest", seen["url"])
        self.assertEqual(seen["timeout"], 8)

    def test_the_same_release_reads_up_to_date(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            check_env.check_update(lambda request, timeout: _Response(
                {"tag_name": "v" + pyla_harness.VERSION}))
        self.assertIn("up to date", out.getvalue())

    def test_offline_does_not_fail_or_pretend(self):
        def offline(request, timeout):
            raise OSError("no route")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_env.check_update(offline)
        self.assertEqual(code, 0)
        self.assertIn("update check: offline", out.getvalue())
        self.assertNotIn("update available", out.getvalue())

    def test_the_flag_runs_without_a_playstyle_and_never_installs(self):
        out = io.StringIO()
        with mock.patch.object(check_env, "fetch_latest", return_value=None), \
                contextlib.redirect_stdout(out):
            self.assertEqual(check_env.main(["--check-update"]), 0)
        text = out.getvalue()
        self.assertIn("vanta harness v", text)
        self.assertIn("changelog:", text)
        self.assertNotIn("install", text.lower())

if __name__ == "__main__":
    unittest.main()
