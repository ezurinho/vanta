"""The docs' numbers, checked against the truth the suite can compute.

`README.md` and `docs/*.md` state the test counts, the coverage percentage
and the CI floor. A number copied by hand is how 748 drifted from 741, 198
from 205 and 846 from 946, and how 924, 88%, 11,795 and 80% went stale
before them: this module derives the numbers instead — the loader counts
the tests, `quality.yml` states the floor, `coverage`'s parser counts the
statements — and fails on a doc that prints anything else.

The measured percentage needs a measured run: a workflow can run this module
once more after its `coverage run`, with `VANTA_MEASURED=1` and the data in
`.coverage`, and that step fails on a doc that prints another number. The
current headless workflow does not run coverage, so the coverage-floor and
measured checks skip. A plain `python -m unittest` run does the same (a
leftover data file from an old run is not evidence), and the rest still runs.
"""
import importlib.util
import io
import os
import re
import sys
import unittest

try:
    import tkinter  # noqa: F401
except ImportError:
    tkinter = None


from coverage import Coverage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = ("README.md", "docs/ARCHITECTURE.md", "docs/QUALITY.md",
        "docs/FEATURES.md")
WORKFLOW = ".github/workflows/quality.yml"

# `946 tests`, `946-test`: a whole-suite count, unless the line around it
# says "headless" (`the headless slice (748 tests)`), which is its slice.
TESTS = re.compile(r"(?<![\d,.])(\d[\d,]*)[- ]tests?\b")
# `headless slice is 745`, `headless slice is now 745`, `headless suite
# (745`, `headless 745`.
HEADLESS_AFTER = re.compile(
    r"headless\s+(?:(?:slice|suite)\s*)?(?:is\s+|of\s+)?(?:now\s+)?\(?(\d[\d,]*)")
# `748 headless`.
HEADLESS_BEFORE = re.compile(r"(\d[\d,]*) headless\b")
# `198 Tk-window checks`.
WINDOW = re.compile(r"(\d[\d,]*) Tk-window")
# `the coverage floor in CI is 83%`, when a workflow sets one.
FLOOR = re.compile(r"floor in CI is (\d+)\s?%")
# `14,336 statements`: a moveable count, allowed only when it is true.
STATEMENTS = re.compile(r"(\d[\d,]*) statements")
# `87% line coverage`, `... measured with coverage.py is 87%`, `the tree
# measures 87%`, `... tests, 87% coverage`, `... checks), 87%, ruff`.
MEASURED = (re.compile(r"(\d+)\s?% line coverage"),
            re.compile(r"measured with `coverage\.py` is (\d+)\s?%"),
            re.compile(r"tree measures (\d+)\s?%"),
            re.compile(r"(\d+)\s?% coverage"),
            re.compile(r"\), (\d+)\s?%, ruff"))


def _number(text):
    return int(text.replace(",", ""))


def _line(text, index):
    return text.count("\n", 0, index) + 1


def _counts():
    """The whole suite's, the headless slice's and the window modules' counts."""
    spec = importlib.util.spec_from_file_location(
        "headless_suite", os.path.join(ROOT, "scripts", "headless_suite.py"))
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    loader = unittest.defaultTestLoader
    # The window test modules skip themselves at import unless VANTA_TK=1.
    # Importing them only defines their tests; no window opens. Without this
    # the first SkipTest aborted the count, setUpClass turned it into a skip
    # and the whole docs check passed without checking anything — the counts
    # drifted by ninety-eight tests while CI stayed green.
    previous = os.environ.get("VANTA_TK")
    os.environ["VANTA_TK"] = "1"
    try:
        headless = loader.loadTestsFromNames(script.names()).countTestCases()
        window = loader.loadTestsFromNames(
            ["tests." + name for name in script.WINDOW_MODULES]).countTestCases()
    finally:
        if previous is None:
            os.environ.pop("VANTA_TK", None)
        else:
            os.environ["VANTA_TK"] = previous
        # Forget the window modules so a later import in the same process
        # sees the restored environment and skips again when it must.
        for name in script.WINDOW_MODULES:
            sys.modules.pop("tests." + name, None)
    return headless + window, headless, window


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


def _sources():
    """Every doc that states a number, and the workflow that enforces one."""
    for name in DOCS:
        yield name, _read(name)
    yield WORKFLOW, _read(WORKFLOW)


def _floor():
    """The CI floor, when the workflow enforces one.

    The headless workflow does not run the windowed coverage suite, so it has
    no coverage floor. The test is skipped instead of pretending a missing
    gate is a passing gate.
    """
    found = re.search(r"--fail-under=(\d+)", _read(WORKFLOW))
    return int(found.group(1)) if found else None


def _statements():
    """The statements `coverage report` counts over `vanta/`, with no run.

    `analysis2` is the parser the report itself uses: it drops the config's
    excluded lines, so the total is the 14,336 a `--source=vanta` report
    prints, not the raw parser's 14,371. `data_file=None` keeps the scan
    off disk: a `Coverage` with a file saves an empty data at exit over
    the measured run that the CI step reads.
    """
    coverage = Coverage(source=["vanta"], data_file=None)
    total = 0
    for base, _dirs, files in os.walk(os.path.join(ROOT, "vanta")):
        for name in files:
            if not name.endswith(".py"):
                continue
            analysis = coverage.analysis2(os.path.join(base, name))
            total += len(analysis[1])
    return total


def _measured():
    """The measured coverage percentage, from the CI's `coverage run` data."""
    coverage = Coverage(data_file=os.path.join(ROOT, ".coverage"))
    coverage.load()
    return int(coverage.report(file=io.StringIO()))


@unittest.skipUnless(
    sys.platform.startswith("win"),
    "the documented counts are the Windows full-suite counts; "
    "another platform loads a different slice")
class DocsNumbersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if tkinter is None:
            raise unittest.SkipTest("the counts need the Tk modules; Windows checks them")
        cls.total, cls.headless, cls.window = _counts()

    def test_the_docs_count_the_tests_the_suite_runs(self):
        for name, text in _sources():
            for found in TESTS.finditer(text):
                # `(13 tests)` is the count of the one file named before it,
                # never the whole suite or the headless slice.
                if found.start() > 0 and text[found.start() - 1] == "(":
                    continue
                # The phrase introduces the count before it: "the headless
                # slice (748 tests)". A "headless" after the number belongs
                # to the next sentence, not to this count.
                context = text[max(0, found.start() - 45):found.start()]
                with self.subTest(doc=name, line=_line(text, found.start())):
                    if "headless" in context:
                        self.assertEqual(
                            _number(found.group(1)), self.headless,
                            "%s says %r, which is the headless slice"
                            % (name, found.group(0)))
                    else:
                        self.assertEqual(
                            _number(found.group(1)), self.total,
                            "%s says %r, which is the whole suite"
                            % (name, found.group(0)))
            for pattern in (HEADLESS_AFTER, HEADLESS_BEFORE):
                for found in pattern.finditer(text):
                    with self.subTest(doc=name, line=_line(text, found.start())):
                        self.assertEqual(
                            _number(found.group(1)), self.headless,
                            "%s says %r, which is the headless slice"
                            % (name, found.group(0)))
            for found in WINDOW.finditer(text):
                with self.subTest(doc=name, line=_line(text, found.start())):
                    self.assertEqual(
                        _number(found.group(1)), self.window,
                        "%s says %r, which is the window modules"
                        % (name, found.group(0)))

    def test_the_docs_state_the_ci_floor_the_workflow_enforces(self):
        floor = _floor()
        if floor is None:
            self.skipTest("the headless workflow does not set a coverage floor")
        for name, text in _sources():
            for found in FLOOR.finditer(text):
                with self.subTest(doc=name, line=_line(text, found.start())):
                    self.assertEqual(
                        int(found.group(1)), floor,
                        "%s says %r, but quality.yml fails under %d%%"
                        % (name, found.group(0), floor))

    def test_the_docs_print_no_stale_statement_count(self):
        statements = _statements()
        for name, text in _sources():
            for found in STATEMENTS.finditer(text):
                with self.subTest(doc=name, line=_line(text, found.start())):
                    self.assertEqual(
                        _number(found.group(1)), statements,
                        "%s says %r, but `vanta/` has %d"
                        % (name, found.group(0), statements))

    def test_the_docs_state_the_measured_coverage(self):
        if os.environ.get("VANTA_MEASURED") != "1":
            self.skipTest("the measured check runs in the CI step after "
                          "`coverage run --source=vanta`, with "
                          "VANTA_MEASURED=1")
        if not os.path.isfile(os.path.join(ROOT, ".coverage")):
            self.fail("VANTA_MEASURED is set but there is no .coverage data")
        measured = _measured()
        for name, text in _sources():
            for pattern in MEASURED:
                for found in pattern.finditer(text):
                    with self.subTest(doc=name, line=_line(text, found.start())):
                        self.assertEqual(
                            int(found.group(1)), measured,
                            "%s says %r, but the run measured %d%% (measure "
                            "with `python -m coverage run --source=vanta -m "
                            "unittest discover -s tests`)"
                            % (name, found.group(0), measured))


if __name__ == "__main__":
    unittest.main()
