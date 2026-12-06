"""The Tk window: the app, its pages and the theme."""

from .app import App, run_ui, selftest_ui
from .ui_pages import *  # noqa: F401,F403
from .ui_pages import __all__ as _page_names

__all__ = ["App", "run_ui", "selftest_ui", *_page_names]
