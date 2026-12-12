"""Line icons drawn from canvas primitives, so they look the same in the Tk window and in the
image renderer (PilCanvas). Each draws inside an s x s box at (x, y) with stroke color c."""
from __future__ import annotations


def _w(s):
    return max(2, round(s / 11))


def memory(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x, y + s * .25, x + s, y + s * .7, outline=c, width=w)
    for i in range(3):  # chips
        cx = x + s * (.14 + i * .27)
        cv.create_rectangle(cx, y + s * .36, cx + s * .18, y + s * .58, fill=c, width=0)
    for i in range(5):  # pins
        px = x + s * (.1 + i * .2)
        cv.create_line(px, y + s * .7, px, y + s * .85, fill=c, width=w)


def cpu(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x + s * .2, y + s * .2, x + s * .8, y + s * .8, outline=c, width=w)
    cv.create_rectangle(x + s * .38, y + s * .38, x + s * .62, y + s * .62, fill=c, width=0)
    for t in (.35, .5, .65):
        cv.create_line(x + s * t, y, x + s * t, y + s * .2, fill=c, width=w)
        cv.create_line(x + s * t, y + s * .8, x + s * t, y + s, fill=c, width=w)
        cv.create_line(x, y + s * t, x + s * .2, y + s * t, fill=c, width=w)
        cv.create_line(x + s * .8, y + s * t, x + s, y + s * t, fill=c, width=w)


def gpu(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x, y + s * .22, x + s, y + s * .78, outline=c, width=w)
    cv.create_oval(x + s * .42, y + s * .32, x + s * .78, y + s * .68, outline=c, width=w)
    cv.create_line(x + s * .12, y + s * .4, x + s * .3, y + s * .4, fill=c, width=w)
    cv.create_line(x + s * .12, y + s * .6, x + s * .3, y + s * .6, fill=c, width=w)
    cv.create_line(x + s * .15, y + s * .78, x + s * .15, y + s * .92, fill=c, width=w)


def fan(cv, x, y, s, c):
    w = _w(s)
    cv.create_oval(x + s * .05, y + s * .05, x + s * .95, y + s * .95, outline=c, width=w)
    for a in (0, 120, 240):  # three blades
        cv.create_arc(x + s * .22, y + s * .22, x + s * .78, y + s * .78, start=a, extent=70, outline=c, width=w)
    cv.create_oval(x + s * .43, y + s * .43, x + s * .57, y + s * .57, fill=c, width=0)


def disk(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x + s * .05, y + s * .25, x + s * .95, y + s * .75, outline=c, width=w)
    cv.create_line(x + s * .05, y + s * .55, x + s * .95, y + s * .55, fill=c, width=w)
    cv.create_oval(x + s * .72, y + s * .6, x + s * .84, y + s * .7, fill=c, width=0)


def net(cv, x, y, s, c):
    w = _w(s)
    for ax, down in ((x + s * .3, True), (x + s * .7, False)):
        top, bot = y + s * .1, y + s * .9
        cv.create_line(ax, top, ax, bot, fill=c, width=w)
        tip, base = (bot, bot - s * .25) if down else (top, top + s * .25)
        cv.create_line(ax - s * .17, base, ax, tip, ax + s * .17, base, fill=c, width=w)


def graph(cv, x, y, s, c):
    w = _w(s)
    cv.create_line(x, y + s * .95, x + s, y + s * .95, fill=c, width=w)
    cv.create_line(x + s * .05, y + s * .75, x + s * .3, y + s * .45, x + s * .55, y + s * .62,
                   x + s * .95, y + s * .12, fill=c, width=w)


def clock(cv, x, y, s, c):
    w = _w(s)
    cv.create_oval(x + s * .05, y + s * .05, x + s * .95, y + s * .95, outline=c, width=w)
    cv.create_line(x + s * .5, y + s * .5, x + s * .5, y + s * .22, fill=c, width=w)
    cv.create_line(x + s * .5, y + s * .5, x + s * .72, y + s * .6, fill=c, width=w)


def cloud(cv, x, y, s, c):
    w = _w(s)
    cv.create_oval(x + s * .55, y + s * .02, x + s * .95, y + s * .42, outline=c, width=w)  # sun
    cv.create_arc(x + s * .05, y + s * .38, x + s * .45, y + s * .85, start=90, extent=180, outline=c, width=w)
    cv.create_arc(x + s * .25, y + s * .2, x + s * .75, y + s * .7, start=0, extent=180, outline=c, width=w)
    cv.create_arc(x + s * .55, y + s * .4, x + s * .95, y + s * .85, start=270, extent=180, outline=c, width=w)
    cv.create_line(x + s * .25, y + s * .85, x + s * .75, y + s * .85, fill=c, width=w)


def video(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x, y + s * .2, x + s, y + s * .8, outline=c, width=w)
    cv.create_polygon(x + s * .4, y + s * .35, x + s * .4, y + s * .65, x + s * .66, y + s * .5, fill=c, outline=c)


def notes(cv, x, y, s, c):
    w = _w(s)
    cv.create_rectangle(x + s * .15, y + s * .05, x + s * .85, y + s * .95, outline=c, width=w)
    for t in (.3, .5, .7):
        cv.create_line(x + s * .3, y + s * t, x + s * .7, y + s * t, fill=c, width=w)


def spark(cv, x, y, s, c):  # Claude
    w = _w(s)
    m = (x + s / 2, y + s / 2)
    for dx, dy in ((0, .45), (.45, 0), (.32, .32), (.32, -.32)):
        cv.create_line(m[0] - s * dx, m[1] - s * dy, m[0] + s * dx, m[1] + s * dy, fill=c, width=w)


ICONS = {"memory": memory, "cpu": cpu, "gpu": gpu, "fan": fan, "disk": disk, "net": net, "graph": graph,
         "clock": clock, "cloud": cloud, "video": video, "notes": notes, "claude": spark}


def draw(cv, name, x, y, s, c):
    fn = ICONS.get(name)
    if fn:
        fn(cv, x, y, s, c)


def for_device(name: str, rows) -> str:
    """Pick an icon for a hardware block from its name and readings."""
    n = name.lower()
    if n == "drives" or (len(rows) == 1 and rows[0][0] == "Temperature"):
        return "disk"
    if any(k in n for k in ("radeon", "geforce", "rtx", "gtx", " arc", "gpu")):
        return "gpu"
    if all(label.startswith("Fan") for label, _, _ in rows):
        return "fan"
    return "cpu"


if __name__ == "__main__":
    import sys
    sys.path.insert(0, ".")
    from pil_canvas import PilCanvas
    cv = PilCanvas(len(ICONS) * 40 + 10, 50, "#03070a")
    cv.delete("all")
    for i, n in enumerate(ICONS):
        draw(cv, n, 10 + i * 40, 10, 28, "#2ee6f2")
    assert sum(v > 100 for v in cv.img.convert("L").tobytes()) > 200, "icons should draw something"
    assert for_device("AMD Radeon RX 6800", [("Load", "1%", 1)]) == "gpu"
    assert for_device("Nuvoton NCT6796D-R", [("Fan #1", "1 RPM", None)]) == "fan"
    assert for_device("Drives", [("x", "1", None)]) == "disk"
    cv.img.save(sys.argv[1] if len(sys.argv) > 1 else "icons.png")
    print("icons ok")
