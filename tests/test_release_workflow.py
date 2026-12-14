"""The release e2e must bound the published exe and quote its report path.

`Start-Process -Wait` waits for the process and every output handle it
inherited; a background child can keep the step alive past the job timeout.
The workflow uses `WaitForExit(ms)` instead. The argument list is one string
with `--out=...`, because PowerShell does not quote array elements that hold
a space.
"""
from __future__ import annotations

import os
import unittest

try:
    import yaml
except ImportError:  # pragma: no cover - CI installs the test extras
    yaml = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "release-e2e.yml")


@unittest.skipUnless(yaml is not None, "PyYAML is not installed")
class ReleaseWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(WORKFLOW, encoding="utf-8") as handle:
            cls.workflow = yaml.safe_load(handle)
        cls.runs = [
            step.get("run", "")
            for job in cls.workflow["jobs"].values()
            for step in job.get("steps", [])
        ]

    def test_every_run_step_is_a_string(self):
        self.assertTrue(self.runs)
        self.assertTrue(all(isinstance(run, str) for run in self.runs))

    def _command(self, marker: str) -> str:
        text = next(run for run in self.runs if marker in run)
        # A comment that names the flag is not the flag.
        return "\n".join(
            line for line in text.splitlines()
            if not line.strip().startswith("#")
        )

    def test_the_selftest_is_bounded_and_not_started_with_wait(self):
        selftest = self._command("--selftest")
        self.assertNotIn(" -Wait", selftest)
        self.assertIn("WaitForExit(180000)", selftest)
        self.assertIn("Stop-Process", selftest)
        self.assertIn("--out=$report", selftest)

    def test_the_version_command_is_bounded(self):
        version = self._command("--version")
        self.assertNotIn(" -Wait", version)
        self.assertIn("WaitForExit(30000)", version)

    def test_every_job_has_a_timeout(self):
        for name, job in self.workflow["jobs"].items():
            self.assertTrue(job.get("timeout-minutes"), name)


if __name__ == "__main__":
    unittest.main()
