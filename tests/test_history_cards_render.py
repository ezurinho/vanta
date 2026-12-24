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
            "history.drawdown.title": "trophy drawdown",
            "history.drawdown.sub": "cumulative net · farm ledger · 28 days",
            "history.drawdown.none": "No trophy changes in the farm ledger.",
            "history.drawdown.peak": "peak {value}",
            "history.drawdown.max": "max {value}",
            "history.underwater.title": "trophy underwater",
            "history.underwater.sub": "recorded days below the peak \u00b7 28 days",
            "history.underwater.summary": "underwater {days}/{known} recorded \u00b7 longest {longest}d \u00b7 now {current}d",
            "history.underwater.none": "No recorded trophy days below the peak.",
            "history.recent.title": "recent form",
            "history.recent.sub": "last 10 decided · oldest to newest",
            "history.recent.none": "No decided matches yet.",
            "history.recent.score": "{wins}W · {losses}L · {rate}%",
            "history.recent.streak": "streak {streak}",
            "history.modes.title": "win rate by mode",
            "history.modes.sub": "decided matches \u00b7 last 7 days",
            "history.modes.best": "best {mode} {rate}% \u00b7 {matches} decided",
            "history.modes.count": "{modes} modes \u00b7 {matches} decided",
            "history.modes.none": "No decided matches in the last 7 days.",
            "history.modes.table": "table",
            "history.modes.hide": "hide",
            "history.modes.mode": "mode",
            "history.modes.matches": "matches",
            "history.modes.wins": "wins",
            "history.modes.rate": "rate",
            "history.trend.title": "win rate trend",
            "history.trend.none": "No decided matches in the last 14 days.",
            "history.trend.none_this": "no decided matches this week \u00b7 prior {last}%",
            "history.trend.single": "this week {this}% \u00b7 {matches} decided \u00b7 no prior sample",
            "history.trend.same": "same",
            "history.trend.points": "{value} pts",
            "history.trend.compare": "this week {this}% \u00b7 prior {last}% \u00b7 {change}",
            "history.trend.day": "day",
            "history.weekday.worst": "worst {day} {net}",
            "history.trophy_brawlers.title": "trophies by brawler",
            "history.trophy_brawlers.sub": "net trophies · last 7 days",
            "history.trophy_brawlers.top": "top {brawler} {value}",
            "history.trophy_brawlers.none": "No trophy rows in the last 7 days.",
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
        self.data = None

    def set_rows(self, rows):
        self.rows = rows

    def set_data(self, data):
        self.data = data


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
    tokens.fmt_count = lambda *args, **kwargs: ""
    sys.modules["vanta.ui.ui_tokens"] = tokens

    charts = types.ModuleType("vanta.ui.pages.history_charts")
    charts.BrawlerWeekChart = FakeChart
    charts.RecentFormChart = FakeChart
    charts.HourWeekChart = FakeChart
    charts.TrophyDrawdownChart = FakeChart
    charts.TrophyHourHeatmap = FakeChart
    charts.TrophyUnderwaterChart = FakeChart
    charts.TrophyWeekChart = FakeChart
    charts.TrophyBrawlerChart = FakeChart
    charts.WinWeekdayChart = FakeChart
    charts.WinTrendChart = FakeChart
    charts.ModeWeekChart = FakeChart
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
        card._table_on = False
        return card

    def test_brawler_card_shows_the_best_win_rate(self):
        card = self._card(self.cards.BrawlerWeekCard)
        card.set_rows([
            {"brawler": "shelly", "matches": 5, "wins": 4, "losses": 1, "rate": 0.8},
            {"brawler": "colt", "matches": 3, "wins": 2, "losses": 1, "rate": 2 / 3},
            {"brawler": "rookie", "matches": 2, "wins": 2, "losses": 0, "rate": 1.0},
        ])
        self.assertEqual(card.sub.text, "win rate · last 7 days · best shelly 80%")

    def test_underwater_card_shows_the_runs_and_the_depth(self):
        card = self._card(self.cards.TrophyUnderwaterCard)
        card.set_rows({"points": [
            {"label": "01", "known": True, "drawdown": 0},
            {"label": "02", "known": True, "drawdown": -5},
            {"label": "03", "known": True, "drawdown": -15},
            {"label": "04", "known": False, "drawdown": None},
            {"label": "05", "known": True, "drawdown": -4},
            {"label": "06", "known": True, "drawdown": 0},
            {"label": "07", "known": True, "drawdown": -2},
        ]})
        self.assertEqual(card.sub.text,
                         "underwater 4/6 recorded \u00b7 longest 2d \u00b7 now 1d")

    def test_underwater_card_says_when_the_ledger_is_empty(self):
        card = self._card(self.cards.TrophyUnderwaterCard)
        card.set_rows({"points": []})
        self.assertEqual(card.sub.text,
                         "No recorded trophy days below the peak.")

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

    def test_trophy_brawler_card_shows_the_top_gainer(self):
        card = self._card(self.cards.TrophyBrawlerCard)
        card.set_rows([
            {"brawler": "bull", "name": "Bull", "trophies": 12, "matches": 4},
            {"brawler": "piper", "name": "Piper", "trophies": -8, "matches": 2},
        ])
        self.assertEqual(card.sub.text,
                         "net trophies · last 7 days · top Bull +12")

    def test_trophy_brawler_card_hides_a_top_built_on_losses(self):
        card = self._card(self.cards.TrophyBrawlerCard)
        card.set_rows([
            {"brawler": "piper", "name": "Piper", "trophies": -8, "matches": 2},
        ])
        self.assertEqual(card.sub.text, "net trophies · last 7 days")

    def test_drawdown_card_shows_max_and_current(self):
        card = self._card(self.cards.TrophyDrawdownCard)
        card.set_rows({
            "known_days": 4, "peak": 10, "max_drawdown": -12,
            "current_drawdown": -9, "points": [], "net": 1,
        })
        self.assertEqual(card.sub.text,
                         "cumulative net · farm ledger · 28 days · max -12 · now -9")

    def test_drawdown_card_says_when_the_ledger_is_empty(self):
        card = self._card(self.cards.TrophyDrawdownCard)
        card.set_rows({"known_days": 0, "points": []})
        self.assertEqual(card.sub.text, "No trophy changes in the farm ledger.")

    def test_recent_form_card_shows_the_rate_and_streak(self):
        card = self._card(self.cards.RecentFormCard)
        card.set_rows({
            "rows": [{"result": "win"}, {"result": "loss"}, {"result": "win"}],
            "wins": 2, "losses": 1, "matches": 3, "rate": 2 / 3,
            "streak": "W1",
        })
        self.assertEqual(card.sub.text,
                         "2W · 1L · 67% · streak W1")

    def test_recent_form_card_says_when_the_form_is_empty(self):
        card = self._card(self.cards.RecentFormCard)
        card.set_rows({"rows": [], "matches": 0, "rate": None})
        self.assertEqual(card.sub.text, "No decided matches yet.")

    def test_mode_card_names_the_best_mode_with_enough_matches(self):
        card = self._card(self.cards.ModeWeekCard)
        card._table_on = False
        card.set_rows([
            {"mode": "Brawl Ball", "matches": 3, "wins": 2, "losses": 1,
             "rate": 2 / 3},
            {"mode": "Gem Grab", "matches": 2, "wins": 1, "losses": 1,
             "rate": 0.5},
            {"mode": "Heist", "matches": 0, "wins": 0, "losses": 0,
             "rate": None},
        ])
        self.assertEqual(card.sub.text,
                         "best Brawl Ball 67% \u00b7 5 decided")

    def test_mode_card_counts_rows_when_no_mode_has_three_matches(self):
        card = self._card(self.cards.ModeWeekCard)
        card._table_on = False
        card.set_rows([
            {"mode": "Brawl Ball", "matches": 2, "wins": 2, "losses": 0,
             "rate": 1.0},
            {"mode": "Gem Grab", "matches": 1, "wins": 0, "losses": 1,
             "rate": 0.0},
        ])
        self.assertEqual(card.sub.text, "2 modes \u00b7 3 decided")

    def test_mode_card_says_when_the_week_has_no_decided_match(self):
        card = self._card(self.cards.ModeWeekCard)
        card._table_on = False
        card.set_rows([])
        self.assertEqual(card.sub.text,
                         "No decided matches in the last 7 days.")

    def test_trend_card_compares_the_two_weeks_in_words(self):
        card = self._card(self.cards.WinTrendCard)
        card.set_data({
            "rows": [], "known_days": 8, "days": 14,
            "this_week": {"matches": 5, "wins": 3, "losses": 2, "rate": 0.6},
            "last_week": {"matches": 4, "wins": 2, "losses": 2, "rate": 0.5},
            "rate_delta": 0.1, "matches_delta": 1,
        })
        self.assertEqual(card.sub.text,
                         "this week 60% \u00b7 prior 50% \u00b7 +10 pts")

    def test_trend_card_says_when_there_is_no_prior_sample(self):
        card = self._card(self.cards.WinTrendCard)
        card.set_data({
            "rows": [], "this_week": {"matches": 3, "rate": 2 / 3},
            "last_week": {"matches": 0, "rate": None},
            "rate_delta": None,
        })
        self.assertEqual(card.sub.text,
                         "this week 67% \u00b7 3 decided \u00b7 no prior sample")

    def test_trend_card_says_when_the_window_is_empty(self):
        card = self._card(self.cards.WinTrendCard)
        card.set_data({"rows": [], "this_week": {"matches": 0, "rate": None},
                       "last_week": {"matches": 0, "rate": None}})
        self.assertEqual(card.sub.text,
                         "No decided matches in the last 14 days.")

    def test_win_weekday_card_shows_the_best_day_and_rate(self):
        card = self._card(self.cards.WinWeekdayCard)
        card.set_rows([
            {"label": "Mon", "matches": 3, "wins": 2, "losses": 1, "rate": 2 / 3},
            {"label": "Tue", "matches": 2, "wins": 1, "losses": 1, "rate": 0.5},
            {"label": "Wed", "matches": 0, "wins": 0, "losses": 0, "rate": None},
        ])
        self.assertIn("best Mon 67%", card.sub.text)
