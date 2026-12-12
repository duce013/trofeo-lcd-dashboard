"""A tiny stand-in for tkinter.Canvas that draws into a PIL image.

Implements only the calls lcd_dashboard makes, with Tk's coordinates and angle conventions,
so the same section-drawing code renders the 9.16" Tk window and the 5.5" USB frames.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

PT_TO_PX = 96 / 72  # Tk sizes fonts in points at 96 dpi
_ANCHOR = {"nw": "la", "n": "ma", "ne": "ra", "w": "lm", "center": "mm", "e": "rm",
           "sw": "ld", "s": "md", "se": "rd"}
_fonts: dict = {}


def _font(family: str, size: int, weight: str):
    key = (family, size, weight)
    if key not in _fonts:
        try:
            f = ImageFont.truetype(f"{family.replace(' ', '').lower()}.ttf", round(size * PT_TO_PX))
            if weight == "bold":
                try:
                    f.set_variation_by_name("Bold")  # Bahnschrift is a variable font
                except (OSError, ValueError):
                    pass
        except OSError:
            f = ImageFont.load_default(round(size * PT_TO_PX))
        _fonts[key] = f
    return _fonts[key]


def _pairs(coords):
    return [(coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2)]


class PilCanvas:
    def __init__(self, w: int, h: int, bg="#000000"):
        self.w, self.h, self.bg = w, h, bg
        self.img = Image.new("RGB", (w, h), bg)
        self.d = ImageDraw.Draw(self.img)
        self._bbox: dict[int, tuple] = {}
        self._next = 1

    # Tk housekeeping that has no meaning here
    def pack(self, *a, **k):
        pass

    def configure(self, bg=None, **_):
        if bg:
            self.bg = bg

    def delete(self, _tag="all"):
        self.d.rectangle((0, 0, self.w, self.h), fill=self.bg)
        self._bbox.clear()

    def _id(self, box):
        i = self._next
        self._next += 1
        self._bbox[i] = box
        return i

    def bbox(self, item):
        return self._bbox.get(item) or (0, 0, 0, 0)

    def create_text(self, x, y, text="", fill="#fff", font=("Bahnschrift", 12, "normal"), anchor="nw", width=0):
        f = _font(*font)
        text = str(text)
        if width:
            text = self._wrap(text, f, width)
        a = _ANCHOR.get(anchor, "la")
        if "\n" in text:
            a = a[0] + "a"  # multiline text only takes top anchors
        self.d.multiline_text((x, y), text, font=f, fill=fill, anchor=a, spacing=4)
        return self._id(self.d.multiline_textbbox((x, y), text, font=f, anchor=a, spacing=4))

    @staticmethod
    def _wrap(text, f, width):
        out = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                trial = f"{line} {word}".strip()
                if f.getlength(trial) <= width or not line:
                    line = trial
                else:
                    out.append(line)
                    line = word
            out.append(line)
        return "\n".join(out)

    def create_rectangle(self, x0, y0, x1, y1, fill=None, outline=None, width=0):
        if x1 >= x0 and y1 >= y0:
            self.d.rectangle((x0, y0, x1, y1), fill=fill, outline=outline, width=width or 0)
        return self._id((x0, y0, x1, y1))

    def create_polygon(self, *coords, fill=None, outline=None, width=1):
        pts = _pairs(coords[0] if len(coords) == 1 else coords)
        self.d.polygon(pts, fill=fill, outline=outline, width=width)
        return self._id(None)

    def create_line(self, *coords, fill="#fff", width=1):
        pts = _pairs(coords[0] if len(coords) == 1 else coords)
        self.d.line(pts, fill=fill, width=width, joint="curve")
        return self._id(None)

    @staticmethod
    def _grow(box, width):
        g = width / 2  # Tk centres the outline on the box edge, PIL draws it inward
        x0, y0, x1, y1 = box
        return (x0 - g, y0 - g, x1 + g, y1 + g)

    def create_oval(self, x0, y0, x1, y1, outline="#fff", width=1, fill=None):
        self.d.ellipse(self._grow((x0, y0, x1, y1), width), outline=outline, width=width, fill=fill)
        return self._id((x0, y0, x1, y1))

    def create_arc(self, x0, y0, x1, y1, start=0, extent=90, style=None, outline="#fff", width=1):
        # Tk: degrees counter-clockwise from 3 o'clock; PIL: clockwise from 3 o'clock
        a, b = (-start, -(start + extent)) if extent < 0 else (-(start + extent), -start)
        self.d.arc(self._grow((x0, y0, x1, y1), width), a, b, fill=outline, width=width)
        return self._id((x0, y0, x1, y1))


if __name__ == "__main__":
    c = PilCanvas(200, 100, "#000000")
    c.delete("all")
    t = c.create_text(10, 10, "hello world wraps here", "#ffffff", ("Bahnschrift", 12, "bold"), "nw", 60)
    x0, y0, x1, y1 = c.bbox(t)
    assert x0 >= 9 and x1 <= 75 and y1 - y0 > 30, c.bbox(t)  # wrapped onto several lines
    c.create_arc(50, 20, 90, 60, start=90, extent=-90, outline="#2ee6f2", width=6)
    assert c.img.getpixel((80, 23))[1] > 100, "arc should start at 12 o'clock and run clockwise"
    assert c.img.getpixel((58, 23))[1] < 50, "nothing counter-clockwise of 12 o'clock"
    print("pil canvas ok")
