"""Full-screen dashboard on the Trofeo LCD — vertical (462x1920) or horizontal (1920x462).

Sections (RAM, hardware, media, Claude, notes), their order, colors and the media file all come
from custom.json, which the settings window edits; changes show up within one refresh.
Vertical: sections stack top to bottom. Horizontal: they sit side by side and the hardware card
wraps into columns. Either way the media section takes whatever space is left.
"""
from __future__ import annotations

import ctypes
import json
import os
import time
import tkinter as tk

import mss
import psutil

import claude_info
import hw_info
import icons
import media
import stats

REFRESH_MS = 2000
PROC_EVERY_S = 6
PANEL_SIZES = ((462, 1920), (1920, 462))
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "TrofeoLCD")
CUSTOM_PATH = os.path.join(DATA_DIR, "custom.json")
DEVICES_PATH = os.path.join(DATA_DIR, "devices.json")  # read by the settings window
GAP = 18
MARGIN = 12

# Defaults matched to the user's build: white ROG case, ice-cyan fan rings, dark interior.
DEFAULT_THEME = {"bg": "#03070a", "card": "#071015", "fg": "#eafcff", "dim": "#6b8a93",
                 "accent": "#2ee6f2", "edge": "#12434b", "track": "#0e232a",
                 "warn": "#ffb547", "bad": "#ff3b5c"}
SECTIONS = ["clock", "ram", "hw", "graphs", "net", "disks", "media", "claude", "notes"]
DEFAULTS = {"order": SECTIONS,
            "show": {"clock": True, "ram": True, "hw": True, "graphs": False, "net": True, "disks": False,
                     "media": True, "claude": False, "notes": False},
            "processes": 8, "hidden_devices": [], "media": {"path": "", "fit": "cover", "mode": "section"}, "panel_bg": "glass",
            "theme": DEFAULT_THEME, "title": "", "items": [], "notes_height": 300,
            "orientation": "auto", "city": "", "frame": "chamfer", "gap": GAP}
# The 5.5" USB panel (960x540) has its own settings file; it draws as an image, not a window.
SMALL_PATH = os.path.join(DATA_DIR, "custom_small.json")
SMALL_DEFAULTS = {"processes": 5, "orientation": "landscape", "flip": False}
# The Turing Smart Screen 3.5" (320x480, serial). Its link is slow, so video starts off.
TURING_PATH = os.path.join(DATA_DIR, "custom_turing.json")
TURING_DEFAULTS = {"processes": 3, "orientation": "portrait", "flip": False,
                   "show": {"ram": True, "hw": True, "media": False, "claude": False, "notes": False}}
FONT, FONT_NUM = "Bahnschrift", "Bahnschrift"
CHAMFER = 16
RAM_W = 440        # horizontal layout: fixed column widths
HW_COL_W = 300
CLAUDE_SIZE = 560  # vertical height / horizontal width
PROC_ROW = 34
RAM_HEAD = 334     # ring + numbers + "PROCESSES" header


def load_custom(path: str | None = None) -> dict:
    """A screen's settings file merged over DEFAULTS; a broken file falls back to defaults plus an error note."""
    path = path or CUSTOM_PATH
    cfg = json.loads(json.dumps(DEFAULTS))
    extra = {SMALL_PATH: SMALL_DEFAULTS, TURING_PATH: TURING_DEFAULTS}.get(path)
    if extra:
        cfg.update(json.loads(json.dumps(extra)))
    try:
        with open(path, encoding="utf-8-sig") as f:
            user = json.load(f)
    except FileNotFoundError:
        return cfg
    except (OSError, ValueError) as e:
        cfg["error"] = f"{os.path.basename(path)}: {e}"
        return cfg
    if not isinstance(user, dict):
        return cfg
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    for k in SECTIONS:  # older files used show_ram / show_hw / show_claude
        if f"show_{k}" in user:
            cfg["show"][k] = bool(user[f"show_{k}"])
    order = [s for s in cfg["order"] if s in SECTIONS]
    for i, s in enumerate(SECTIONS):  # sections added in a newer version go to their default spot
        if s not in order:
            order.insert(min(i, len(order)), s)
    cfg["order"] = order
    return cfg


def find_panel():
    with (mss.MSS if hasattr(mss, "MSS") else mss.mss)() as s:
        for m in s.monitors[1:]:
            if (m["width"], m["height"]) in PANEL_SIZES:
                return m
    return None


def fmt_tokens(n):
    if n is None:
        return "--"
    return f"{n / 1e6:.2f}M" if n >= 1e6 else f"{n / 1e3:.0f}K" if n >= 1e3 else str(n)


def device_height(rows):
    return 48 + sum(28 + (10 if pct is not None else 0) for _, _, pct in rows)


def flow_columns(devices, col_h):
    """Split hardware devices into columns no taller than col_h (a device never splits)."""
    cols, cur, used = [], [], 0
    for dev in devices:
        h = device_height(dev[1])
        if cur and used + h > col_h:
            cols.append(cur)
            cur, used = [], 0
        cur.append(dev)
        used += h
    if cur:
        cols.append(cur)
    return cols


FRAMES = ("chamfer", "rounded", "line", "none")


def rounded_rect(x0, y0, x1, y1, r, steps=6):
    """Polygon points for a rounded rectangle (plain polygons work in both Tk and PilCanvas)."""
    import math
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(steps + 1):
            a = math.radians(a0 + 90 * i / steps)
            pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
    return pts


MIN_COL_W = 220


def merge_drives(devices):
    """Fold every temperature-only device (the disks) into one compact DRIVES block."""
    drives, rest = [], []
    for name, rows in devices:
        if len(rows) == 1 and rows[0][0] == "Temperature":
            short = " ".join(w.split("-")[0] for w in name.replace("_", " ").split()[:2])[:14]
            drives.append((short, rows[0][1], None))
        else:
            rest.append((name, rows))
    return rest + [("Drives", drives)] if len(drives) > 1 else devices


def fit_columns(devices, width, col_h):
    """Columns that fit width without overlap: merge the disks if needed, then drop what's left over."""
    max_cols = max(1, int(width // MIN_COL_W))
    cols = flow_columns(devices, col_h)
    if len(cols) > max_cols:
        cols = flow_columns(merge_drives(devices), col_h)
    return cols[:max_cols]


class Dashboard:
    frame, gap = "chamfer", GAP  # per-screen settings, refreshed by draw_frame()
    panels, overlay = None, None  # set only while drawing sections over a full-screen video
    boxes: dict = {}

    def __init__(self, root, mon):
        self.root = root
        self.mon = None
        root.overrideredirect(True)
        self.c = tk.Canvas(root, highlightthickness=0)
        self.c.pack()
        self.player = media.Player(root)
        self.procs, self.procs_at = [], 0.0
        self.t = dict(DEFAULT_THEME)
        self.devices_seen = None
        self.place(mon)
        root.bind("<Escape>", lambda e: root.destroy())
        self.tick()

    def place(self, mon):
        """(Re)fit the window to the panel display — it changes shape when the orientation flips."""
        key = (mon["left"], mon["top"], mon["width"], mon["height"])
        if key == self.mon:
            return
        self.mon = key
        self.w, self.h = mon["width"], mon["height"]
        self.root.geometry(f"{self.w}x{self.h}+{mon['left']}+{mon['top']}")
        self.c.configure(width=self.w, height=self.h)

    compact = False  # free layout: size sections as in the vertical layout, wherever they go

    @property
    def horizontal(self):
        return self.w > self.h and not self.compact

    def free_boxes(self, cfg):
        """Each shown section at its compact (vertical-layout) size; unmoved ones are stacked in
        columns from the top-left, wrapping when a column is full."""
        shown = [s for s in cfg["order"] if cfg["show"].get(s)]
        if video_behind(cfg):
            shown = [s for s in shown if s != "media"]
        self.compact = True
        try:
            bw = FREE_W
            out, x, y = [], MARGIN, MARGIN
            for s in shown:
                bh = round(bw * 9 / 16) + 28 if s == "media" else getattr(self, f"size_{s}")(cfg, bw - 4)
                bh = max(60, min(bh, self.h - 2 * MARGIN))
                if y + bh > self.h - MARGIN and y > MARGIN:
                    x, y = x + bw + self.gap, MARGIN
                out.append((s, (x, y, x + bw, y + bh)))
                y += bh + self.gap
            return out
        finally:
            self.compact = False

    # ── drawing helpers ────────────────────────────────────────────
    def level(self, pct):
        return self.t["accent"] if pct < 60 else self.t["warn"] if pct < 85 else self.t["bad"]

    def text(self, x, y, s, size, color=None, weight="normal", anchor="nw", wrap=0):
        return self.c.create_text(x, y, text=s, fill=color or self.t["fg"], font=(FONT, size, weight),
                                  anchor=anchor, width=wrap)

    def bar(self, x0, x1, y, pct, color, h=6):
        self.c.create_rectangle(x0, y, x1, y + h, fill=self.t["track"], width=0)
        end = x0 + (x1 - x0) * min(max(pct, 0), 100) / 100
        if end > x0:
            self.c.create_rectangle(x0, y, end, y + h, fill=color, width=0)
            self.c.create_rectangle(end - 3, y - 2, end, y + h + 2, fill=self.t["fg"], width=0)  # LED-like tip

    def card(self, box, title="", icon=None):
        """A section's panel in the chosen frame style:
        chamfer (angular, accent corner ticks) · rounded · line (title + underline only) · none."""
        x0, y0, x1, y1 = box
        c, a, style = CHAMFER, self.t["accent"], getattr(self, "frame", "chamfer")
        over_video = self.panels is not None  # panels are filled later, see-through, over the video
        fill = None if over_video else self.t["card"]
        if style == "chamfer":
            pts = [x0 + c, y0, x1, y0, x1, y1 - c, x1 - c, y1, x0, y1, x0, y0 + c]
        elif style == "rounded":
            pts = rounded_rect(x0, y0, x1, y1, 18)
        else:
            pts = [x0, y0, x1, y0, x1, y1, x0, y1]
        if over_video and title:
            self.panels.append(pts)
        if style == "chamfer":
            self.c.create_polygon(pts, fill=fill, outline=self.t["edge"], width=1)
            self.c.create_line(x0, y0 + c + 28, x0, y0 + c, x0 + c, y0, x0 + c + 28, y0, fill=a, width=2)
            self.c.create_line(x1, y1 - c - 28, x1, y1 - c, x1 - c, y1, x1 - c - 28, y1, fill=a, width=2)
        elif style == "rounded":
            self.c.create_polygon(pts, fill=fill, outline=self.t["edge"], width=1)
        elif style == "line" and title:
            self.c.create_line(x0 + 16, y0 + 48, x1 - 16, y0 + 48, fill=self.t["edge"], width=1)
        if title and icon:
            icons.draw(self.c, icon, x0 + 16, y0 + 18, 22, a)
            self.text(x0 + 48, y0 + 18, title, 15, weight="bold")
        elif title:
            self.c.create_rectangle(x0 + 16, y0 + 22, x0 + 20, y0 + 40, fill=a, width=0)
            self.text(x0 + 30, y0 + 18, title, 15, weight="bold")

    def spark(self, x0, y0, x1, y1, values, vmax, color):
        """Line graph of the last values, newest on the right, with a faint baseline."""
        self.c.create_line(x0, y1, x1, y1, fill=self.t["edge"], width=1)
        pts = values[-stats.HISTORY:]
        if len(pts) < 2:
            return
        top = max(vmax, max(pts)) or 1
        step = (x1 - x0) / (stats.HISTORY - 1)
        start = x1 - step * (len(pts) - 1)
        coords = []
        for i, v in enumerate(pts):
            coords += [start + i * step, y1 - (y1 - y0) * min(v, top) / top]
        self.c.create_line(*coords, fill=color, width=2)

    def ring(self, cx, cy, r, pct, color, width=14):
        box = (cx - r, cy - r, cx + r, cy + r)
        self.c.create_oval(*box, outline=self.t["track"], width=width)
        if pct > 0:
            self.c.create_arc(*box, start=90, extent=-3.6 * min(pct, 99.9), style=tk.ARC, outline=color, width=width)

    def kv(self, x, y, label, value):
        self.text(x, y, label, 11, self.t["dim"])
        self.text(x, y + 18, value, 20)

    # ── section sizes along the stacking axis ───────────────────────
    def size_ram(self, cfg, cross):
        if self.horizontal:
            return RAM_W
        return RAM_HEAD + PROC_ROW * max(0, int(cfg["processes"]))

    def hw_devices(self, cfg):
        devices, err = hw_info.snapshot()
        names = [n for n, _ in devices]
        if names and names != self.devices_seen:  # let the settings window list them
            self.devices_seen = names
            try:
                with open(DEVICES_PATH, "w", encoding="utf-8") as f:
                    json.dump(names, f, ensure_ascii=False)
            except OSError:
                pass
        hidden = set(cfg["hidden_devices"])
        return [(n, r) for n, r in devices if n not in hidden], err

    def size_hw(self, cfg, cross):
        devices, err = self.hw_devices(cfg)
        if self.horizontal:
            if err or not devices:
                return HW_COL_W + 32
            return 32 + HW_COL_W * len(flow_columns(devices, cross - 80))
        if err or not devices:
            return 120
        return 64 + sum(device_height(r) for _, r in devices)

    def size_claude(self, cfg, cross):
        return CLAUDE_SIZE if not self.horizontal else 420

    def size_notes(self, cfg, cross):
        return int(cfg["notes_height"])

    # ── sections: draw inside box = (x0, y0, x1, y1) ────────────────
    def draw_ram(self, box, cfg):
        x0, y0, x1, y1 = box
        vm = psutil.virtual_memory()
        gb = 1024 ** 3
        self.card(box, "MEMORY", "memory")
        col = self.level(vm.percent)
        cx, cy = x0 + 112, y0 + 160
        self.ring(cx, cy, 92, vm.percent, col)
        self.text(cx, cy - 6, f"{vm.percent:.0f}", 54, weight="bold", anchor="center")
        self.text(cx, cy + 36, "% USED", 11, self.t["dim"], anchor="center")
        self.kv(x0 + 244, y0 + 82, "USED", f"{vm.used / gb:.1f} GB")
        self.kv(x0 + 244, y0 + 142, "FREE", f"{vm.available / gb:.1f} GB")
        self.kv(x0 + 244, y0 + 202, "TOTAL", f"{vm.total / gb:.1f} GB")
        fits = max(0, (y1 - y0 - RAM_HEAD) // PROC_ROW)
        n = min(max(0, int(cfg["processes"])), fits)
        if not n:
            return
        if time.time() - self.procs_at > PROC_EVERY_S:
            self.procs = self.top_procs(15)
            self.procs_at = time.time()
        L, R = x0 + 16, x1 - 16
        yy = y0 + 290
        self.text(L, yy, "PROCESSES", 12, self.t["accent"])
        self.c.create_line(L + 102, yy + 10, R, yy + 10, fill=self.t["edge"])
        yy += 34
        top = self.procs[0][1] if self.procs else 1
        for name, rss in self.procs[:n]:
            self.text(L, yy, name.removesuffix(".exe")[:24], 13)
            self.text(R, yy, f"{rss / gb:.2f} GB", 13, self.t["dim"], anchor="ne")
            self.c.create_rectangle(L, yy + 24, L + (R - L) * rss / top, yy + 26, fill=self.t["edge"], width=0)
            yy += PROC_ROW

    @staticmethod
    def top_procs(n):
        agg = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            mi = p.info.get("memory_info")
            if mi and p.info.get("name"):
                agg[p.info["name"]] = agg.get(p.info["name"], 0) + mi.rss
        return sorted(agg.items(), key=lambda kv: -kv[1])[:n]

    def draw_hw(self, box, cfg):
        x0, y0, x1, y1 = box
        devices, err = self.hw_devices(cfg)
        self.card(box, "HARDWARE", "cpu")
        if err or not devices:
            self.text(x0 + 16, y0 + 64, err or "Reading sensors…", 13,
                      self.t["bad"] if err else self.t["dim"], wrap=x1 - x0 - 32)
            return
        if self.horizontal:
            cols = fit_columns(devices, x1 - x0 - 32, y1 - y0 - 80)
        else:  # vertical: merge the disks when the card was squeezed by the sections around it
            fits = 64 + sum(device_height(r) for _, r in devices) <= y1 - y0
            cols = [devices if fits else merge_drives(devices)]
        col_w = (x1 - x0 - 32) / len(cols)
        chars = max(10, int(col_w / 9.5))  # rough Bahnschrift 12-13pt width, keeps label and value apart
        for i, col in enumerate(cols):
            L = x0 + 16 + i * col_w
            R = L + col_w - (16 if len(cols) > 1 else 0)
            yy = y0 + 64
            for name, rows in col:
                icons.draw(self.c, icons.for_device(name, rows), L, yy, 16, self.t["accent"])
                self.text(L + 24, yy, name[:chars - 3].upper(), 12, self.t["accent"], "bold")
                yy += 22
                self.c.create_line(L, yy, R, yy, fill=self.t["edge"])
                yy += 10
                for label, val, pct in rows:
                    if yy > y1 - 30:
                        break
                    self.text(L, yy, label[:max(6, chars - len(val) - 2)], 13)
                    self.text(R, yy, val, 15, anchor="ne")
                    yy += 28
                    if pct is not None:
                        self.bar(L, R, yy - 4, pct, self.level(pct), h=4)
                        yy += 10
                yy += 16

    # ── clock + weather ─────────────────────────────────────────────
    def size_clock(self, cfg, cross):
        return 300 if self.horizontal else 190

    def draw_clock(self, box, cfg):
        x0, y0, x1, y1 = box
        L, R = x0 + 16, x1 - 16
        self.card(box, time.strftime("%A").upper(), "clock")
        self.text(L, y0 + 52, time.strftime("%H:%M"), 48, weight="bold")
        self.text(L + 4, y0 + 124, time.strftime("%d %B %Y"), 13, self.t["dim"])
        city = (cfg.get("city") or "").strip()
        w = stats.weather(city) if city else {}
        if self.horizontal:  # weather goes under the date
            wx, wy = L, y0 + 160
        else:                # weather sits on the right of the time
            wx, wy = max(L + 200, R - 170), y0 + 62
        if not city:
            self.text(wx, wy, "Set a city in Settings", 11, self.t["dim"])
        elif "temp" in w:
            icons.draw(self.c, "cloud", wx, wy, 30, self.t["accent"])
            self.text(wx + 40, wy - 4, f"{w['temp']:.0f}°C", 26, weight="bold")
            self.text(wx, wy + 40, f"{w['text']}", 12, self.t["dim"])
            self.text(wx, wy + 60, f"{w['city']} · {w['hum']:.0f}% · {w['wind']:.0f} km/h"[:30], 11, self.t["dim"])
        else:
            self.text(wx, wy, w.get("error", "Loading weather…")[:28], 11, self.t["dim"])

    # ── network ─────────────────────────────────────────────────────
    def size_net(self, cfg, cross):
        return 320 if self.horizontal else 190

    def draw_net(self, box, cfg):
        x0, y0, x1, y1 = box
        L, R = x0 + 16, x1 - 16
        self.card(box, "NETWORK", "net")
        now = stats.now()
        down, up = now.get("down", 0), now.get("up", 0)
        narrow = R - L < 260  # side by side needs room; otherwise stack upload under download
        ux, uy = (L, y0 + 112) if narrow else ((L + R) / 2, y0 + 56)
        self.text(L, y0 + 56, "DOWNLOAD", 11, self.t["dim"])
        self.text(L, y0 + 74, stats.fmt_rate(down), 20, weight="bold")
        self.text(ux, uy, "UPLOAD", 11, self.t["dim"])
        self.text(ux, uy + 18, stats.fmt_rate(up), 20, self.t["accent"], "bold")
        dh, uh = stats.history("down"), stats.history("up")
        top = max([1024 * 64] + dh + uh)  # never zoom in below 64 KB/s, or noise looks like traffic
        gy0, gy1 = (y0 + 172 if narrow else y0 + 116), y1 - 16
        self.spark(L, gy0, R, gy1, dh, top, self.t["fg"])
        self.spark(L, gy0, R, gy1, uh, top, self.t["accent"])

    # ── CPU / GPU history graphs ────────────────────────────────────
    def size_graphs(self, cfg, cross):
        return 380 if self.horizontal else 270

    def draw_graphs(self, box, cfg):
        x0, y0, x1, y1 = box
        L, R = x0 + 16, x1 - 16
        self.card(box, "ACTIVITY · 60 s", "graph")
        now = stats.now()
        rows = [("CPU", "cpu_load", "cpu_temp"), ("GPU", "gpu_load", "gpu_temp")]
        band = (y1 - y0 - 64) / len(rows)
        for i, (name, load_k, temp_k) in enumerate(rows):
            ty = y0 + 56 + i * band
            load, temp = now.get(load_k), now.get(temp_k)
            self.text(L, ty, name, 13, self.t["accent"], "bold")
            right = ("--" if load is None else f"{load:.0f}%") + ("" if temp is None else f"  ·  {temp:.0f}°C")
            self.text(R, ty, right, 13, anchor="ne")
            gy0, gy1 = ty + 24, ty + band - 14
            self.spark(L, gy0, R, gy1, stats.history(temp_k), 100, self.t["warn"])
            self.spark(L, gy0, R, gy1, stats.history(load_k), 100, self.t["accent"])

    # ── disk usage ──────────────────────────────────────────────────
    def size_disks(self, cfg, cross):
        return 320 if self.horizontal else 64 + 46 * max(1, len(stats.disks()))

    def draw_disks(self, box, cfg):
        x0, y0, x1, y1 = box
        L, R = x0 + 16, x1 - 16
        self.card(box, "DISKS", "disk")
        gb = 1024 ** 3
        yy = y0 + 58
        for mount, used, total in stats.disks():
            if yy > y1 - 40:
                break
            pct = used / total * 100 if total else 0
            self.text(L, yy, mount, 13, weight="bold")
            self.text(R, yy, f"{(total - used) / gb:.0f} GB free of {total / gb:.0f}", 12, self.t["dim"], anchor="ne")
            self.bar(L, R, yy + 24, pct, self.level(pct), h=5)
            yy += 46

    def draw_media(self, box, cfg):
        x0, y0, x1, y1 = box
        self.card(box)
        m = cfg["media"]
        inset = 14
        inner = (x0 + inset, y0 + inset, x1 - x0 - 2 * inset, y1 - y0 - 2 * inset)
        if not m.get("path") or not os.path.isfile(m["path"]):
            self.player.hide()
            self.text((x0 + x1) // 2, (y0 + y1) // 2, "Choose a video in Settings", 13, self.t["dim"],
                      anchor="center", wrap=x1 - x0 - 32)
            return
        if inner[2] < 40 or inner[3] < 40:
            self.player.hide()
            return
        if hasattr(self.player, "label"):  # Tk window; the image renderer composites frames itself
            self.player.label.configure(bg=self.t["card"])
        self.player.show(m["path"], m.get("fit", "cover"), inner)

    def draw_claude(self, box, cfg):
        x0, y0, x1, y1 = box
        L, R = x0 + 16, x1 - 16
        info = claude_info.snapshot()
        self.card(box, "Claude", "claude")
        if not info:
            self.text(L, y0 + 56, "No session found", 15, self.t["dim"])
            return
        yy = y0 + 60
        self.text(L, yy, info["model"], 20, weight="bold")
        yy += 50
        for label, val in (("Context", fmt_tokens(info.get("context_tokens"))),
                           ("Output tokens", fmt_tokens(info.get("output_tokens")))):
            self.text(L, yy, label, 13)
            self.text(R, yy, val, 15, anchor="ne")
            yy += 32
        for label, key in (("5 hours", "five_hour"), ("Week", "seven_day")):
            win = info.get(key) or {}
            p = win.get("used_percentage")
            self.text(L, yy, label, 13)
            self.text(R, yy, "--" if p is None else f"{p:.0f}%", 15, anchor="ne")
            yy += 28
            if p is not None:
                self.bar(L, R, yy, p, self.level(p), h=4)
                yy += 14

    def draw_notes(self, box, cfg):
        x0, y0, x1, y1 = box
        self.card(box, str(cfg.get("title", "")), "notes")
        yy = y0 + 60
        for it in cfg.get("items") or []:
            it = {"text": it} if isinstance(it, str) else it
            tid = self.text(x0 + 16, yy, str(it.get("text", "")), int(it.get("size", 14)), it.get("color"),
                            "bold" if it.get("bold") else "normal", wrap=x1 - x0 - 32)
            yy = self.c.bbox(tid)[3] + int(it.get("gap", 10))
            if yy > y1 - 20:
                break

    # ── layout ─────────────────────────────────────────────────────
    def layout(self, cfg):
        """[(section, box)] along the stacking axis; media takes what's left."""
        shown = [s for s in cfg["order"] if cfg["show"].get(s)]
        if video_behind(cfg):
            shown = [s for s in shown if s != "media"]  # the video is the whole screen, not a section
        main = (self.w if self.horizontal else self.h) - 2 * MARGIN
        cross = (self.h if self.horizontal else self.w) - 2 * MARGIN
        sizes = {s: getattr(self, f"size_{s}")(cfg, cross) for s in shown if s != "media"}
        if "media" in shown:
            sizes["media"] = max(0, main - sum(sizes.values()) - self.gap * (len(shown) - 1))
        out, pos, end = [], MARGIN, MARGIN + main
        for s in shown:
            size = min(sizes[s], end - pos)  # out of room: clip rather than overlap
            if size >= 60:
                if self.horizontal:
                    out.append((s, (pos, MARGIN, pos + size, MARGIN + cross)))
                else:
                    out.append((s, (MARGIN - 2, pos, MARGIN - 2 + cross + 4, pos + size)))
            pos += size + self.gap
        return out

    def draw_frame(self, cfg):
        """Draw every shown section; shared by the Tk window and the image renderer."""
        try:
            self.t = {**DEFAULT_THEME, **cfg["theme"]}
            self.frame = cfg.get("frame") if cfg.get("frame") in FRAMES else "chamfer"
            self.gap = max(0, min(60, int(cfg.get("gap", GAP))))
            self.c.configure(bg=self.t["bg"])
            self.c.delete("all")
            boxes = self.layout(cfg)
            self.boxes = dict(boxes)  # where each section landed (the settings preview hit-tests these)
            if video_behind(cfg) and isinstance(self.player, MediaSlot):
                self.player.show(cfg["media"]["path"], cfg["media"].get("fit", "cover"), (0, 0, self.w, self.h))
            elif "media" not in [s for s, _ in boxes]:
                self.player.hide()
            for s, box in boxes:
                getattr(self, f"draw_{s}")(box, cfg)
            if cfg.get("error"):
                self.text(26, self.h - 40, cfg["error"][:70], 10, self.t["bad"])
        except Exception as e:  # keep the screen alive; show the error instead of dying
            self.text(24, self.h - 60, f"error: {e}"[:60], 11, "#ff3b5c")

    def tick(self):
        mon = find_panel()
        if mon:
            self.place(mon)
        cfg = load_custom()
        self.root.configure(bg={**DEFAULT_THEME, **cfg["theme"]}["bg"])
        self.draw_frame(cfg)
        self.root.after(REFRESH_MS, self.tick)


PANEL_OPACITY = {"solid": 255, "glass": 165, "clear": 0}
FREE_SCALE = (0.3, 3.0)
FREE_W = 442              # natural width of a freely placed section (the vertical layout's column)  # smallest / largest size of a freely placed section


def video_behind(cfg) -> bool:
    """True when the video fills the whole screen and the sections sit on top of it."""
    m = cfg.get("media") or {}
    return m.get("mode") == "background" and bool(m.get("path")) and os.path.isfile(m["path"])


class MediaSlot:
    """Records where the media section wants its video; the image renderer pastes frames there."""

    def __init__(self):
        self.path = self.fit = self.box = None

    def show(self, path, fit, box):
        self.path, self.fit, self.box = path, fit, box

    def hide(self):
        self.path = self.box = None


class ImageDashboard(Dashboard):
    """The same dashboard drawn into a PIL image (for USB panels that aren't Windows displays)."""

    def __init__(self, w, h):
        from pil_canvas import PilCanvas
        self.root, self.mon = None, None
        self.w, self.h = w, h
        self.c = PilCanvas(w, h)
        self.player = MediaSlot()
        self.procs, self.procs_at = [], 0.0
        self.t = dict(DEFAULT_THEME)
        self.devices_seen = None

    def resize(self, w, h):
        if (w, h) != (self.w, self.h):
            from pil_canvas import PilCanvas
            self.w, self.h = w, h
            self.c = PilCanvas(w, h)

    def render(self, cfg):
        """Returns the base image; self.player says where (and what) to composite video.
        With the video behind everything, self.overlay is the RGBA layer to put on each frame."""
        self.player.hide()
        self.overlay = None
        if cfg.get("layout_mode") == "free":
            return self.render_free(cfg)
        if video_behind(cfg):
            return self.render_overlay(cfg)
        self.draw_frame(cfg)
        return self.c.img.copy()

    def _alpha_layer(self, black, white, shapes, size, cfg, over_video):
        """Two renders of the same thing, on black and on white -> one RGBA layer with true alpha
        (text, lines), plus the card panels under it: see-through over a video, solid otherwise."""
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter
        alpha = np.clip(255 - (white - black).max(axis=2), 0, 255)
        rgb = black * 255 // np.maximum(alpha, 1)[..., None]
        content = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha]).astype("uint8"), "RGBA")
        t = {**DEFAULT_THEME, **cfg["theme"]}
        opacity = PANEL_OPACITY.get(cfg.get("panel_bg"), PANEL_OPACITY["glass"]) if over_video else 255
        mask = Image.new("L", size, 0)
        md = ImageDraw.Draw(mask)
        for pts in shapes:
            md.polygon([(pts[i], pts[i + 1]) for i in range(0, len(pts) - 1, 2)], fill=opacity)
        panel = Image.new("RGBA", size, t["card"])
        panel.putalpha(mask)
        if over_video and cfg.get("panel_bg") != "solid":  # soft dark halo keeps text readable over a busy video
            halo = content.getchannel("A").filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(255, v * 2))
            shadow = Image.new("RGBA", size, (0, 0, 0, 0))
            shadow.putalpha(halo)
            panel = Image.alpha_composite(panel, shadow)
        return Image.alpha_composite(panel, content)

    def render_overlay(self, cfg):
        """Sections in their normal places, see-through over a full-screen video."""
        import numpy as np
        from PIL import Image
        passes = []
        for bg in ("#000000", "#ffffff"):
            self.panels = []
            self.draw_frame({**cfg, "theme": {**cfg["theme"], "bg": bg}})
            passes.append(np.asarray(self.c.img, dtype=np.int32))
        shapes, self.panels = self.panels, None
        self.overlay = self._alpha_layer(passes[0], passes[1], shapes, (self.w, self.h), cfg, True)
        t = {**DEFAULT_THEME, **cfg["theme"]}
        return Image.alpha_composite(Image.new("RGBA", (self.w, self.h), t["bg"]), self.overlay).convert("RGB")

    def _tile(self, name, bw, bh, cfg, over_video):
        """One section drawn alone at its natural size, as an RGBA tile (1 px border for its outline)."""
        import numpy as np
        from pil_canvas import PilCanvas
        keep, theme, passes = self.c, {**DEFAULT_THEME, **cfg["theme"]}, []
        for bg in ("#000000", "#ffffff"):
            self.c = PilCanvas(bw + 2, bh + 2, bg)
            self.c.delete()
            self.t, self.panels = {**theme, "bg": bg}, []
            getattr(self, f"draw_{name}")((1, 1, bw + 1, bh + 1), cfg)
            passes.append(np.asarray(self.c.img, dtype=np.int32))
        shapes, self.panels, self.c, self.t = self.panels, None, keep, theme
        return self._alpha_layer(passes[0], passes[1], shapes, (bw + 2, bh + 2), cfg, over_video)

    def render_free(self, cfg):
        """Free layout: every section where the user dragged it, at the size they chose.
        cfg["free"][section] = {"x": 0..1, "y": 0..1 (top-left, fraction of the screen), "scale": 0.3..3};
        a section that was never moved keeps its automatic place."""
        from PIL import Image
        self.t = {**DEFAULT_THEME, **cfg["theme"]}
        self.frame = cfg.get("frame") if cfg.get("frame") in FRAMES else "chamfer"
        self.gap = max(0, min(60, int(cfg.get("gap", GAP))))
        over_video, free = video_behind(cfg), cfg.get("free") or {}
        layer = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        self.boxes, slot = {}, None
        for name, (x0, y0, x1, y1) in self.free_boxes(cfg):
            bw, bh = x1 - x0, y1 - y0
            f = free.get(name) or {}
            self.compact = True
            try:
                tile = self._tile(name, bw, bh, cfg, over_video)
            finally:
                self.compact = False
            sc = min(FREE_SCALE[1], max(FREE_SCALE[0], float(f.get("scale", 1.0))),
                     self.w / tile.width, self.h / tile.height)  # never larger than the screen
            if name == "media" and self.player.box:  # where the video goes inside the media tile
                slot = self.player.path, self.player.fit, self.player.box
            tw, th = max(20, round(tile.width * sc)), max(20, round(tile.height * sc))
            x = round(f["x"] * self.w) if "x" in f else x0 - 1
            y = round(f["y"] * self.h) if "y" in f else y0 - 1
            x, y = min(max(0, x), max(0, self.w - tw)), min(max(0, y), max(0, self.h - th))
            if (tw, th) != tile.size:
                tile = tile.resize((tw, th), Image.LANCZOS)
            layer.alpha_composite(tile, (x, y))
            self.boxes[name] = (x, y, x + tw, y + th)
            if name == "media" and slot:
                path, fit, (lx, ly, lw, lh) = slot
                self.player.show(path, fit, (round(x + (lx - 1) * sc), round(y + (ly - 1) * sc),
                                             round(lw * sc), round(lh * sc)))
        if slot is None and not over_video:
            self.player.hide()
        if over_video:
            m = cfg["media"]
            self.player.show(m["path"], m.get("fit", "cover"), (0, 0, self.w, self.h))
        self.overlay = layer if over_video else None
        return Image.alpha_composite(Image.new("RGBA", (self.w, self.h), self.t["bg"]), layer).convert("RGB")

def main():
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels, so geometry matches the LCD
    mon = find_panel()
    while mon is None:
        time.sleep(5)
        mon = find_panel()
    root = tk.Tk()
    Dashboard(root, mon)
    root.mainloop()


if __name__ == "__main__":
    main()
