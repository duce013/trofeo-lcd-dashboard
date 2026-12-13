"""Draws the Duce logo (rounded "D" monogram, violet gradient + glow, white slash) -> dash/duce.ico + dash/duce.png.

Colors follow the app's violet palette. Re-run after changing colors/shape: python tools/make_logo.py
"""
import os

from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dash")
S = 1024  # draw big, downscale for crisp small icons
CARD, EDGE, ACC, LIGHT, WHITE = (12, 8, 18, 255), (51, 32, 75, 255), (180, 107, 255), (233, 214, 255), (234, 252, 255, 255)


def d_mask(outer, inner):
    """A rounded D: straight left side, half circle on the right; inner hole cut out."""
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    for (x0, y0, x1, y1), v in ((outer, 255), (inner, 0)):
        rx = (x1 - x0) * 45 // 100  # right side is a half ellipse; the left stays straight
        d.rectangle((x0, y0, x1 - rx, y1), fill=v)
        d.ellipse((x1 - 2 * rx, y0, x1, y1), fill=v)
    return m


def gradient():
    """Violet at the top fading to a light lilac at the bottom."""
    g = Image.new("RGBA", (S, S))
    px = g.load()
    for y in range(S):
        t = y / (S - 1)
        c = tuple(round(a + (b - a) * t) for a, b in zip(ACC, LIGHT))
        for x in range(S):
            px[x, y] = c + (255,)
    return g


def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((40, 40, S - 40, S - 40), radius=210, fill=CARD, outline=EDGE, width=16)

    mask = d_mask((292, 252, 772, 772), (414, 374, 650, 650))
    cut = ImageDraw.Draw(mask)
    cut.polygon([(200, 735), (282, 735), (860, 275), (778, 275)], fill=0)  # diagonal slash through the D
    letter = gradient()
    letter.putalpha(mask)
    glow = Image.new("RGBA", (S, S), ACC + (255,))
    glow.putalpha(mask.filter(ImageFilter.GaussianBlur(42)).point(lambda v: v * 3 // 4))
    img = Image.alpha_composite(img, glow)
    img = Image.alpha_composite(img, letter)

    d = ImageDraw.Draw(img)
    d.polygon([(262, 722), (292, 722), (842, 285), (812, 285)], fill=WHITE)  # bright shard in the slash
    d.ellipse((712, 168, 772, 228), fill=ACC + (255,))  # small accent dot
    return img


if __name__ == "__main__":
    img = draw()
    img.resize((512, 512), Image.LANCZOS).save(os.path.join(OUT, "duce.png"))
    img.save(os.path.join(OUT, "duce.ico"), sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    check = Image.open(os.path.join(OUT, "duce.ico"))
    assert (256, 256) in check.info.get("sizes", {(256, 256)}), check.info
    print("logo written to", OUT)
