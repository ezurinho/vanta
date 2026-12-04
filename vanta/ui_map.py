"""One map face, square so both portrait and square renders fit.

Every card used to decode the same render for itself, often into a landscape
tile that cut the map into a vertical strip. This widget owns the loading,
the square fit, the fallback and the keyboard: a caller only places it.
"""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .map_sizes import MAP_RADIUS, MAP_SIZES, ROW_SIZE


class MapThumb(tk.Canvas):
    """A map's own render in a square tile.

    Most renders are 131x200 portrait and a few Showdown ones are square.
    A square tile keeps either whole: the image keeps its aspect ratio, and
    a missing render falls back to the objective mark.
    """

    def __init__(self, master, app, *, size=ROW_SIZE,
                 bg=T.SURFACE, fill=T.SURFACE2, outline=T.LINE_SOFT,
                 command=None):
        if size not in MAP_SIZES:
            raise ValueError("map face size must be one of %r" % (MAP_SIZES,))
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
        self._hover = False
        if command is not None:
            self.bind("<Button-1>", lambda _event: command())
            self.bind("<Enter>", self._enter)
            self.bind("<Leave>", self._leave)
            T.focusable(self, command, self._draw, radius=self._radius,
                        inset=1.0)
        self.bind("<Configure>", lambda _event: self._draw())
        self._draw()

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def set_map(self, map_id: str):
        """Load once per map and height; an unchanged map is not decoded."""
        map_id = map_id or ""
        if map_id == self._map_id:
            return
        self._map_id = map_id
        self._image = (self.app.map_portrait(map_id, self._size)
                       if map_id else None)
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width() or self._size
        h = self.winfo_height() or self._size
        if w <= 2 or h <= 2:
            return
        fill = self._fill
        outline = self._outline
        if self._hover and self._command is not None:
            fill = T.SURFACE3
            outline = T.mix(T.LINE, T.ACCENT, 0.35)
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
