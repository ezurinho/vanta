"""The page facade: the names are generated from `vanta/pages/`.

`from .ui_pages import ...` keeps the old API, but the page registry in
`vanta/pages/__init__.py` is the one owner of the classes and their order.
"""
from .pages import PAGE_CLASSES, save_error_text

__all__ = [page.__name__ for _key, page in PAGE_CLASSES] + ["save_error_text"]
globals().update({page.__name__: page for _key, page in PAGE_CLASSES})
