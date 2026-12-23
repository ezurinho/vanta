"""0.9.13: roster search on the Brawlers page and `vanta plan --push-all`.

* The Brawlers page has a search field on its header line. It matches a
  name, an id or a role, ignores case, accents and punctuation, and says
  how many brawlers match.
* `vanta plan --push-all` fills the farm plan from the last grid read, the
  same way the push all button does.
"""
from __future__ import annotations

import contextlib
import gc
import io
import json
import os
import tempfile
import unittest
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # headless text-only Python
    tk = None

from vanta.core import plan_cli
from vanta.core.brawlers import ROSTER, resolve, search_roster
from vanta.core.resources import load_settings


class SearchRosterTest(unittest.TestCase):
    def test_empty_query_returns_every_brawler_in_order(self):
        self.assertEqual(search_roster(ROSTER, ""), list(ROSTER))
        self.assertEqual(search_roster(ROSTER, None), list(ROSTER))
        self.assertEqual(search_roster(ROSTER, "   "), list(ROSTER))

    def test_name_id_and_role_match(self):
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "bull")],
                         ["bull"])
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "8-bit")],
                         ["8bit"])
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "mr p")],
                         ["mrp"])
        self.assertEqual(
            [unit.id for unit in search_roster(ROSTER, "el primo")],
            ["elprimo"])
        tanks = search_roster(ROSTER, "tank")
        self.assertEqual(len(tanks),
                         len([unit for unit in ROSTER if unit.role == "tank"]))
        self.assertTrue(all(unit.role == "tank" for unit in tanks))
        self.assertEqual(len(search_roster(ROSTER, "sniper")),
                         len([unit for unit in ROSTER
                              if unit.role == "sniper"]))

    def test_every_word_must_match(self):
        self.assertEqual(
            [unit.id for unit in search_roster(ROSTER, "bull tank")],
            ["bull"])
        self.assertEqual(search_roster(ROSTER, "bull sniper"), [])

    def test_case_accents_and_punctuation_are_ignored(self):
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "BULL")],
                         ["bull"])
        self.assertEqual(
            [unit.id for unit in search_roster(ROSTER, "él primo")],
            ["elprimo"])
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "8 bit")],
                         ["8bit"])
        self.assertEqual([unit.id for unit in search_roster(ROSTER, "mr.p")],
                         ["mrp"])

    def test_unknown_query_is_empty(self):
        self.assertEqual(search_roster(ROSTER, "zzz"), [])

    def test_resolve_still_reads_names_and_ids(self):
        self.assertEqual(resolve("8-Bit").id, "8bit")
        self.assertEqual(resolve("el_primo").id, "elprimo")
        self.assertIsNone(resolve("nobody"))


class PlanPushAllCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "settings.json")
        self.env = mock.patch.dict(os.environ, {"VANTA_CONFIG": self.config})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _stats(self, trophies):
        path = os.path.join(self.tmp.name, "farm-stats.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"brawler_trophies_map": trophies}, handle)
        return path

    def _run(self, argv, paths):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(plan_cli, "stats_paths", return_value=paths), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = plan_cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_push_all_fills_the_plan_from_the_last_stats(self):
        path = self._stats({"bull": 500, "piper": 200, "carl": 1000,
                            "shelly": 0, "nobody": 10})
        code, out, err = self._run(["--push-all"], [path])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(),
                         "farm plan: shelly 1000, piper 1000, bull 1000")
        self.assertEqual(load_settings()["farm_plan"], [
            {"brawler": "shelly", "target": 1000},
            {"brawler": "piper", "target": 1000},
            {"brawler": "bull", "target": 1000},
        ])

    def test_push_all_reports_the_brawlers_left_out(self):
        path = self._stats({unit.id: 100 for unit in ROSTER[:14]})
        code, out, err = self._run(["--push-all"], [path])
        self.assertEqual(code, 0, err)
        self.assertIn("2 known brawlers left out", out)
        self.assertEqual(len(load_settings()["farm_plan"]), 12)

    def test_push_all_without_trophies_keeps_the_plan(self):
        self.assertEqual(self._run(["--set", "bull=500"], [])[0], 0)
        code, out, err = self._run(["--push-all"], [])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("no trophies read yet", err)
        self.assertEqual(load_settings()["farm_plan"],
                         [{"brawler": "bull", "target": 500}])

    def test_push_all_when_every_brawler_is_done(self):
        path = self._stats({"bull": 1000, "piper": 1200})
        code, out, err = self._run(["--push-all"], [path])
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("every brawler is at 1000 or more", err)

    def test_push_all_is_one_choice(self):
        code, _out, err = self._run(["--push-all", "--clear"], [])
        self.assertEqual(code, 2)
        self.assertIn("choose one of", err)
        self.assertIn("--push-all", err)


class WindowTest(unittest.TestCase):
    def setUp(self):
        if tk is None:
            raise unittest.SkipTest("Tk is unavailable")
        self.addCleanup(gc.collect)
        try:
            probe = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk has no display") from exc
        probe.withdraw()
        probe.destroy()
        del probe
        gc.collect()
        from vanta.ui import app as ui
        self.ui = ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def _app(self, language="en"):
        app = self.ui.App("bounty", persist=False, hidden=True,
                          language=language)
        self.addCleanup(app.destroy)
        return app

    def _page(self, app):
        app.show_page("brawlers")
        app.update()
        return app.pages["brawlers"]

    def _gridded(self, page):
        return [card.brawler.id for card in page.cards
                if card.winfo_manager() == "grid"]

    def test_search_filters_the_roster_and_clears(self):
        app = self._app()
        page = self._page(app)
        page.search_var.set("bull")
        page._search_changed()
        app.update()
        self.assertEqual([card.brawler.id for card in page._visible_cards()],
                         ["bull"])
        self.assertEqual(page.search_count.cget("text"), "1 of 109")
        self.assertEqual(self._gridded(page), ["bull"])
        region = [int(part) for part in
                  str(page.roster_view.cget("scrollregion")).split()]
        self.assertLessEqual(region[3], 124)
        page.search_var.set("zzz")
        page._search_changed()
        app.update()
        self.assertEqual(page._visible_cards(), [])
        self.assertEqual(page.search_count.cget("text"), "no brawler matches")
        self.assertTrue(page.empty.winfo_ismapped())
        self.assertIn("try another name", page.empty.cget("text"))
        self.assertEqual(self._gridded(page), [])
        self.assertEqual(page._clear_search(), "break")
        app.update()
        self.assertEqual(len(page._visible_cards()), len(ROSTER))
        self.assertEqual(page.search_count.cget("text"), "")
        self.assertFalse(page.empty.winfo_ismapped())
        self.assertEqual(len(self._gridded(page)), len(ROSTER))
        region = [int(part) for part in
                  str(page.roster_view.cget("scrollregion")).split()]
        self.assertGreaterEqual(region[3], 1000)

    def test_search_matches_role_and_keeps_ranked_order(self):
        app = self._app()
        page = self._page(app)
        page.search_var.set("tank")
        page._search_changed()
        app.update()
        tanks = [unit.id for unit in ROSTER if unit.role == "tank"]
        visible = [card.brawler.id for card in page._visible_cards()]
        self.assertEqual(sorted(visible), sorted(tanks))
        ranked = [brawler.id for _match, _score, brawler in
                  app.picker.ranked(app.mode_id, app.learning)]
        self.assertEqual(visible, [name for name in ranked if name in tanks])
        self.assertEqual(self._gridded(page), visible)
        self.assertEqual(page.search_count.cget("text"),
                         "%d of %d" % (len(tanks), len(ROSTER)))

    def test_search_survives_a_mode_change(self):
        app = self._app()
        page = self._page(app)
        page.search_var.set("bull")
        page._search_changed()
        app.update()
        app.set_mode("gem_grab")
        app.update()
        page.refresh()
        app.update()
        self.assertEqual([card.brawler.id for card in page._visible_cards()],
                         ["bull"])
        self.assertEqual(self._gridded(page), ["bull"])
        self.assertEqual(page.search_count.cget("text"), "1 of 109")

    def test_search_escape_clears_the_field(self):
        app = self._app()
        page = self._page(app)
        page.search_var.set("bull")
        page._search_changed()
        app.update()
        self.assertEqual(page._clear_search(), "break")
        self.assertEqual(page.search_var.get(), "")
        self.assertEqual(page.query, "")
        self.assertEqual(len(self._gridded(page)), len(ROSTER))

    def test_search_labels_in_spanish(self):
        app = self._app(language="es")
        page = self._page(app)
        page.search_var.set("bull")
        page._search_changed()
        app.update()
        self.assertEqual(page.search_count.cget("text"), "1 de 109")
        page.search_var.set("zzz")
        page._search_changed()
        app.update()
        self.assertEqual(page.search_count.cget("text"),
                         "ningún brawler coincide")
        self.assertIn("prueba otro nombre", page.empty.cget("text"))

    def test_search_keeps_the_grid_and_header_at_the_floor(self):
        root = tk.Tk()
        root.withdraw()
        old = float(root.tk.call("tk", "scaling"))
        self.addCleanup(root.destroy)
        self.addCleanup(root.tk.call, "tk", "scaling", old)
        root.tk.call("tk", "scaling", 1.333)
        app = self._app()
        app.minsize(1, 1)
        app.overrideredirect(True)
        app.attributes("-alpha", 0.0)
        app.geometry("1120x700+-16000+-16000")
        app.deiconify()
        app.update()
        page = self._page(app)
        for _ in range(6):
            app.update_idletasks()
            app.update()
        self.assertTrue(page.search_entry.winfo_ismapped())
        self.assertTrue(page.search_clear.winfo_ismapped())
        self.assertLessEqual(page.header.right.winfo_height(),
                             page.header.winfo_height())
        self.assertGreaterEqual(page.roster_view.winfo_height(), 298)
        card = page.cards[24]
        self.assertLessEqual(card.winfo_y() + card.winfo_height(),
                             page.roster_view.winfo_height() + 1)
        self.assertEqual(page.header.winfo_x(), page.hero.winfo_x())
        self.assertEqual(page.header.winfo_width(), page.hero.winfo_width())


if __name__ == "__main__":
    unittest.main()
