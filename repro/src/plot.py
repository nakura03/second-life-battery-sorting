"""A very small Pillow-based plotting layer (no matplotlib in this runtime).

Only what the report needs: axes with ticks and grid, scatter, line, bars,
annotations and a title.  All coordinates are data coordinates.
"""

from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFont

# Try a handful of common system fonts so the plotting layer works on Windows,
# Linux and macOS.  Missing fonts fall back to Pillow's bitmap default.
_FONT_CANDIDATES = [
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf",
     "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
]
FONT, FONT_B = next(((a, b) for a, b in _FONT_CANDIDATES
                     if os.path.exists(a) and os.path.exists(b)),
                    (None, None))

PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b",
           "#17becf", "#e377c2", "#7f7f7f", "#bcbd22"]


def _font(size, bold=False):
    path = FONT_B if bold else FONT
    if path is None:
        return ImageFont.load_default()
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


class Axes:
    def __init__(self, img, draw, box, xlim, ylim, title="", xlabel="", ylabel="",
                 grid=True, xticks=None, xlabels=None, tsize=13, tsize_cat=12):
        self.img, self.d = img, draw
        self.x0, self.y0, self.x1, self.y1 = box
        self.xlim, self.ylim = xlim, ylim
        self.title, self.xlabel, self.ylabel = title, xlabel, ylabel
        self._setup(grid, xticks, xlabels, tsize, tsize_cat)

    def px(self, x):
        a, b = self.xlim
        return self.x0 + (x - a) / (b - a) * (self.x1 - self.x0) if b != a else self.x0

    def py(self, y):
        a, b = self.ylim
        return self.y1 - (y - a) / (b - a) * (self.y1 - self.y0) if b != a else self.y1

    @staticmethod
    def _nice(lim, n=5):
        a, b = lim
        if b == a:
            return [a]
        raw = (b - a) / n
        mag = 10 ** math.floor(math.log10(raw))
        step = min([m * mag for m in (1, 2, 2.5, 5, 10)],
                   key=lambda s: abs(s - raw))
        v = math.ceil(a / step) * step
        out = []
        while v <= b + 1e-9:
            r = round(v, 10)
            out.append(0.0 if abs(r) < 1e-12 else r)
            v += step
        return out

    def _setup(self, grid, xticks, xlabels, tsize, tsize_cat):
        f = _font(tsize)
        d = self.d
        yt = self._nice(self.ylim)
        xt = xticks if xticks is not None else self._nice(self.xlim)
        if grid:
            for t in xt:
                d.line([(self.px(t), self.y0), (self.px(t), self.y1)], fill="#ececec")
            for t in yt:
                d.line([(self.x0, self.py(t)), (self.x1, self.py(t))], fill="#ececec")
        d.line([(self.x0, self.y1), (self.x1, self.y1)], fill="#333333", width=2)
        d.line([(self.x0, self.y0), (self.x0, self.y1)], fill="#333333", width=2)
        for i, t in enumerate(xt):
            x = self.px(t)
            d.line([(x, self.y1), (x, self.y1 + 5)], fill="#333333")
            s = xlabels[i] if xlabels is not None else f"{t:g}"
            fc = _font(tsize_cat if xlabels is not None else tsize,
                       bold=xlabels is not None)
            w = d.textlength(s, font=fc)
            d.text((x - w / 2, self.y1 + 8), s, font=fc, fill="#222222")
        for t in yt:
            y = self.py(t)
            d.line([(self.x0 - 5, y), (self.x0, y)], fill="#333333")
            s = f"{t:g}"
            w = d.textlength(s, font=f)
            d.text((self.x0 - 8 - w, y - 8), s, font=f, fill="#222222")
        if self.title:
            ft = _font(16, True)
            w = d.textlength(self.title, font=ft)
            d.text(((self.x0 + self.x1) / 2 - w / 2, self.y0 - 36), self.title,
                   font=ft, fill="#111111")
        if self.xlabel:
            fx = _font(13)
            w = d.textlength(self.xlabel, font=fx)
            d.text(((self.x0 + self.x1) / 2 - w / 2, self.y1 + 34), self.xlabel,
                   font=fx, fill="#222222")
        if self.ylabel:
            fy = _font(13)
            tmp = Image.new("RGBA", (320, 26), (255, 255, 255, 0))
            td = ImageDraw.Draw(tmp)
            td.text((0, 0), self.ylabel, font=fy, fill="#222222")
            rot = tmp.rotate(90, expand=True)
            self.img.paste(rot, (int(self.x0 - 62), int((self.y0 + self.y1) / 2 - 160)), rot)

    # ---------------------------------------------------------------- marks
    def scatter(self, xs, ys, r=4, fill="#1f77b4", outline=None, width=1):
        for x, y in zip(xs, ys):
            X, Y = self.px(x), self.py(y)
            self.d.ellipse([X - r, Y - r, X + r, Y + r], fill=fill,
                           outline=outline, width=width)

    def line(self, xs, ys, fill="#d62728", width=2, dash=None):
        pts = [(self.px(x), self.py(y)) for x, y in zip(xs, ys)]
        if dash is None:
            self.d.line(pts, fill=fill, width=width)
            return
        for i in range(len(pts) - 1):
            (ax, ay), (bx, by) = pts[i], pts[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            if seg < 1e-9:
                continue
            k = 0.0
            while k < seg:
                k2 = min(k + dash[0], seg)
                self.d.line([(ax + (bx - ax) * k / seg, ay + (by - ay) * k / seg),
                             (ax + (bx - ax) * k2 / seg, ay + (by - ay) * k2 / seg)],
                            fill=fill, width=width)
                k = k2 + dash[1]

    def bar(self, xs, ys, width=0.35, fill="#1f77b4", outline="#444444"):
        for x, y in zip(xs, ys):
            X0, X1 = self.px(x - width / 2), self.px(x + width / 2)
            Y0 = self.py(0) if self.ylim[0] < 0 < self.ylim[1] else self.y1
            Y1 = self.py(y)
            self.d.rectangle([X0, min(Y0, Y1), X1, max(Y0, Y1)], fill=fill,
                             outline=outline)

    def text(self, x, y, s, size=13, fill="#111111", anchor="lb", bold=False):
        f = _font(size, bold)
        X, Y = self.px(x), self.py(y)
        w = self.d.textlength(s, font=f)
        if anchor[0] == "c":
            X -= w / 2
        elif anchor[0] == "r":
            X -= w
        if anchor[1] == "t":
            Y -= size
        elif anchor[1] == "b":
            Y -= 3
        self.d.text((X, Y), s, font=f, fill=fill)


def canvas(w=1000, h=650, bg="#ffffff"):
    img = Image.new("RGB", (w, h), bg)
    return img, ImageDraw.Draw(img)


def figure(w=1000, h=650, box=(110, 80, 950, 560), xlim=(0, 1), ylim=(0, 1),
           title="", xlabel="", ylabel="", grid=True, xticks=None, xlabels=None,
           bg="#ffffff", tsize_cat=13):
    img, d = canvas(w, h, bg)
    ax = Axes(img, d, box, xlim, ylim, title, xlabel, ylabel, grid, xticks, xlabels,
              tsize_cat=tsize_cat)
    return img, ax


def legend(img, entries, xy=(0, 0), size=13, sw=16):
    d = ImageDraw.Draw(img)
    f = _font(size)
    x, y = xy
    for label, colour in entries:
        d.rectangle([x, y + 4, x + sw, y + 4 + sw - 6], fill=colour, outline="#666666")
        d.text((x + sw + 8, y), label, font=f, fill="#111111")
        y += sw + 9
    return img
