"""The ten app pages, one module each, and the error sentence."""
from __future__ import annotations

from .brawlers import BrawlersPage
from .dashboard import DashboardPage
from .debug import DebugPage
from .errors import save_error_text
from .history import HistoryPage
from .home import HomePage
from .logs import LogsPage
from .playstyles import PlaystylesPage
from .profile import ProfilePage
from .queue import QueuePage
from .settings import SettingsPage

PAGE_CLASSES = (
    ("home", HomePage),
    ("dashboard", DashboardPage),
    ("queue", QueuePage),
    ("brawlers", BrawlersPage),
    ("playstyles", PlaystylesPage),
    ("history", HistoryPage),
    ("profile", ProfilePage),
    ("logs", LogsPage),
    ("settings", SettingsPage),
    ("debug", DebugPage),
)

__all__ = [page.__name__ for _key, page in PAGE_CLASSES] + [
    "save_error_text",
]
