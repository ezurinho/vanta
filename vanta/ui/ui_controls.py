# ruff: noqa: F405
"""The flat controls: panel, button, pill, meter and the small charts."""
from __future__ import annotations

import math
import tkinter as tk

from . import theme as _theme
from .theme import *  # noqa: F401,F403,F405

_UNSET = object()


# ---------------------------------------------------------------- widgets
def floor(master) -> str:
    """The colour a widget stands on, as #rrggbb.

    A card or a chip that paints its own box in the page's colour instead
    of its parent's leaves a rectangle of the wrong floor around every
    rounded corner. Tk answers a *named* system colour for a widget whose
    root never set one ("SystemButtonFace"), and a named colour cannot be
    mixed, so it is resolved to the hex Tk reports for it.
    """
    try:
        raw = str(master.cget("bg"))
        r, g, b = master.winfo_rgb(raw)
    except (tk.TclError, ValueError):
        return _theme.BG
    return "#%02x%02x%02x" % (r >> 8, g >> 8, b >> 8)


class Panel(tk.Frame):
    """A rounded card. Put children in `.body`, not in the panel itself."""

    def __init__(self, master, *, fill=_UNSET, border=_UNSET, radius=RADIUS_CARD,
                 pad=PAD_CARD, bg=None, height=None):
        bg = floor(master) if bg is None else bg
        fill = _theme.SURFACE if fill is _UNSET else fill
        border = _theme.EDGE if border is _UNSET else border
        super().__init__(master, bg=bg)
        self.fill = fill
        self.border = border
        self.radius = radius
        self.pad = pad
        # A 1 px requested size: the cell decides, not the canvas default. An
        # explicit height is for panels packed inside another card.
        self._canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0,
                                 width=1, height=height or 1)
        self._canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self._canvas, bg=fill)
        self._win = self._canvas.create_window(pad, pad, anchor="nw", window=self.body)
        self._shape = None
        self._size = (0, 0)
        self._canvas.bind("<Configure>", self._resize)

    def _resize(self, event):
        w, h = event.width, event.height
        # A Configure also arrives when the card is only moved or re-ordered:
        # the shape is the size's, so it is not redrawn until the size
        # really changes.
        if (w, h) == self._size:
            return
        self._size = (w, h)
        if self._shape is not None:
            self._canvas.delete("shape")
        self._shape = rounded(self._canvas, 0, 0, max(2, w - 1), max(2, h - 1),
                              self.radius, fill=self.fill,
                              outline=self.border or "", tags="shape")
        # The card is a flat plane: one fill and one 1 px border. No foot,
        # no lit edge and no shadow: a card is a surface, not a raised tile.
        self._canvas.tag_lower("shape", self._win)
        self._canvas.coords(self._win, self.pad, self.pad)
        self._canvas.itemconfigure(self._win, width=max(1, w - 2 * self.pad),
                                   height=max(1, h - 2 * self.pad))

    def fit(self):
        """Size a packed panel to its content. Grid cells size themselves."""
        self.update_idletasks()
        height = self.body.winfo_reqheight() + 2 * self.pad
        self._canvas.configure(height=height)


class Button(tk.Canvas, DipMotion):
    """Rounded button that glides on hover and dips on press."""

    def __init__(self, master, text, command=None, *, variant="primary", width=132,
                 height=BUTTON_H, icon_name=None, font_size=LABEL, bg=None):
        bg = floor(master) if bg is None else bg
        # A button is as wide as its own words: at 150% the literal
        # width clipped the label, and the label wrapped inside it.
        weight = "bold" if variant == "primary" else "normal"
        need = measure(text, font_size, weight) + (36 if icon_name else 16)
        width = max(width, need)
        super().__init__(master, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.variant = variant
        self.font_size = font_size
        self.icon_name = icon_name
        self.w, self.h = width, height
        # The corner follows the control's height: the hero button used to
        # carry the same 9 px corner as a 24 px chip.
        self._radius = max(7, min(14, round(height * 0.30)))
        self._hover = 0.0
        self._target = 0.0
        self._enabled = True
        self._glide_job = None
        self.bind("<Destroy>", self._stop_glide, add="+")
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._dip_setup(self.invoke)
        focusable(self, self.invoke, self._draw,
                  radius=max(4, round(self._radius - 1.5)),
                  tone=_theme.ACCENT_INK if variant == "primary" else None)
        self._draw()

    def _colors(self):
        if self.variant == "primary":
            return mix(_theme.ACCENT, _theme.ACCENT_HI, 0.38 * self._hover), _theme.ACCENT_INK
        if self.variant == "danger":
            return (mix(mix(_theme.SURFACE, _theme.BAD, 0.14),
                        mix(_theme.SURFACE, _theme.BAD, 0.22), self._hover),
                    _theme.BAD)
        if self.variant == "quiet":
            # Rest on the widget's own background: a quiet button inside a card
            # must read as part of the card, not as a page-coloured hole in it.
            rest = str(self.cget("bg"))
            return mix(rest, _theme.SURFACE2, self._hover), _theme.TEXT if self._hover else _theme.MUTED
        return mix(_theme.SURFACE2, _theme.SURFACE3, self._hover), _theme.TEXT

    def _draw(self):
        self.delete("all")
        if self._enabled:
            fill, ink = self._colors()
        else:
            # A disabled action is not a quiet action: its ink falls back
            # into the surface, so no one reads a dead control as a live one.
            fill, ink = _theme.SURFACE2, mix(_theme.DIM, _theme.SURFACE2, 0.42)
        dip = self._dip if self._enabled else 0.0
        if dip > 0.01:
            # Pressing deepens the body under the finger: the fill moves
            # towards the surface, not the whole button towards the page.
            if self.variant == "primary":
                fill = mix(fill, _theme.ACCENT_INK, 0.20 * dip)
            elif self.variant == "danger":
                fill = mix(fill, _theme.BG, 0.24 * dip)
            elif self.variant == "quiet":
                fill = mix(fill, _theme.BG, 0.14 * dip)
            else:
                fill = mix(fill, _theme.SURFACE, 0.28 * dip)
        outline = fill if self.variant in ("primary", "quiet") else _theme.CONTROL
        if self.variant == "ghost" and self._enabled:
            # A ghost control keeps its quiet body; copper on the contour is
            # what tells the pointer it is over an action, not a caption.
            outline = mix(_theme.CONTROL, _theme.ACCENT, 0.32 * self._hover)
            if dip > 0.01:
                outline = mix(outline, _theme.BG, 0.28 * dip)
        if not self._enabled:
            outline = _theme.LINE_SOFT
        rounded(self, 0, 0, self.w - 1, self.h - 1, self._radius,
                fill=fill, outline=outline)
        # Flat control: the fill and its 1 px contour carry the state, so
        # there is no lit cap and no foot line.
        weight = "bold" if self.variant == "primary" else "normal"
        text_y = self.h / 2 + 0.5 + 0.9 * dip
        if self.icon_name:
            text_w = measure(self.text, self.font_size, weight)
            start = (self.w - (13 + 7 + text_w)) / 2.0
            icon(self, self.icon_name, start + 6.5, self.h / 2 + 0.8 * dip,
                 size=13, color=ink, width=1.5)
            self.create_text(start + 20, text_y, text=self.text,
                             anchor="w", fill=ink,
                             font=font(self.font_size, weight))
        else:
            self.create_text(self.w / 2, text_y, text=self.text, fill=ink,
                             font=font(self.font_size, weight))
        draw_ring(self, self.w, self.h)

    def resize(self, width: int):
        """Fit the canvas to a column, keeping the label's own floor.

        The primary action was a fixed 340 px, so a stacked strip on a
        narrow window was wider than its card. The narrow layout asks for
        the body's width; the label still sets the minimum.
        """
        weight = "bold" if self.variant == "primary" else "normal"
        need = measure(self.text, self.font_size, weight) + (
            36 if self.icon_name else 16)
        width = max(need, int(width))
        if width == self.w:
            return
        self.w = width
        self.configure(width=width)
        self._draw()

    def invoke(self):
        """What a click and Space both do: run the command when enabled."""
        if self._enabled and self.command:
            self.command()

    def _enter(self, _):
        self._target = 1.0
        self._glide()

    def _leave(self, _):
        self._target = 0.0
        self._glide()

    def _glide(self):
        cancel(self, self._glide_job)
        self._glide_job = None
        self._hover = ease(self._hover, self._target, 0.35)
        self._draw()
        if abs(self._hover - self._target) > 0.02:
            self._glide_job = self.after(16, self._glide)

    def _stop_glide(self, _event=None):
        cancel(self, self._glide_job)
        self._glide_job = None

    def set_label(self, text, icon_name=None):
        """Resume and Pause are the same button with a different face."""
        self.text = text
        if icon_name is not None:
            self.icon_name = icon_name
        self._draw()

    def set_enabled(self, on: bool):
        self._enabled = bool(on)
        self.configure(cursor="hand2" if on else "arrow")
        if not on:
            # A control that is switched off must not keep a press it was
            # given while it still answered.
            self._dip = self._dip_target = 0.0
            self._stop_dip()
        self._draw()


class Keycap(tk.Canvas):
    """A small printed key: rounded inset, mono type and no fake bevel.

    Every shortcut in the app is this one shape, so Home's SPACE, the
    dashboard's start/stop key and Settings' three shortcuts cannot look
    like three different widgets.
    """

    MIN_HEIGHT = 16

    def __init__(self, master, text, *, font_size=EYEBROW, bg=None):
        bg = floor(master) if bg is None else bg
        label = self.label = font(font_size, face=MONO)
        h = max(self.MIN_HEIGHT, label.metrics("linespace") + 4)
        w = label.measure(text) + 14
        super().__init__(master, width=w, height=h, bg=bg,
                         highlightthickness=0, bd=0)
        self.text = text
        self._bg = bg
        # `_w` is Tkinter's own Tcl path for the widget, not this
        # canvas's width: writing the width there made `delete("all")" run
        # against the command name `56` and the app could not start.
        self._key_w, self._key_h = w, h
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self._key_w, self._key_h
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 4,
                fill=mix(self._bg, _theme.BG, 0.55), outline=_theme.LINE)
        self.create_text(w / 2, h / 2 + 0.5, text=self.text, fill=_theme.DIM,
                         font=self.label)


class IconButton(tk.Canvas, DipMotion):
    def __init__(self, master, icon_name, command=None, *, size=34, tone=_UNSET,
                 bg=None):
        bg = floor(master) if bg is None else bg
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.command = command
        self.size = size
        self.tone = _theme.MUTED if tone is _UNSET else tone
        self._hover = 0.0
        self._hover_target = 0.0
        self._hover_job = None
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._dip_setup(self._click)
        self.bind("<Destroy>", self._stop_motion, add="+")
        focusable(self, self._click, self._draw, radius=8)
        self._draw()

    def _click(self, _event=None):
        if self.command:
            self.command()

    def _enter(self, _):
        self._hover_target = 1.0
        self._glide_hover()

    def _leave(self, _):
        self._hover_target = 0.0
        self._glide_hover()

    def _glide_hover(self):
        cancel(self, self._hover_job)
        self._hover_job = None
        self._hover = ease(self._hover, self._hover_target, 0.32)
        self._draw()
        if abs(self._hover - self._hover_target) > 0.02:
            self._hover_job = self.after(16, self._glide_hover)

    def _stop_motion(self, _event=None):
        cancel(self, self._hover_job)
        self._hover_job = None

    def _draw(self):
        self.delete("all")
        hover = self._hover
        dip = self._dip
        floor = str(self.cget("bg"))
        fill = mix(floor, _theme.SURFACE3, hover)
        if dip > 0.01:
            fill = mix(fill, _theme.ACCENT_TINT, 0.55 * dip)
            fill = mix(fill, _theme.ACCENT, 0.10 * dip)
        outline = mix(_theme.CONTROL, _theme.ACCENT, 0.38 * hover)
        if dip > 0.01:
            outline = mix(outline, _theme.BG, 0.22 * dip)
        rounded(self, 1, 1, self.size - 1, self.size - 1, 9,
                fill=fill if (hover > 0.01 or dip > 0.01) else "",
                outline=outline)
        ink = mix(self.tone, _theme.TEXT, 0.78 * hover)
        if dip > 0.01:
            ink = mix(ink, _theme.TEXT, 0.35 * dip)
        icon(self, self.icon_name, self.size / 2,
             self.size / 2 + 0.7 * dip, size=self.size * 0.5,
             color=ink, width=1.7)
        draw_ring(self, self.size, self.size, 8)


class NavItem(tk.Canvas):
    HEIGHT = 38
    QUIET_HEIGHT = 34

    def __init__(self, master, icon_name, text, command, *, badge="", quiet=False,
                 animate=False):
        # Two weights, not two widgets: the pages you play sit at full height,
        # the record of them sits a little shorter and a shade quieter.
        self.quiet = quiet
        self.h = self.QUIET_HEIGHT if quiet else self.HEIGHT
        super().__init__(master, height=self.h, bg=_theme.RAIL,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.icon_name = icon_name
        self.text = text
        self.command = command
        self.badge = badge
        self.active = False
        self._hover = False
        self._ap = 0.0
        self._hp = 0.0
        self._job = None
        self.animate = bool(animate)
        self.w = 200
        self.bind("<Configure>", self._resize)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Button-1>", self._click)
        self.bind("<Destroy>", self._stop_glide, add="+")
        focusable(self, self._click, self._draw, radius=9)
        self._draw()

    def _resize(self, event):
        self.w = event.width
        self._draw()

    def _enter(self, _):
        self._hover = True
        self._glide()

    def _leave(self, _):
        self._hover = False
        self._glide()

    def _click(self, _event=None):
        if self.command:
            self.command()

    def _targets(self):
        return (1.0 if self.active else 0.0, 1.0 if self._hover else 0.0)

    def _glide(self):
        cancel(self, self._job)
        self._job = None
        if not self.animate:
            self._ap, self._hp = self._targets()
            self._draw()
            return
        ap, hp = self._targets()
        self._ap = ease(self._ap, ap, 0.24)
        self._hp = ease(self._hp, hp, 0.30)
        self._draw()
        if self.winfo_exists() and (abs(self._ap - ap) > 0.02
                                    or abs(self._hp - hp) > 0.02):
            self._job = self.after(16, self._glide)

    def _stop_glide(self, _event=None):
        cancel(self, self._job)
        self._job = None

    def set_active(self, active: bool):
        active = bool(active)
        target = 1.0 if active else 0.0
        if (active == self.active and self._job is None
                and abs(self._ap - target) < 0.001):
            return
        self.active = active
        self._glide()

    def _draw(self):
        self.delete("all")
        w = max(40, self.w)
        h = self.h
        a, hover = self._ap, self._hp
        if a > 0.01:
            # A warm tint, not a grey plate: the rail keeps the copper story.
            fill = mix(_theme.RAIL, _theme.SURFACE3, 0.82)
            fill = mix(fill, _theme.ACCENT, 0.07 * a)
            rounded(self, 1, 2, w - 1, h - 2, 8, fill=fill, outline="")
            bar = 18.0 * a
            rounded(self, 0, h / 2 - bar / 2 - 1, 6.0, h / 2 + bar / 2 + 1,
                    4.0, fill=mix(fill, _theme.ACCENT, 0.22 * a), outline="")
            rounded(self, 0, h / 2 - bar / 2, 3.0, h / 2 + bar / 2, 2.0,
                    fill=_theme.ACCENT, outline="")
        elif hover > 0.01:
            rounded(self, 1, 2, w - 1, h - 2, 9,
                    fill=mix(_theme.RAIL, _theme.SURFACE2, 0.60 * hover), outline="")
        rest = _theme.DIM if self.quiet else _theme.MUTED
        tone = mix(rest, _theme.ACCENT, a)
        if hover > a:
            tone = mix(tone, _theme.TEXT, 0.55 * hover)
        # A folded rail is 64 px: the icon is the row. The label and the
        # badge would be cut by the edge, so they are dropped, not clipped.
        folded = w < 90
        icon(self, self.icon_name, 21, h / 2, size=16 if self.quiet else 17,
             color=mix(tone, _theme.ACCENT, a), width=1.6)
        if not folded:
            self.create_text(38, h / 2 + 0.5, text=self.text, anchor="w",
                             fill=mix(rest, _theme.TEXT, max(a, hover * 0.85)),
                             font=font(SMALL if self.quiet else BODY,
                                   "bold" if a > 0.5 else "normal"))
            if self.badge:
                self.create_text(w - 12, h / 2, text=self.badge, anchor="e",
                                 fill=_theme.DIM, font=font(SMALL, face=MONO))
        draw_ring(self, w, h, 9)


class Pill(tk.Canvas):
    """A small status chip. `set` recolours it in place."""

    HEIGHT = 24  # the chip's one height: its canvas and its draw both use it

    def __init__(self, master, text="", *, tone=_UNSET, fill=_UNSET,
                 border=_UNSET, dot=True, bg=None, size=SMALL, command=None):
        bg = floor(master) if bg is None else bg
        super().__init__(master, height=self.HEIGHT, bg=bg,
                         highlightthickness=0, bd=0)
        self.text = text
        self.tone = _theme.MUTED if tone is _UNSET else tone
        self.fill = _theme.SURFACE2 if fill is _UNSET else fill
        self.border = _theme.CONTROL if border is _UNSET else border
        self.dot = dot
        self.size = size
        self.command = command
        self._hover = False
        self._enabled = True
        # The shown colours glide towards the targets; the text changes at
        # once, so a state is named immediately and only its body settles.
        self._shown = ColorFade(self.tone, self.fill, self.border)
        self._dot_tone = None
        self._fade_job = None
        self.bind("<Destroy>", self._stop_fade, add="+")
        if command is not None:
            self.configure(cursor="hand2")
            self.bind("<Button-1>", lambda _event: command())
            self.bind("<Enter>", self._enter, add="+")
            self.bind("<Leave>", self._leave, add="+")
            focusable(self, command, self._draw, radius=11)
        self._draw()

    def _enter(self, _event=None):
        self._hover = True
        self._draw()

    def _leave(self, _event=None):
        self._hover = False
        self._draw()

    def _motion(self):
        """A plain Tk root has no app flag: it does not animate."""
        try:
            return bool(getattr(self.winfo_toplevel(), "animations", False))
        except tk.TclError:
            return False

    def _stop_fade(self, _event=None):
        job, self._fade_job = self._fade_job, None
        cancel(self, job)
        self._shown.finish()

    def _start_fade(self):
        """One short fade for a state change, not a loop on every set()."""
        if not self._motion():
            self._shown.finish()
            self._draw()
            return
        self._draw()
        if self._fade_job is None:
            self._fade_job = self.after(16, self._fade)

    def _fade(self):
        self._fade_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            return
        if self._shown.step():
            self._draw()
        if self._shown.left and self._fade_job is None:
            self._fade_job = self.after(16, self._fade)

    def set_dot_tone(self, color):
        """Re-tint only the dot: a breathing live dot must not rebuild the chip."""
        if not self.dot or color == self._dot_tone:
            return
        self._dot_tone = color
        self.itemconfigure("dot", fill=color)

    def beat(self, phase):
        """Breathe the dot without rebuilding the chip."""
        if not self.dot or not self.winfo_ismapped():
            return
        radius = 3.0 + 1.15 * (0.5 + 0.5 * math.sin(phase * 4.0))
        try:
            self.coords("dot", 12 - radius, 12 - radius, 12 + radius, 12 + radius)
        except tk.TclError:
            pass

    def set(self, text=None, *, tone=None, fill=None, border=None, dot=None):
        before = (self.text, self.tone, self.fill, self.border, self.dot)
        if text is not None:
            self.text = text
        if tone is not None:
            self.tone = tone
        if fill is not None:
            self.fill = fill
        if border is not None:
            self.border = border
        if dot is not None:
            self.dot = dot
        after = (self.text, self.tone, self.fill, self.border, self.dot)
        if after == before:
            return
        self._dot_tone = None
        if self._shown.to(self.tone, self.fill, self.border):
            self._start_fade()
        else:
            self._draw()

    def _draw(self):
        self.delete("all")
        gap = 16 if self.dot else 0
        w = 12 + gap + measure(self.text, self.size, "bold") + 3
        h = self.HEIGHT
        self.configure(width=w)
        ink, body, edge = self._shown.shown
        if self._hover:
            edge = mix(edge, _theme.TEXT, 0.30)
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 11, fill=body,
                outline=edge)
        dot = self._dot_tone or ink
        if self.dot:
            self.create_oval(9, h / 2 - 3, 15, h / 2 + 3, fill=dot, outline="",
                             tags="dot")
        self.create_text(10 + gap, h / 2, text=self.text, anchor="w",
                         fill=ink, font=font(self.size, "bold"))
        draw_ring(self, w, h, 11)


class Segmented(tk.Canvas):
    """A small switch with two or more options and a sliding thumb.

    The active option is lit; clicking another one selects it and calls
    `command(value)`. Left and Right move the choice while focused.
    """

    HEIGHT = 24
    PAD = 10

    def __init__(self, master, options, value, command=None, *, bg=None,
                 height=None, size=SMALL):
        bg = floor(master) if bg is None else bg
        height = self.HEIGHT if height is None else height
        super().__init__(master, height=height, bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.options = [(str(key), str(label)) for key, label in options]
        self.value = str(value)
        if self.value not in [key for key, _ in self.options]:
            self.value = self.options[0][0]
        self.command = command
        self.size = size
        self.h = height
        self._hover = None
        self._boxes = []
        self._thumb = None
        self._slide_job = None
        self._draw()
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._move)
        self.bind("<Leave>", self._leave)
        self.bind("<Destroy>", self._stop_slide, add="+")
        focusable(self, self._activate, self._draw, radius=11)
        self.bind("<Left>", lambda _event: self._step(-1), add="+")
        self.bind("<Right>", lambda _event: self._step(1), add="+")

    def _layout(self):
        widths = [measure(label, self.size, "bold") + 2 * self.PAD
                  for _key, label in self.options]
        boxes = []
        x = 1.0
        for (key, _label), width in zip(self.options, widths, strict=False):
            boxes.append((key, x, x + width))
            x += width
        return boxes, x + 1.0

    def _box(self, value):
        for key, x0, x1 in self._boxes:
            if key == value:
                return x0, x1
        return self._boxes[0][1], self._boxes[0][2]

    def _draw(self):
        self.delete("all")
        self._boxes, w = self._layout()
        h = self.h
        self.configure(width=int(w))
        rounded(self, 0.5, 0.5, w - 0.5, h - 0.5, 11,
                fill=_theme.SURFACE2, outline=_theme.CONTROL)
        x0, x1 = self._box(self.value)
        target = (x0 + 1.5, x1 - 1.5)
        if self._thumb is None:
            self._thumb = list(target)
        rounded(self, self._thumb[0], 2.5, self._thumb[1], h - 2.5, 8.5,
                fill=_theme.ACCENT,
                outline=_theme.mix(_theme.ACCENT, _theme.TEXT, 0.14))
        labels = dict(self.options)
        for key, bx0, bx1 in self._boxes:
            on = key == self.value
            ink = _theme.ACCENT_INK if on else (
                _theme.TEXT if key == self._hover else _theme.MUTED)
            self.create_text((bx0 + bx1) / 2, h / 2 + 0.5, text=labels[key],
                             fill=ink, font=font(self.size, "bold"))
        draw_ring(self, w, h, 11)

    def _animates(self):
        try:
            return bool(getattr(self.winfo_toplevel(), "animations", False))
        except tk.TclError:
            return False

    def _stop_slide(self, _event=None):
        cancel(self, self._slide_job)
        self._slide_job = None

    def _glide(self):
        self._slide_job = None
        try:
            alive = bool(self.winfo_exists())
        except tk.TclError:
            alive = False
        if not alive:
            return
        x0, x1 = self._box(self.value)
        target = (x0 + 1.5, x1 - 1.5)
        self._thumb = [ease(self._thumb[0], target[0], 0.35),
                       ease(self._thumb[1], target[1], 0.35)]
        if (abs(self._thumb[0] - target[0]) < 0.4
                and abs(self._thumb[1] - target[1]) < 0.4):
            self._thumb = list(target)
            self._draw()
            return
        self._draw()
        self._slide_job = self.after(16, self._glide)

    def set(self, value):
        value = str(value)
        if value not in [key for key, _ in self.options]:
            return
        if value == self.value:
            return
        self.value = value
        if self._animates():
            self._draw()
            if self._slide_job is None:
                self._slide_job = self.after(16, self._glide)
        else:
            self._thumb = None
            self._draw()

    def _pick(self, x):
        for key, x0, x1 in self._boxes:
            if x0 <= x <= x1:
                return key
        return None

    def _click(self, event):
        key = self._pick(event.x)
        if key is not None:
            self._choose(key)

    def _move(self, event):
        key = self._pick(event.x)
        if key != self._hover:
            self._hover = key
            self._draw()

    def _leave(self, _event=None):
        if self._hover is not None:
            self._hover = None
            self._draw()

    def _choose(self, key):
        if key == self.value:
            return
        self.set(key)
        if self.command is not None:
            self.command(key)

    def _step(self, delta):
        keys = [key for key, _ in self.options]
        at = keys.index(self.value)
        self._choose(keys[(at + delta) % len(keys)])
        return "break"

    def _activate(self):
        self._step(1)


class ScrollRail(tk.Canvas):
    """A quiet, rounded scroll rail instead of the native Windows bar.

    The native scrollbar is the one control Tk still draws with its own
    square trough, and on the dark page it reads as a piece of another
    application. This one owns its track and thumb, supports dragging and a
    click on the track, and reports through the same `set`/`moveto` pair Tk
    expects from `yscrollcommand`.
    """

    def __init__(self, master, command, *, width=10, bg=_UNSET):
        bg = _theme.STAGE if bg is _UNSET else bg
        # It starts with nothing to scroll: one pixel, not a ten-pixel gap
        # that the first `set` would then take away a frame later.
        super().__init__(master, width=1, height=1, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.w = width
        self._first = 0.0
        self._last = 1.0
        self._full = True
        self._drag = None
        self._drag_from = 0.0
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Enter>", lambda e: self._draw(hover=True))
        self.bind("<Leave>", lambda e: self._draw(hover=False))
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", self._wheel)
        self.bind("<Button-5>", self._wheel)

    def set(self, first, last):
        """Tk's scroll protocol: the visible fraction, as two strings."""
        try:
            first, last = float(first), float(last)
        except (TypeError, ValueError):
            return
        first = clamp(first)
        last = clamp(last, first, 1.0)
        if abs(first - self._first) < 1e-4 and abs(last - self._last) < 1e-4:
            return
        self._first, self._last = first, last
        # A rail over content that already fits is a lie: hide it and stop
        # accepting clicks, instead of showing a thumb that moves nothing.
        self._full = (self._last - self._first) >= 0.999
        self.configure(cursor="arrow" if self._full else "hand2",
                       width=1 if self._full else self.w)
        self._draw()

    def _track(self):
        # A canvas that is still one pixel high before its first Configure
        # must not draw an inverted track; the thumb keeps a real length.
        h = max(40, self.winfo_height())
        top, bottom = 4.0, h - 4.0
        return top, bottom

    def _thumb(self):
        top, bottom = self._track()
        span = max(1.0, bottom - top)
        y1 = top + span * self._first
        y2 = top + span * self._last
        if y2 - y1 < 24.0:
            middle = (y1 + y2) / 2.0
            y1, y2 = middle - 12.0, middle + 12.0
        return max(top, y1), min(bottom, y2)

    def _draw(self, hover=False):
        if not self.winfo_exists():
            return
        self.delete("all")
        if self._full:
            return
        w = self.w or self.winfo_width()
        x = w / 2.0
        top, bottom = self._track()
        rounded(self, x - 2, top, x + 2, bottom, 4,
                fill=mix(_theme.STAGE, _theme.LINE, 0.80), outline="")
        y1, y2 = self._thumb()
        # A rail that has to be found is not quiet, it is invisible: the
        # rest thumb carries enough copper to read against the page, and
        # hover still takes it to the full accent.
        tone = _theme.ACCENT if hover or self._drag is not None else _theme.SCROLL_THUMB
        rounded(self, x - 3, y1, x + 3, y2, 6, fill=tone, outline="")

    def _press(self, event):
        if self._full:
            return
        y1, y2 = self._thumb()
        if y1 <= event.y <= y2:
            self._drag = event.y
            self._drag_from = self._first
            self._draw()
            return
        top, bottom = self._track()
        ratio = clamp((event.y - top) / max(1.0, bottom - top))
        self.command("moveto", ratio)
        self._draw()

    def _move(self, event):
        if self._full or self._drag is None:
            return
        top, bottom = self._track()
        span = max(1.0, bottom - top)
        fraction = self._drag_from + (event.y - self._drag) / span
        self.command("moveto", clamp(fraction, 0.0, 1.0 - (self._last - self._first)))
        self._draw()

    def _release(self, _event):
        self._drag = None
        self._draw()

    def _wheel(self, event):
        if self._full:
            return "break"
        if getattr(event, "num", None) == 4:
            step = -1
        elif getattr(event, "num", None) == 5:
            step = 1
        else:
            step = -1 if event.delta > 0 else 1
        self.command("scroll", str(3 * step), "units")
        return "break"


class IconSlot(tk.Canvas):
    """A square slot with one icon centred in it.

    The slot owns both halves of the geometry, so a small icon cannot be
    drawn from the corner again: its canvas and its centre come from the
    same size, with one pixel of breathing room for the stroke.
    """

    def __init__(self, master, name, *, size=13, pad=1, color=_UNSET,
                 bg=_UNSET, stroke=1.4):
        self.size = size
        self.pad = pad
        self.box = size + 2 * pad
        color = _theme.DIM if color is _UNSET else color
        bg = _theme.SURFACE if bg is _UNSET else bg
        super().__init__(master, width=self.box, height=self.box, bg=bg,
                         highlightthickness=0, bd=0)
        icon(self, name, self.box / 2.0, self.box / 2.0, size=size,
             color=color, width=stroke)


# The chart widgets live in their own module.
from .ui_charts import *  # noqa: E402,F401,F403
