"""0.7.8: release notes reach the Updates page and the console as plain text.

GitHub release bodies are markdown. The Updates page printed them raw: `#
VANTA 0.7.7` as a heading line with the hash mark, `**Today line**` with
stars. `plain_notes` keeps the words and drops the marks:

* heading marks go, headings keep their words;
* bold stars, backticks and links leave only their sentence;
* bullets stay as `- `, rules and repeated blank lines disappear;
* CRLF folds to LF and anything that is not text returns '';
* the Updates page and `format_check` both pass their text through it,
  while the stored check keeps the raw body.
"""
import io
import os
import unittest

from vanta.core import updates
from vanta.core.updates import plain_notes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with io.open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


BODY = (
    "## VANTA 0.7.7 - today line\n"
    "\n"
    "**Today line**: the Home week brief now carries `today \u00b7 2W 1L`.\n"
    "\n"
    "---\n"
    "\n"
    "- **New module**: [session stats](https://example.com/x) in `vanta/core`.\n"
    "- *Honest empty*: a day without matches paints nothing.\n"
    "> quoted note\n"
    "\n"
    "\n"
    "### Tests\n"
    "See `tests/test_round197.py`.\n"
)


class PlainNotesTests(unittest.TestCase):
    def test_headings_keep_words_and_lose_the_marks(self):
        text = plain_notes(BODY)
        self.assertTrue(text.startswith("VANTA 0.7.7 - today line\n"))
        self.assertNotIn("#", text)
        self.assertIn("\nTests\n", text)

    def test_bold_code_and_links_leave_the_sentence(self):
        text = plain_notes(BODY)
        self.assertIn("Today line: the Home week brief now carries today \u00b7 2W 1L.", text)
        self.assertIn("New module: session stats in vanta/core.", text)
        self.assertIn("Honest empty: a day without matches paints nothing.", text)
        self.assertIn("See tests/test_round197.py.", text)
        for mark in ("**", "`", "](", "http", "__"):
            self.assertNotIn(mark, text)

    def test_bullets_survive_rules_and_blank_runs_go(self):
        text = plain_notes(BODY)
        self.assertIn("- New module: session stats in vanta/core.", text)
        self.assertIn("- Honest empty: a day without matches paints nothing.", text)
        self.assertIn("quoted note", text)
        self.assertNotIn("\n\n\n", text)
        self.assertNotIn("---", text)
        self.assertFalse(text.startswith("\n"))
        self.assertFalse(text.endswith("\n"))

    def test_crlf_folds_and_junk_returns_empty(self):
        self.assertEqual(plain_notes("a\r\n\r\nb\r\n"), "a\n\nb")
        self.assertEqual(plain_notes("## T\n- x\n"), "T\n- x")
        self.assertEqual(plain_notes("   \n\n---\n\n"), "")
        for junk in (None, 12, [], {}, object()):
            self.assertEqual(plain_notes(junk), "")
        # Running it twice changes nothing.
        once = plain_notes(BODY)
        self.assertEqual(plain_notes(once), once)

    def test_page_and_console_use_plain_notes_and_keep_raw_in_check(self):
        page = read("vanta", "ui", "pages", "updates.py")
        core = read("vanta", "core", "updates.py")
        self.assertIn("from ...core.updates import plain_notes", page)
        self.assertIn("text = plain_notes(text) or text", page)
        self.assertIn("plain_notes(check.changelog) or check.changelog", core)
        check = updates.UpdateCheck(
            current="0.7.7", version="0.7.8", available=True,
            published="2026-12-21T00:00:00Z",
            release_url="https://example.com", asset=None, changelog=BODY,
        )
        report = updates.format_check(check)
        self.assertNotIn("**", report)
        self.assertNotIn("##", report)
        self.assertIn("Today line:", report)
        self.assertEqual(check.changelog, BODY)
        self.assertIn('__version__ = "0.9.11"', read("vanta", "__init__.py"))
        self.assertEqual(read(".github", "version").strip(), "0.9.11")


if __name__ == "__main__":
    unittest.main()
