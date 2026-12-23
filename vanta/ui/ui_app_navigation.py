"""VANTA: the desktop app.

The engine in this package plays; this file only looks at it. Every card is
drawn from the frame the loop really produced, so the window can never show a
number the bot did not just compute."""
from __future__ import annotations

import ctypes
import tkinter as tk

from ..core import mapdata
from . import portraits
from . import theme as T
from .i18n import tr
from .pages import PAGE_CLASSES
from .ui_hero import PageBackdrop
from .ui_shell import (
    build_shell,
)
from .ui_tokens import (
    NAV,
)

# Pages a simple workspace keeps: the play pages, the settings and the
# updates page. The rest of the rail opens with the advanced switch.
SIMPLE_PAGES = ("home", "dashboard", "queue", "settings", "updates")

# The page classes are exported here for the old `vanta.ui` API, but their
# one owner is `pages.PAGE_CLASSES`; this keeps `__all__` and the bindings
# from drifting when a page is added.
for _key, _page in PAGE_CLASSES:
    globals()[_page.__name__] = _page
del _key, _page

# The layout's floor, in px at 100 %, and the desk margin the restore keeps
# around a window. The default size and the saved size use the same pair.
WINDOW_MIN = (1120, 700)
DESK_MARGIN = (80, 120)


def dark_title_bar(win):
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        on = ctypes.byref(ctypes.c_int(1))
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, on, 4)
    except Exception:
        pass



class NavigationMixin:
    """Shell handles, page changes and the rail transition."""

    def _build_shell(self):
        """Take the handles: the widgets build, the app owns them."""
        shell = build_shell(self)
        self.nav = shell.nav
        self._page_icons = shell.page_icons
        self.rail_state = shell.rail_state
        self.rail_dot = shell.rail_dot
        self.title_lbl = shell.title_lbl
        self.title_rule = shell.title_rule
        self.page_icon = shell.page_icon
        self.status_pill = shell.status_pill
        self.update_pill = shell.update_pill
        self.mode_switch = shell.mode_switch
        self.rail_play_label = shell.rail_play_label
        self.rail_divider = shell.rail_divider
        self.rail_system_label = shell.rail_system_label
        self.content = shell.content

    def set_ui_mode(self, mode):
        """Switch simple/advanced and remember the choice in settings."""
        mode = "advanced" if str(mode) == "advanced" else "simple"
        if mode == self.ui_mode:
            return
        self.ui_mode = mode
        self.settings["ui_mode"] = mode
        self._save()
        self._apply_ui_mode()

    def toggle_ui_mode(self):
        """Switch simple/advanced and remember the choice in settings."""
        self.set_ui_mode("advanced" if self.ui_mode == "simple" else "simple")

    def _apply_ui_mode(self):
        """Simple keeps the play pages and the settings; advanced shows all."""
        simple = self.ui_mode != "advanced"
        if getattr(self, "mode_switch", None) is not None:
            self.mode_switch.set(self.ui_mode)
        if getattr(self, "rail_play_label", None) is not None:
            for widget in (self.rail_play_label, self.rail_divider,
                           self.rail_system_label):
                if widget is not None:
                    widget.pack_forget()
            for item in self.nav.values():
                item.pack_forget()
            self.rail_play_label.pack(anchor="w", padx=22, pady=(0, 8))
            for key, item in self.nav.items():
                if key in SIMPLE_PAGES[:3]:
                    item.pack(fill="x", padx=10, pady=2)
            if self.rail_divider is not None:
                self.rail_divider.pack(fill="x", padx=20, pady=(16, 10))
            if self.rail_system_label is not None:
                self.rail_system_label.pack(anchor="w", padx=22, pady=(0, 8))
            for key, item in self.nav.items():
                if key in SIMPLE_PAGES[:3]:
                    continue
                if simple and key not in SIMPLE_PAGES:
                    continue
                item.pack(fill="x", padx=10, pady=2)
        if simple and self.current_page not in SIMPLE_PAGES:
            self.show_page("home")
        for page in getattr(self, "pages", {}).values():
            apply = getattr(page, "apply_ui_mode", None)
            if apply is not None:
                apply()

    def _build_pages(self):
        self.pages = {key: page_class(self.content, self)
                      for key, page_class in PAGE_CLASSES}
        for key, page in self.pages.items():
            # Placed, not gridded: `place` moves a page without laying it
            # out again, so the glide is a position change and not six
            # full reflows of every widget on the page.
            page.place(x=0, y=0, relwidth=1, relheight=1)
            if key != "home":
                # The Home has its own stage; every other page gets the
                # same room in a quieter mix, so a data page sits on the
                # same floor instead of a flat sheet.
                backdrop = PageBackdrop(page)
                backdrop.place(x=0, y=0, relwidth=1, relheight=1)
                # Canvas.lower() lowers an item, not the widget: the page
                # stack is put right with the Tcl call the widget means.
                backdrop.tk.call("lower", backdrop._w)

    def portrait(self, brawler_id: str, size: int):
        """Cached face for a brawler at one of the shipped sizes."""
        key = (brawler_id, int(size))
        if key not in self._portraits:
            self._portraits[key] = portraits.load(self, brawler_id, int(size))
        return self._portraits[key]

    def cached_portrait(self, brawler_id: str, size: int):
        """A face already decoded, or None: never blocks a click on art."""
        return self._portraits.get((brawler_id, int(size)))

    def map_portrait(self, map_id: str, height: int = 40):
        """Cached render for a real map, at one of the shipped heights."""
        key = ("map", map_id, int(height))
        if key not in self._portraits:
            self._portraits[key] = portraits.load_map(self, map_id, int(height))
        return self._portraits[key]

    def next_map(self):
        """Cycle the mode's own pool: every real map is one click away."""
        if self.runner is not None:
            # A running sandbox already loaded its map: changing the card
            # would show a map the match below is not playing. The next
            # session takes it instead.
            self._log(self.t("log.map_after"), "dim")
            return
        pool = mapdata.for_mode(self.mode_id)
        if not pool:
            return
        ids = [item.id for item in pool]
        try:
            at = ids.index(self.map_id)
        except ValueError:
            at = -1
        self.map_id = ids[(at + 1) % len(ids)]
        self.session_card.set_map(self.map_id)
        found = mapdata.by_id(self.map_id)
        self._log(self.t("log.map", map=found.name if found else self.map_id),
                  "dim")

    def t(self, key: str, **fmt):
        """The shell's words in the language this window was opened with."""
        return tr(self.language, key, **fmt)

    def show_page(self, key: str):
        if key not in self.pages:
            return
        page = self.pages[key]
        if key == self.current_page:
            # Re-clicking the tab you are on refreshes the page; it must not
            # slide the page you are already looking at.
            if hasattr(page, "on_show"):
                page.on_show()
            return
        previous = self.pages.get(self.current_page) if self.current_page else None
        if previous is not None and previous is not page:
            # A transition can be interrupted by another tab press. The old
            # page must go back to its place before it is hidden.
            previous.place_configure(x=0)
            if hasattr(previous, "on_hide"):
                previous.on_hide()
        direction = 1
        if self.current_page is not None:
            order = [name for name, _ in NAV]
            try:
                direction = (1 if order.index(key) > order.index(self.current_page)
                             else -1)
            except ValueError:
                direction = 1
        if self.palette_open:
            # A page change leaves the palette where it landed: closed, so
            # the next Ctrl K opens it with the new page's commands.
            self.close_palette()
        page.tkraise()
        self.current_page = key
        title = self.t("page.%s.title" % key)
        self.title_lbl.configure(text=title)
        self.page_icon.delete("glyph")
        before = set(self.page_icon.find_all())
        T.icon(self.page_icon, self._page_icons.get(key, "play"), 12, 12,
               size=14, color=T.ACCENT_INK, width=1.6)
        for item in self.page_icon.find_all():
            if item not in before:
                self.page_icon.addtag_withtag("glyph", item)
        self.title_rule.set_target(T.measure(title, T.DISPLAY, "bold"))
        for name, item in self.nav.items():
            item.set_active(name == key)
        if self.animations:
            self._slide_page(page, direction)
        if hasattr(page, "on_show"):
            page.on_show()

    def _slide_page(self, page, direction=1):
        """The new page settles from the side the tab came from.

        A 14 px glide from the side the tab moved towards reads as the tab
        itself moving, and it matches the rail's order instead of ignoring
        it. Twelve 12 ms frames, not ten 14 ms ones: the settle is more
        than twice as many 1-2 px steps as 4-6 px jumps, while the 144 ms
        total is still a flick.
        """
        # Each transition takes a token; a step from an older one sees the
        # token move and stops. The window also keeps the id of its one
        # pending step (`_stop_slide`): a new transition cancels the old
        # alarm, and so does a close, instead of leaving Tk a command that
        # `destroy` already deleted ("invalid command name ...step").
        self._slide_id += 1
        token = self._slide_id
        total = 12
        span = 14 * (1 if direction >= 0 else -1)
        self._stop_slide()
        page.place_configure(x=span)
        self._slide_job = self.after(12, self._slide_step, page, token,
                                     total, span, total)

    def _slide_step(self, page, token, total, span, index):
        """One 12 ms frame of the tab transition."""
        if token != self._slide_id:
            return
        if not page.winfo_exists() or self.pages.get(self.current_page) is not page:
            self._slide_job = None
            return
        # A quadratic settle, not a linear one: the page covers most of
        # the 14 px in the first frames and eases the last few, which
        # reads as the page coming to rest instead of being parked.
        progress = index / float(total)
        shift = int(round(span * (progress ** 2)))
        # `place` moves the settled window: the page's own widgets keep
        # their geometry, so each frame costs a move and not a relayout.
        page.place_configure(x=shift)
        if index > 1:
            self._slide_job = self.after(12, self._slide_step, page, token,
                                         total, span, index - 1)
        else:
            self._slide_job = None

    def _stop_slide(self, event=None):
        """Drop the pending step: the window, or the page, is going.

        Do not read `event.widget` here. This also runs from the window's
        `destroy` binding, where Tk has already released the event data.
        """
        job, self._slide_job = self._slide_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

    # ---------- actions ----------
    def _space(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle()

    def _jump_page(self, key):
        """Ctrl and the rail's number: the page without the palette."""
        self.show_page(key)
        return "break"

    def _pause_key(self, _event):
        if isinstance(self.focus_get(), (tk.Entry, tk.Text)):
            return
        self.toggle_pause()
