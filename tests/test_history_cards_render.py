"""Render the card labels without a display.

The test host has no tkinter. Fake modules and fake labels still run the real
set_rows methods, so a missing best brawler or best weekday fails the test.
"""
from __future__ import annotations

import importlib
import sys
import types
import unittest


class FakeApp:
    def t(self, key, **values):
        text = {
            "history.brawlers.sub": "win rate · last 7 days",
            "history.brawlers.best": "best {brawler} {rate}%",
            "history.weekday.sub": "net per match · farm ledger · 28 days",
            "history.weekday.best": "best {day} {net}",
            "history.weekday.worst": "worst {day} {net}",
        }[key]
        return text.format(**values)


class FakeLabel:
    def __init__(self):
        self.text = ""

    def config(self, **values):
        self.text = values.get("text", self.text)


class FakeChart:
    def __init__(self):
        self.rows = None

    def set_rows(self, rows):
        self.rows = rows


class FakeTk(types.ModuleType):
    pass


_SAVED = {}


def _stub_ui():
    # Bypass the real ui package initializers: they load every Tk page.
    import os
    root = os.path.join(os.path.dirname(__file__), "..", "vanta", "ui")
    keys = [
        "tkinter", "vanta.ui", "vanta.ui.pages", "vanta.ui.pages.history_cards",
        "vanta.ui.theme", "vanta.ui.ui_section", "vanta.ui.ui_session_history",
        "vanta.ui.ui_tokens", "vanta.ui.pages.history_charts",
    ]
    for key in keys:
        _SAVED[key] = sys.modules.get(key)
    ui = types.ModuleType("vanta.ui")
    ui.__path__ = [os.path.abspath(root)]
    sys.modules["vanta.ui"] = ui
    pages = types.ModuleType("vanta.ui.pages")
    pages.__path__ = [os.path.abspath(os.path.join(root, "pages"))]
    sys.modules["vanta.ui.pages"] = pages

    tk = FakeTk("tkinter")
    tk.Frame = object
    tk.Label = object
    sys.modules["tkinter"] = tk

    theme = types.ModuleType("vanta.ui.theme")
    theme.Panel = object
    theme.PAD_TIGHT = 0
    theme.SURFACE = theme.DIM = theme.MUTED = theme.ACCENT = ""
    theme.EYEBROW = theme.SMALL = ""
    theme.font = lambda *args, **kwargs: None
    sys.modules["vanta.ui.theme"] = theme

    section = types.ModuleType("vanta.ui.ui_section")
    section.card_title = lambda *args, **kwargs: None
    sys.modules["vanta.ui.ui_section"] = section

    session = types.ModuleType("vanta.ui.ui_session_history")
    session.lobby_alert_seconds = lambda *args, **kwargs: 0
    session.record_text = lambda *args, **kwargs: ""
    sys.modules["vanta.ui.ui_session_history"] = session

    tokens = types.ModuleType("vanta.ui.ui_tokens")
    tokens.fmt_duration = lambda *args, **kwargs: ""
    sys.modules["vanta.ui.ui_tokens"] = tokens

    charts = types.ModuleType("vanta.ui.pages.history_charts")
    charts.BrawlerWeekChart = FakeChart
    charts.HourWeekChart = FakeChart
    charts.TrophyHourHeatmap = FakeChart
    charts.TrophyWeekChart = FakeChart
    sys.modules["vanta.ui.pages.history_charts"] = charts


class HistoryCardRenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _stub_ui()
        # Load the core first: history imports history_week at its end.
        importlib.import_module("vanta.core.history")
        cls.cards = importlib.import_module("vanta.ui.pages.history_cards")

    @classmethod
    def tearDownClass(cls):
        for key, value in _SAVED.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value

    def _card(self, cls):
        card = cls.__new__(cls)
        card.app = FakeApp()
        card.chart = FakeChart()
        card.sub = FakeLabel()
        return card

    def test_brawler_card_shows_the_best_win_rate(self):
        card = self._card(self.cards.BrawlerWeekCard)
        card.set_rows([
            {"brawler": "shelly", "matches": 5, "wins": 4, "losses": 1, "rate": 0.8},
            {"brawler": "colt", "matches": 3, "wins": 2, "losses": 1, "rate": 2 / 3},
            {"brawler": "rookie", "matches": 2, "wins": 2, "losses": 0, "rate": 1.0},
        ])
        self.assertEqual(card.sub.text, "win rate · last 7 days · best shelly 80%")

    def test_weekday_card_shows_the_best_day(self):
        card = self._card(self.cards.TrophyWeekdayCard)
        card.set_rows([
            {"label": "mon", "trophies": 7, "net": 14, "matches": 4,
             "known": True},
            {"label": "tue", "trophies": 2, "net": 6, "matches": 3,
             "known": True},
        ])
        self.assertEqual(card.sub.text,
                         "net per match · farm ledger · 28 days · best mon +7 · worst tue +2")

    def test_weekday_card_does_not_repeat_one_day_as_best_and_worst(self):
        card = self._card(self.cards.TrophyWeekdayCard)
        card.set_rows([
            {"label": "mon", "trophies": 4, "net": 8, "matches": 4,
             "known": True},
        ])
        self.assertEqual(card.sub.text,
                         "net per match · farm ledger · 28 days · best mon +4")

    def test_weekday_card_hides_a_best_built_on_one_match(self):
        card = self._card(self.cards.TrophyWeekdayCard)
        card.set_rows([
            {"label": "mon", "trophies": 40, "net": 40, "matches": 1,
             "known": True},
        ])
        self.assertEqual(card.sub.text,
                         "net per match · farm ledger · 28 days")
