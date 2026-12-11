"""Run windowed tests and save coverage before Tk shuts down.

Tk can abort at interpreter shutdown with
``Tcl_AsyncDelete: async handler deleted by the wrong thread`` after every test
has passed. That abort loses coverage data. This runner saves the collected
data after every test and leaves with ``os._exit`` when it can, so the process
does not reach the broken Tk cleanup.
"""

from __future__ import annotations

import os
import sys
import unittest


def close_tk() -> None:
    """Destroy the live Tk root and drain its queued callbacks."""
    try:
        import tkinter

        root = tkinter._default_root
        if root is None:
            return
        try:
            for after_id in root.tk.call("after", "info"):
                root.after_cancel(after_id)
        except Exception:  # noqa: BLE001 - the root may already be gone
            pass
        try:
            root.update_idletasks()
            root.destroy()
        except Exception:  # noqa: BLE001 - a test may have destroyed it
            pass
    except Exception:  # noqa: BLE001 - no Tk in this process
        pass


def save_coverage() -> None:
    try:
        import coverage

        current = coverage.Coverage.current()
        if current is not None:
            current.save()
    except Exception:  # noqa: BLE001 - a missing collector must not hide test results
        pass


class SavingResult(unittest.TextTestResult):
    """Save coverage after each test, before Tk can abort the process."""

    def stopTest(self, test):  # noqa: N802 - unittest API
        super().stopTest(test)
        save_coverage()


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    names = sys.argv[1:]
    if not names:
        print("usage: windowed_suite.py module [...]", file=sys.stderr)
        return 2
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite(loader.loadTestsFromName(name) for name in names)
    runner = unittest.TextTestRunner(verbosity=1, resultclass=SavingResult)
    result = runner.run(suite)
    close_tk()
    save_coverage()
    try:
        import coverage

        current = coverage.Coverage.current()
        if current is not None:
            current.stop()
            current.save()
    except Exception:  # noqa: BLE001 - the per-test data is already on disk
        pass
    sys.stdout.flush()
    sys.stderr.flush()
    # Skip Tk's shutdown path, which is what aborts on this runner.
    os._exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    raise SystemExit(main())
