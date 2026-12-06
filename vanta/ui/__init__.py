"""The Tk window: the app, its pages and the theme."""

from .ui_pages import __all__ as _page_names

__all__ = ["App", "run_ui", "selftest_ui", *_page_names]


def __getattr__(name):
    """Expose the app's entry points and the pages without loading the app.

    A package-level import used to load the whole Tk app, so importing
    `vanta.ui.theme` also built every page. The window is only loaded when
    one of its names is asked for.
    """
    if name in ("App", "run_ui", "selftest_ui"):
        from . import app
        return getattr(app, name)
    if name in _page_names:
        from . import ui_pages
        return getattr(ui_pages, name)
    raise AttributeError("module 'vanta.ui' has no attribute %r" % name)
