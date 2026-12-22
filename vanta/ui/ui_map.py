"""One map face, square so both portrait and square renders fit.

Every card used to decode the same render for itself, often into a landscape
tile that cut the map into a vertical strip. This widget owns the loading,
the square fit, the fallback and the keyboard: a caller only places it.
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .map_sizes import MAP_RADIUS, MAP_SIZES, ROW_SIZE


class MapThumb(tk.Canvas, T.HoverMotion):
    """A map's own render in a square tile.

    Most renders are 131x200 portrait and a few Showdown ones are square.
    A square tile keeps either whole: the image keeps its aspect ratio, and
    a missing render falls back to the objective mark.
    """

    def __init__(self, master, app, *, size=ROW_SIZE,
                 bg=None, fill=None, outline=None,
                 command=None):
        if size not in MAP_SIZES:
            raise ValueError("map face size must be one of %r" % (MAP_SIZES,))
        bg = T.SURFACE if bg is None else bg
        fill = T.SURFACE2 if fill is None else fill
        outline = T.LINE_SOFT if outline is None else outline
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0,
                         cursor="hand2" if command else "arrow")
        self.app = app
        self._size = int(size)
        # The radius is the asset's corner, not a second choice: 30 has 7,
        # 44 has 8. The importer writes the alpha from the same pair.
        self._radius = MAP_RADIUS[self._size]
        self._fill = fill
        self._outline = outline
        self._command = command
        self._map_id = ""
        self._image = None
        self._image_job = None
        self._hover_setup()
        if command is not None:
            self._press_setup(command)
            T.focusable(self, command, self._draw, radius=self._radius,
                        inset=1.0)
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<Destroy>", self._stop_image, add="+")
        self._draw()

    def set_map(self, map_id: str):
        """Show the fallback now and decode the render after the first paint.

        A page that was never shown no longer calls this: the queue and the
        dashboard take their rows' modes on the first show, so the app's
        startup pays no hidden render. On a shown tile the objective mark is
        painted first, the render is read once the window has painted, and
        the next open reads the app's cache.
        """
        map_id = map_id or ""
        if map_id == self._map_id:
            return
        self._map_id = map_id
        self._image = None
        self._draw()
        self._schedule_image()

    def _schedule_image(self):
        if not self._map_id or self._image_job is not None:
            return
        # Spread the decode past the first paint: the queue's rows and the
        # dashboard's minis take their modes only when their page is shown,
        # so this delay is no longer paid inside the app's startup. A tile
        # destroyed before its turn cancels its decode instead of painting
        # into a widget Tk no longer owns.
        delay = 140 + (hash(self._map_id) % 16) * 5
        try:
            self._image_job = self.after(delay, self._load_image)
        except tk.TclError:
            self._image_job = None

    def _load_image(self):
        self._image_job = None
        if not self._map_id:
            return
        self._image = self.app.map_portrait(self._map_id, self._size)
        self._draw()

    def _stop_image(self, event=None):
        if event is not None and event.widget is not self:
            return
        job, self._image_job = self._image_job, None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

    def _draw(self):
        self.delete("all")
        w = self.winfo_width() or self._size
        h = self.winfo_height() or self._size
        if w <= 2 or h <= 2:
            return
        fill = self._fill
        outline = self._outline
        lift = max(self._hover, 1.0 if self._pressed else 0.0)
        if self._command is not None and lift > 0.01:
            fill = T.mix(self._fill, T.SURFACE3, lift)
            outline = T.mix(self._outline,
                            T.mix(T.LINE, T.ACCENT, 0.35), lift)
            if self._pressed:
                fill = T.mix(fill, T.BG, 0.18)
                outline = T.mix(outline, T.BG, 0.16)
        T.rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, self._radius,
                  fill=fill, outline=outline)
        if self._image is not None:
            self.create_image(w / 2, h / 2, image=self._image)
            # A portrait render is narrower than the tile and a square one
            # fills it; the alpha corners already let the tile's fill show.
            # One inset line keeps the map's edge from reading as a crop.
            T.rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, self._radius,
                      fill="", outline=T.mix(outline, T.TEXT, 0.12))
        else:
            T.icon(self, "ball", w / 2, h / 2,
                   size=max(9, min(w, h) // 2), color=T.MUTED)
        T.draw_ring(self, w, h, self._radius, 1.0)
