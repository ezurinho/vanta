"""0.7.9: filter the Logs console and keep every saved log file.

The Logs page holds one session of the engine's own words, up to a couple of
thousand lines. These tests hold the new filter and the saved-name fix:

* `filter_text` keeps every line that contains all the words typed, in any
  order and ignoring case; lines are 1-based like Tk counts them;
* `hidden` names the runs of lines the view collapses (leading, middle and
  trailing), and a blank query is not a filter;
* `filter_count` reports the lines kept, every line when no filter runs;
* the Logs page applies the filter by tagging rows `hidden` with `elide` and
  never rewrites the console text, so copy and save still write every line;
* the page's count reads `N of M lines` or `no lines match`, and clearing puts
  the field back and returns the view to the tail;
* `_log_text` re-applies an active filter as the engine writes, and Clear
  resets the filter with the console;
* `unique_log_name` keeps a saved log from overwriting another saved inside
  the same second: `console-<stamp>.txt`, then `-2`, then `-3`;
* the copy exists in Spanish, English and Portuguese.
"""
import io
import os
import tempfile
import types
import unittest
from unittest import mock

from vanta.core.logview import filter_count, filter_terms, filter_text, unique_log_name
from vanta.ui.i18n import LANGUAGES, tr
from vanta.ui.pages.logs import LogsPage
from vanta.ui.ui_app_lifecycle import LifecycleMixin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with io.open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


CONSOLE = (
    "10:00:01  session started\n"
    "10:00:05  match won\n"
    "10:00:06  error: timeout\n"
    "10:00:07  match won\n"
)


class FilterTextTests(unittest.TestCase):
    def test_every_word_must_appear_in_any_order_and_any_case(self):
        result = filter_text(CONSOLE, "  WON   match ")
        self.assertTrue(result["active"])
        self.assertEqual(result["lines"], [2, 4])
        self.assertEqual(result["total"], 4)
        self.assertEqual(filter_count(result), 2)
        # One word narrows to the error line; no match is an empty list.
        self.assertEqual(filter_text(CONSOLE, "error")["lines"], [3])
        self.assertEqual(filter_text(CONSOLE, "error match")["lines"], [])

    def test_hidden_runs_cover_leading_middle_and_trailing_lines(self):
        result = filter_text(CONSOLE, "match")
        self.assertEqual(result["lines"], [2, 4])
        self.assertEqual(result["hidden"], [(1, 1), (3, 3)])
        none = filter_text(CONSOLE, "zzz")
        self.assertEqual(none["lines"], [])
        self.assertEqual(none["hidden"], [(1, 4)])
        first = filter_text(CONSOLE, "session")
        self.assertEqual(first["lines"], [1])
        self.assertEqual(first["hidden"], [(2, 4)])
        last = filter_text(CONSOLE, "timeout")["hidden"]
        self.assertEqual(last, [(1, 2), (4, 4)])

    def test_a_blank_query_is_not_a_filter(self):
        for query in ("", "   ", "\t\n", None, 12, ["match"]):
            self.assertEqual(filter_terms(query), [])
            result = filter_text(CONSOLE, query)
            self.assertFalse(result["active"], repr(query))
            self.assertEqual(result["lines"], [])
            self.assertEqual(result["hidden"], [])
            self.assertEqual(result["total"], 4)
            self.assertEqual(filter_count(result), 4)

    def test_empty_and_damaged_text_has_no_lines(self):
        for text in ("", None, 7, []):
            result = filter_text(text, "match")
            self.assertEqual(result["total"], 0)
            self.assertEqual(result["lines"], [])
            self.assertEqual(result["hidden"], [])
        self.assertEqual(filter_text(None, "")["hidden"], [])
        self.assertEqual(filter_count(None), 0)
        self.assertEqual(filter_count({}), 0)

    def test_repeated_words_do_not_double_count_and_unicode_folds(self):
        result = filter_text("a ERROR b\nok\n", "error error")
        self.assertEqual(result["lines"], [1])
        self.assertEqual(result["hidden"], [(2, 2)])
        self.assertEqual(filter_text("Aviso: CANCI\u00d3N\nnada\n", "canci\u00f3n")["lines"], [1])
        self.assertEqual(filter_text("one\ntwo\n", "  \n ")["active"], False)


class _FakeText:
    def __init__(self, value=""):
        self.value = value
        self.tags = {}
        self.seen = []
        self.moves = []
        self.inserted = []

    def get(self, _start, _end):
        return self.value

    def tag_remove(self, tag, _start, _end):
        self.tags.pop(tag, None)

    def tag_add(self, tag, start, end):
        self.tags.setdefault(tag, []).append((start, end))

    def see(self, index):
        self.seen.append(index)

    def yview_moveto(self, fraction):
        self.moves.append(fraction)

    def yview(self):
        return (0.0, 1.0)

    def configure(self, **_kw):
        pass

    def insert(self, _index, text, _level=None):
        self.value += text
        self.inserted.append(text)

    def delete(self, _start, _end):
        self.value = ""

    def index(self, _spec):
        return "%d.0" % (self.value.count("\n") + 1)


class _FakeVar:
    def __init__(self, value=""):
        self.value = value
        self.set_calls = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        self.set_calls.append(value)


class _FakeLabel:
    def __init__(self):
        self.text = ""
        self.fg = ""

    def configure(self, **kw):
        self.text = kw.get("text", self.text)
        self.fg = kw.get("fg", self.fg)


class _FakeRail:
    def __init__(self):
        self.calls = []

    def set(self, *args):
        self.calls.append(args)


class _FakeEntry:
    def __init__(self):
        self.focused = 0

    def focus_set(self):
        self.focused += 1


def _page(text, query=""):
    page = types.SimpleNamespace(
        text=text, _filter_active=False, filter_var=_FakeVar(query),
        filter_count=_FakeLabel(), rail=_FakeRail(), filter_entry=_FakeEntry(),
        app=types.SimpleNamespace(t=lambda key, **fmt: tr("en", key, **fmt)),
    )
    page.apply_filter = lambda event=None: LogsPage.apply_filter(page, event)
    page.clear_filter = lambda event=None: LogsPage.clear_filter(page, event)
    return page


class LogsPageFilterTests(unittest.TestCase):
    def test_apply_filter_collapses_non_matching_rows_and_counts(self):
        text = _FakeText(CONSOLE)
        page = _page(text, "match won")
        result = page.apply_filter()
        self.assertEqual(result["lines"], [2, 4])
        self.assertEqual(text.tags["hidden"], [("1.0", "2.0"), ("3.0", "4.0")])
        self.assertEqual(page.filter_count.text, "2 of 4 lines")
        self.assertEqual(page.filter_count.fg, "#C0C6CC")
        self.assertEqual(text.seen, ["2.0"])
        self.assertTrue(page._filter_active)
        self.assertEqual(text.value, CONSOLE, "the filter must not rewrite the console")
        self.assertEqual(page.rail.calls[-1], (0.0, 1.0))

    def test_no_matches_is_said_in_bad_colour_and_hides_every_line(self):
        text = _FakeText(CONSOLE)
        page = _page(text, "zzz")
        page.apply_filter()
        self.assertEqual(text.tags["hidden"], [("1.0", "5.0")])
        self.assertEqual(page.filter_count.text, "no lines match")
        self.assertEqual(page.filter_count.fg, "#FF6262")
        self.assertEqual(text.seen, [])

    def test_blank_query_restores_every_line_and_returns_to_the_tail(self):
        text = _FakeText(CONSOLE)
        page = _page(text, "")
        page.apply_filter()
        self.assertNotIn("hidden", text.tags)
        self.assertEqual(page.filter_count.text, "")
        self.assertEqual(text.moves, [1.0])
        self.assertFalse(page._filter_active)

    def test_clear_filter_empties_the_field_and_keeps_focus(self):
        text = _FakeText(CONSOLE)
        page = _page(text, "error")
        page.apply_filter()
        self.assertEqual(page.filter_count.text, "1 of 4 lines")
        page.clear_filter()
        self.assertEqual(page.filter_var.get(), "")
        self.assertEqual(page.filter_count.text, "")
        self.assertNotIn("hidden", text.tags)
        self.assertEqual(page.filter_entry.focused, 1)

    def test_clear_filter_with_an_empty_field_changes_nothing(self):
        text = _FakeText(CONSOLE)
        page = _page(text, "")
        page.clear_filter()
        self.assertEqual(page.filter_var.set_calls, [])
        self.assertEqual(page.filter_entry.focused, 1)

    def test_the_page_uses_the_helper_and_elides_hidden_rows(self):
        source = read("vanta", "ui", "pages", "logs.py")
        self.assertIn("from ...core.logview import filter_text", source)
        self.assertIn('tag_configure("hidden", elide=True)', source)
        self.assertIn("self.filter_var.get()", source)
        self.assertIn('app.t("logs.filter.count"', source)
        self.assertIn('app.t("logs.filter.none"', source)
        self.assertIn('app.t("logs.filter.label"', source)
        self.assertIn('app.t("logs.filter.clear"', source)
        self.assertIn("def apply_filter", source)
        self.assertIn("def clear_filter", source)
        self.assertIn("def reset_filter", source)


class LifecycleFilterTests(unittest.TestCase):
    def _app(self, text="", query="error"):
        widget = _FakeText(text)
        page = _page(widget, query)
        page.hide_empty = lambda: None
        page.follows = lambda: True
        page.placeholder = lambda: None
        page.reset_calls = []
        page.reset_filter = lambda: page.reset_calls.append(True)
        app = types.SimpleNamespace(pages={"logs": page},
                                    logged=[], cleared=False)
        app._log = lambda key, level="txt", **fmt: app.logged.append((key, level, fmt))
        return app, page, widget

    def test_log_text_reapplies_an_active_filter(self):
        app, page, widget = self._app("", "error")
        calls = []
        page.apply_filter = lambda event=None: calls.append(True)
        LifecycleMixin._log_text(app, "match won", "ok")
        self.assertEqual(calls, [True])
        self.assertIn("match won", widget.value)
        self.assertTrue(widget.value.endswith("\n"))

    def test_log_text_leaves_the_view_alone_without_a_filter(self):
        app, page, widget = self._app("", "  ")
        calls = []
        page.apply_filter = lambda event=None: calls.append(True)
        LifecycleMixin._log_text(app, "match won", "ok")
        self.assertEqual(calls, [])

    def test_clear_log_resets_the_filter_with_the_console(self):
        app, page, widget = self._app("one line\n", "one")
        LifecycleMixin.clear_log(app)
        self.assertEqual(widget.value, "")
        self.assertEqual(page.reset_calls, [True])

    def test_source_wires_the_filter_and_the_unique_name(self):
        source = read("vanta", "ui", "ui_app_lifecycle.py")
        self.assertIn("from ..core.logview import unique_log_name", source)
        self.assertIn("page.apply_filter()", source)
        self.assertIn("page.reset_filter()", source)
        self.assertIn("unique_log_name(", source)


class _Text:
    def __init__(self, value):
        self.value = value

    def get(self, _start, _end):
        return self.value


class SaveLogNameTests(unittest.TestCase):
    def _app(self, text):
        logs = types.SimpleNamespace(text=_Text(text))
        app = types.SimpleNamespace(pages={"logs": logs}, logged=[])
        app._log = lambda key, level="txt", **fmt: app.logged.append((key, level, fmt))
        return app

    def test_two_saves_in_the_same_second_keep_two_files(self):
        app = self._app("10:00:01  session started\n")
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch("vanta.ui.ui_app_lifecycle.logs_dir", return_value=folder), \
                    mock.patch("vanta.ui.ui_app_lifecycle.time.strftime",
                               return_value="20261222-120000"):
                LifecycleMixin.save_log(app)
                LifecycleMixin.save_log(app)
                LifecycleMixin.save_log(app)
                names = sorted(os.listdir(folder))
                self.assertEqual(names, [
                    "console-20261222-120000-2.txt",
                    "console-20261222-120000-3.txt",
                    "console-20261222-120000.txt",
                ])
                for name in names:
                    with io.open(os.path.join(folder, name), encoding="utf-8") as handle:
                        self.assertEqual(handle.read(), "10:00:01  session started\n")
            self.assertEqual([row[2]["name"] for row in app.logged], [
                "console-20261222-120000.txt",
                "console-20261222-120000-2.txt",
                "console-20261222-120000-3.txt",
            ])

    def test_unique_log_name_counts_up_from_two(self):
        self.assertEqual(unique_log_name("S", lambda name: False), "console-S.txt")
        taken = {"console-S.txt"}
        self.assertEqual(unique_log_name("S", lambda name: name in taken), "console-S-2.txt")
        taken.add("console-S-2.txt")
        self.assertEqual(unique_log_name("S", lambda name: name in taken), "console-S-3.txt")
        self.assertEqual(unique_log_name("S", None), "console-S.txt")


class CopyTests(unittest.TestCase):
    def test_the_filter_copy_exists_in_every_language(self):
        self.assertEqual(tr("en", "logs.filter.label"), "filter")
        self.assertEqual(tr("en", "logs.filter.clear"), "clear")
        self.assertEqual(tr("en", "logs.filter.none"), "no lines match")
        self.assertEqual(tr("en", "logs.filter.count", matched=2, total=4),
                         "2 of 4 lines")
        for code in LANGUAGES:
            for key in ("logs.filter.label", "logs.filter.clear", "logs.filter.none"):
                text = tr(code, key)
                self.assertTrue(text and text != key, (code, key))
            line = tr(code, "logs.filter.count", matched=2, total=4)
            self.assertIn("2", line, code)
            self.assertIn("4", line, code)
            self.assertNotIn("{", line, code)


if __name__ == "__main__":
    unittest.main()
