"""Settings window for the LCD dashboard (CustomTkinter). Edits custom.json; the dashboard
picks changes up within one refresh (~2 s)."""
from __future__ import annotations

import json
import os
import threading
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox

import customtkinter as ctk
from PIL import Image

import lcd_dashboard as dash
import media
import stats
import updater
from version import VERSION

ORIENT = {"Vertical": "portrait", "Horizontal": "landscape"}

HERE = os.path.dirname(os.path.abspath(__file__))  # in the exe this is the unpack folder
LOGO_PNG, LOGO_ICO = os.path.join(HERE, "duce.png"), os.path.join(HERE, "duce.ico")

NAMES = {"clock": "Clock & weather", "ram": "Memory", "hw": "Hardware", "graphs": "CPU / GPU graphs",
         "net": "Network", "disks": "Disks", "media": "Video / animation", "claude": "Claude", "notes": "Notes"}
COLOR_NAMES = {"accent": "Accent", "bg": "Background", "card": "Card", "fg": "Text", "dim": "Muted text",
               "edge": "Border", "track": "Bar track", "warn": "Warning", "bad": "Critical"}
PRESETS = {
    "Duce Violet": {"accent": "#b46bff", "bg": "#060409", "card": "#0c0812", "fg": "#eafcff", "dim": "#6b8a93",
                    "edge": "#33204b", "track": "#1c1229", "warn": "#ffb547", "bad": "#ff3b5c"},
    "Minimal": {"accent": "#f2f2f3", "fg": "#f2f2f3", "dim": "#8b8b90", "edge": "#232326", "track": "#1c1c1e",
                "card": "#0e0e0f", "bg": "#000000", "warn": "#d9a441", "bad": "#e5484d"},
    "Cyan ROG": dash.DEFAULT_THEME,
    "ROG Red": {"accent": "#ff2a3d", "edge": "#4b1218", "track": "#2a0e12", "card": "#100607", "bg": "#070304"},
    "Green": {"accent": "#39ff88", "edge": "#134b2c", "track": "#0e2a19", "card": "#06100a", "bg": "#030704"},
    "White": {"accent": "#ffffff", "edge": "#3a4248", "track": "#1e2428", "card": "#0b0e10", "bg": "#050607"},
}

# window palette: the Duce Violet colors (same as the LCD preset)
WIN, SIDE, CARD, BORDER = "#060409", "#09060e", "#0c0812", "#33204b"
FG, DIM, ACC, ACC_DARK, HOVER = "#eafcff", "#6b8a93", "#b46bff", "#1f1430", "#1c1229"
ACC_HOVER, KNOB, BASE = "#c590ff", "#6b8a93", "#060409"  # accent-button hover, switch knob, inset fields
PAGES = [("layout", "Layout", "▤"), ("media", "Video", "▶"), ("colors", "Colors", "◐"),
         ("devices", "Devices", "▣"), ("notes", "Notes", "✎")]
import small_screen  # noqa: E402  (panel types, and panels.json with what is plugged in)

SHORT = {"9.16in": '9.16"', "5.5in": '5.5"', "3.5in": '3.5"'}
DEFAULT_SIZE = {"9.16in": (1920, 462), "5.5in": (960, 540), "3.5in": (480, 320)}
EXTRA_DEFAULTS = {"5.5in": dash.SMALL_DEFAULTS, "3.5in": dash.TURING_DEFAULTS}


def screens() -> dict:
    """Panels the app has detected (● connected now, ○ seen before); all known types if none yet."""
    try:
        with open(small_screen.PANELS_PATH, encoding="utf-8") as f:
            status = json.load(f)
    except (OSError, ValueError):
        status = {}
    found = [p for p in small_screen.PANELS if p.tag in status] or list(small_screen.PANELS)
    out = {}
    for p in found:
        st = status.get(p.tag, {})
        w, h = sorted(st.get("size") or DEFAULT_SIZE.get(p.tag, (800, 480)), reverse=True)
        out[p.tag] = {"label": ("● " if st.get("connected") else "○ ") + SHORT.get(p.tag, f"{w}×{h}"),
                      "name": p.name, "path": p.path, "sizes": (f"{h}×{w}", f"{w}×{h}"),
                      "connected": bool(st.get("connected")), "native": (w, h)}
    return out


def save(cfg, path=None):
    path = path or dash.CUSTOM_PATH
    os.makedirs(dash.DATA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in cfg.items() if k != "error"}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # atomic: the dashboard never reads half a file


def font(size=13, weight="normal", num=False):
    return ctk.CTkFont(family="Bahnschrift" if num else "Segoe UI", size=size, weight=weight)


def thumbnail(path, size=(420, 236)):
    """First frame of a video (or the image itself), cover-fitted for the preview card."""
    try:
        if os.path.splitext(path)[1].lower() in media.IMAGE_EXT:
            img = Image.open(path).convert("RGB")
        else:
            cap = media.cv2.VideoCapture(path)
            cap.set(media.cv2.CAP_PROP_POS_FRAMES, int(cap.get(media.cv2.CAP_PROP_FRAME_COUNT) or 0) // 3)
            ok, frame = cap.read()
            cap.release()
            if not ok:
                return None
            img = Image.fromarray(media.cv2.cvtColor(frame, media.cv2.COLOR_BGR2RGB))
        return media.fit_frame(img, *size, "cover")
    except Exception:
        return None


def nav_icon(name, color, size=20):
    """Small line icons for the sidebar, drawn at 4x and scaled down so they stay crisp."""
    from PIL import ImageDraw
    k = 4
    S = size * k
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = 2 * k
    if name == "layout":
        g = S // 2
        for x, y in ((0, 0), (g, 0), (0, g), (g, 0 + g)):
            d.rounded_rectangle((x + k, y + k, x + g - k, y + g - k), radius=2 * k, outline=color, width=w)
    elif name == "media":
        d.rounded_rectangle((k, 3 * k, S - k, S - 3 * k), radius=3 * k, outline=color, width=w)
        d.polygon([(8 * k, 7 * k), (8 * k, 13 * k), (13 * k, 10 * k)], fill=color)
    elif name == "colors":
        d.ellipse((k, k, S - k, S - k), outline=color, width=w)
        for cx, cy in ((7, 7), (13, 7), (7, 13)):
            d.ellipse(((cx - 1.6) * k, (cy - 1.6) * k, (cx + 1.6) * k, (cy + 1.6) * k), fill=color)
    elif name == "devices":
        d.rounded_rectangle((5 * k, 5 * k, 15 * k, 15 * k), radius=2 * k, outline=color, width=w)
        for i in (8, 12):
            for a, b2 in (((i, 1), (i, 5)), ((i, 15), (i, 19)), ((1, i), (5, i)), ((15, i), (19, i))):
                d.line((a[0] * k, a[1] * k, b2[0] * k, b2[1] * k), fill=color, width=w)
    elif name == "notes":
        d.rounded_rectangle((3 * k, k, 17 * k, S - k), radius=2 * k, outline=color, width=w)
        for y in (7, 11, 15):
            d.line((6 * k, y * k, 14 * k, y * k), fill=color, width=w)
    small = img.resize((size, size), Image.LANCZOS)
    return ctk.CTkImage(small, size=(size, size))


class Settings:
    def __init__(self, root: ctk.CTk, screen: str | None = None):
        self.root = root
        self.screens = screens()
        if screen not in self.screens:  # first connected panel, else the first known one
            screen = next((k for k, v in self.screens.items() if v["connected"]), next(iter(self.screens)))
        self.screen, self.path = screen, self.screens[screen]["path"]
        self.small = True  # every panel is drawn by the app now (no Windows display to turn)
        self.cfg = dash.load_custom(self.path)
        self.colors = dict(self.cfg["theme"])
        self.show_vars = {s: tk.BooleanVar(value=bool(self.cfg["show"].get(s))) for s in dash.SECTIONS}
        root.title("TrofeoLCD")
        root.geometry("1330x780")
        root.minsize(1190, 640)
        root.configure(fg_color=WIN)

        side = ctk.CTkFrame(root, width=220, corner_radius=0, fg_color=SIDE)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        brand = ctk.CTkFrame(side, fg_color="transparent")
        brand.pack(anchor="w", padx=18, pady=(24, 0))
        if os.path.isfile(LOGO_PNG):
            self._logo = ctk.CTkImage(Image.open(LOGO_PNG), size=(52, 52))
            ctk.CTkLabel(brand, image=self._logo, text="").pack(side="left", padx=(0, 10))
        names = ctk.CTkFrame(brand, fg_color="transparent")
        names.pack(side="left")
        ctk.CTkLabel(names, text="TROFEO", font=font(24, "bold", num=True), text_color=ACC).pack(anchor="w")
        ctk.CTkLabel(names, text="LCD CONTROL · DUCE", font=font(10, num=True), text_color=DIM).pack(anchor="w")
        if os.path.isfile(LOGO_ICO):  # CTk sets its own icon shortly after start, so set ours after it
            root.after(300, lambda: root.iconbitmap(LOGO_ICO))
        ctk.CTkFrame(side, height=1, fg_color=BORDER).pack(fill="x", padx=20, pady=(22, 14))
        ctk.CTkLabel(side, text="SCREEN", font=font(10, "bold", num=True), text_color=DIM).pack(anchor="w", padx=22)
        self.screen_var = tk.StringVar(value=self.screens[screen]["label"])
        ctk.CTkSegmentedButton(side, values=[v["label"] for v in self.screens.values()], variable=self.screen_var,
                               font=font(13, "bold", num=True), height=34, corner_radius=10, fg_color=BASE,
                               selected_color=ACC_DARK, selected_hover_color=ACC_DARK, unselected_color=BASE,
                               unselected_hover_color=HOVER, text_color=FG,
                               command=self.switch_screen).pack(fill="x", padx=14, pady=(4, 14))
        info = self.screens[screen]
        root.title(f"TrofeoLCD — {info['name']}" + ("" if info["connected"] else " (not connected)"))
        ctk.CTkLabel(side, text="MENU", font=font(10, "bold", num=True), text_color=DIM).pack(anchor="w", padx=22, pady=(4, 4))
        self.nav = {}
        for key, label, _ in PAGES:
            row = ctk.CTkFrame(side, fg_color="transparent")
            row.pack(fill="x", padx=(8, 14), pady=2)
            bar = ctk.CTkFrame(row, width=4, height=26, corner_radius=2, fg_color=SIDE)
            bar.pack(side="left", padx=(0, 6))
            icons = (nav_icon(key, DIM), nav_icon(key, ACC))
            b = ctk.CTkButton(row, text=f"  {label}", image=icons[0], compound="left", anchor="w", height=44,
                              corner_radius=10, font=font(14), fg_color="transparent", hover_color=HOVER,
                              text_color=DIM, command=lambda k=key: self.show_page(k))
            b.pack(side="left", fill="x", expand=True)
            self.nav[key] = (b, bar, icons)
        bottom = ctk.CTkFrame(side, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=14, pady=20)
        self.status = ctk.CTkLabel(bottom, text="", font=font(12), text_color=ACC, wraplength=180, justify="left")
        self.status.pack(anchor="w", pady=(0, 10))
        ver = ctk.CTkFrame(bottom, fg_color="transparent")
        ver.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(ver, text=f"v{VERSION}", font=font(12, num=True), text_color=DIM).pack(side="left")
        self.update_btn = ctk.CTkButton(ver, text="Check for updates", height=28, corner_radius=8, font=font(12),
                                        fg_color="transparent", border_width=1, border_color=BORDER,
                                        hover_color=HOVER, text_color=ACC, command=self.check_update)
        self.update_btn.pack(side="right")
        self.update_info = None
        threading.Thread(target=self._check_quietly, daemon=True).start()
        ctk.CTkButton(bottom, text="Save", height=44, corner_radius=12, font=font(15, "bold"),
                      fg_color=ACC, hover_color=ACC_HOVER, text_color=BASE, command=self.apply).pack(fill="x")
        ctk.CTkButton(bottom, text="Reset", height=34, corner_radius=10, font=font(12),
                      fg_color="transparent", border_width=1, border_color=BORDER, hover_color=HOVER,
                      text_color=DIM, command=self.reset).pack(fill="x", pady=(8, 0))

        self.build_preview(root)
        self.body = ctk.CTkFrame(root, fg_color="transparent")
        self.body.pack(side="left", fill="both", expand=True, padx=28, pady=24)
        self.pages = {}
        for key, label, _ in PAGES:
            page = ctk.CTkScrollableFrame(self.body, fg_color="transparent", scrollbar_button_color=HOVER)
            getattr(self, f"page_{key}")(page)
            self.pages[key] = page
        self.show_page("layout")

    # ── building blocks ─────────────────────────────────────────────
    def show_page(self, key):
        for k, p in self.pages.items():
            p.pack_forget()
            b, bar, icons = self.nav[k]
            on = k == key
            b.configure(fg_color=ACC_DARK if on else "transparent", text_color=FG if on else DIM,
                        image=icons[on], font=font(14, "bold" if on else "normal"))
            bar.configure(fg_color=ACC if on else SIDE)
        self.pages[key].pack(fill="both", expand=True)

    def header(self, parent, title, sub):
        ctk.CTkLabel(parent, text=title, font=font(24, "bold"), text_color=FG).pack(anchor="w")
        ctk.CTkLabel(parent, text=sub, font=font(13), text_color=DIM).pack(anchor="w", pady=(2, 18))

    def card(self, parent, title=None):
        c = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14, border_width=1, border_color=BORDER)
        c.pack(fill="x", pady=(0, 14))
        if title:
            ctk.CTkLabel(c, text=title.upper(), font=font(11, "bold", num=True), text_color=ACC).pack(anchor="w", padx=20, pady=(16, 6))
        return c

    def switch(self, parent, text, var):
        return ctk.CTkSwitch(parent, text=text, variable=var, font=font(14), text_color=FG, progress_color=ACC,
                             button_color=KNOB, button_hover_color=DIM, fg_color=HOVER)  # grey knob: visible on the white "on" track

    def slider_row(self, parent, label, var, lo, hi, steps):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(4, 16))
        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=label, font=font(14), text_color=FG).pack(side="left")
        val = ctk.CTkLabel(top, text=str(var.get()), font=font(16, "bold", num=True), text_color=ACC)
        val.pack(side="right")
        ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=steps, variable=var, progress_color=ACC,
                      button_color=FG, button_hover_color="#ffffff", fg_color=HOVER,
                      command=lambda v: val.configure(text=str(int(v)))).pack(fill="x", pady=(8, 0))

    # ── pages ───────────────────────────────────────────────────────
    def page_layout(self, p):
        self.header(p, "Layout", "How the screen is mounted and what it shows")
        o = self.card(p, "Orientation")
        now = self.cfg.get("orientation")
        if now not in ORIENT.values():  # unset: wide panels like the 9.16" usually stand upright
            now = "portrait" if self.screen == "9.16in" else "landscape"
        self.orient = tk.StringVar(value="Horizontal" if now == "landscape" else "Vertical")
        ctk.CTkSegmentedButton(o, values=list(ORIENT), variable=self.orient, font=font(13), height=36,
                               corner_radius=10, fg_color=BASE, selected_color=ACC_DARK,
                               selected_hover_color=ACC_DARK, unselected_color=BASE,
                               unselected_hover_color=HOVER, text_color=FG).pack(anchor="w", padx=20, pady=(4, 6))
        size = self.screens[self.screen]["sizes"]
        ctk.CTkLabel(o, text=f"Vertical: {size[0]}, sections stack top to bottom. Horizontal: {size[1]}, sections side by side.",
                     font=font(12), text_color=DIM).pack(anchor="w", padx=20, pady=(0, 10))
        self.flip = tk.BooleanVar(value=bool(self.cfg.get("flip")))
        if self.small:  # USB-only panel: we turn the picture ourselves, so offer the upside-down fix
            self.switch(o, "Rotate 180° (if the picture is upside down)", self.flip).pack(anchor="w", padx=20, pady=(0, 16))
        else:
            ctk.CTkFrame(o, height=6, fg_color="transparent").pack()
        wc = self.card(p, "Weather")
        self.city = tk.StringVar(value=self.cfg.get("city", ""))
        ctk.CTkEntry(wc, textvariable=self.city, height=36, corner_radius=10, font=font(14), fg_color=BASE,
                     border_color=BORDER, text_color=FG, placeholder_text="City, e.g. Tbilisi").pack(fill="x", padx=20)
        ctk.CTkLabel(wc, text="Shown in the Clock & weather section (open-meteo.com, no account needed).",
                     font=font(12), text_color=DIM).pack(anchor="w", padx=20, pady=(6, 16))
        pc = self.card(p, "Position & size")
        self.free = dict(self.cfg.get("free") or {})
        self.layout_var = tk.StringVar(value="Free" if self.cfg.get("layout_mode") == "free" else "Auto")
        prow = ctk.CTkFrame(pc, fg_color="transparent")
        prow.pack(fill="x", padx=20, pady=(4, 6))
        ctk.CTkSegmentedButton(prow, values=["Auto", "Free"], variable=self.layout_var, font=font(13), height=34,
                               corner_radius=8, fg_color=BASE, selected_color=ACC_DARK, selected_hover_color=ACC_DARK,
                               unselected_color=BASE, unselected_hover_color=HOVER, text_color=FG).pack(side="left")
        ctk.CTkButton(prow, text="Reset positions", height=34, corner_radius=8, font=font(12), fg_color="transparent",
                      border_width=1, border_color=BORDER, hover_color=HOVER, text_color=DIM,
                      command=lambda: (self.free.clear(), self._preview_request())).pack(side="left", padx=10)
        ctk.CTkLabel(pc, text="Auto stacks the sections. Free: drag them anywhere in the live preview, "
                              "and resize with the corner handle or the mouse wheel.",
                     font=font(12), text_color=DIM, wraplength=560, justify="left").pack(anchor="w", padx=20, pady=(0, 16))
        fc = self.card(p, "Frames & spacing")
        names = {"Cut corners": "chamfer", "Rounded": "rounded", "Lines": "line", "None": "none"}
        self.frame_names = names
        cur = next((k for k, v in names.items() if v == self.cfg.get("frame", "chamfer")), "Cut corners")
        self.frame_var = tk.StringVar(value=cur)
        ctk.CTkSegmentedButton(fc, values=list(names), variable=self.frame_var, font=font(13), height=34,
                               corner_radius=8, fg_color=BASE, selected_color=ACC_DARK, selected_hover_color=ACC_DARK,
                               unselected_color=BASE, unselected_hover_color=HOVER, text_color=FG
                               ).pack(anchor="w", padx=20, pady=(4, 10))
        self.gap_var = tk.IntVar(value=int(self.cfg.get("gap", dash.GAP)))
        self.slider_row(fc, "Space between sections (px)", self.gap_var, 0, 40, 20)
        c = self.card(p, "Sections")
        self.rows = ctk.CTkFrame(c, fg_color="transparent")
        self.rows.pack(fill="x", padx=12, pady=(0, 12))
        self.draw_rows()
        c2 = self.card(p, "Sizes")
        self.procs = tk.IntVar(value=int(self.cfg["processes"]))
        self.slider_row(c2, "Processes shown", self.procs, 0, 15, 15)
        self.notes_h = tk.IntVar(value=int(self.cfg["notes_height"]))
        self.slider_row(c2, "Notes height", self.notes_h, 100, 1200, 55)
        ctk.CTkLabel(p, text="The video fills whatever space is left.", font=font(12), text_color=DIM).pack(anchor="w")

    def draw_rows(self):
        for w in self.rows.winfo_children():
            w.destroy()
        order = self.cfg["order"]
        for i, sec in enumerate(order):
            r = ctk.CTkFrame(self.rows, fg_color=BASE, corner_radius=10)
            r.pack(fill="x", pady=4)
            ctk.CTkLabel(r, text=f"{i + 1:02d}", font=font(13, "bold", num=True), text_color=DIM, width=34).pack(side="left", padx=(12, 4), pady=10)
            self.switch(r, NAMES[sec], self.show_vars[sec]).pack(side="left", padx=6)
            for sym, d in (("↓", 1), ("↑", -1)):
                ctk.CTkButton(r, text=sym, width=34, height=30, corner_radius=8, font=font(14, "bold"),
                              fg_color=HOVER, hover_color=ACC_DARK, text_color=ACC,
                              state="normal" if 0 <= i + d < len(order) else "disabled",
                              command=lambda i=i, d=d: self.move(i, d)).pack(side="right", padx=(0, 8))

    def move(self, i, d):
        order = self.cfg["order"]
        order[i], order[i + d] = order[i + d], order[i]
        self.draw_rows()

    def page_media(self, p):
        self.header(p, "Video / animation", "Plays in its own section, or full-screen behind everything")
        m = self.cfg["media"]
        self.media_path = tk.StringVar(value=m.get("path", ""))
        c = self.card(p, "Now playing")
        self.thumb = ctk.CTkLabel(c, text="", width=420, height=236, fg_color=BASE, corner_radius=12)
        self.thumb.pack(anchor="w", padx=20, pady=(4, 8))
        self.media_name = ctk.CTkLabel(c, text="", font=font(13), text_color=FG)
        self.media_name.pack(anchor="w", padx=20)
        btns = ctk.CTkFrame(c, fg_color="transparent")
        btns.pack(anchor="w", padx=20, pady=(12, 8))
        ctk.CTkButton(btns, text="Choose file…", height=38, corner_radius=10, font=font(14, "bold"),
                      fg_color=ACC, hover_color=ACC_HOVER, text_color=BASE, command=self.pick_media).pack(side="left")
        ctk.CTkButton(btns, text="Remove", height=38, corner_radius=10, font=font(13), fg_color="transparent",
                      border_width=1, border_color=BORDER, hover_color=HOVER, text_color=DIM,
                      command=lambda: self.set_media("")).pack(side="left", padx=10)
        self.progress = ctk.CTkProgressBar(c, progress_color=ACC, fg_color=HOVER, height=6)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=20, pady=(4, 18))
        cm = self.card(p, "Placement")
        self.media_mode = tk.StringVar(value="Full-screen background" if m.get("mode") == "background" else "Own section")
        ctk.CTkSegmentedButton(cm, values=["Own section", "Full-screen background"], variable=self.media_mode,
                               font=font(13), height=36, corner_radius=10, fg_color=BASE,
                               selected_color=ACC_DARK, selected_hover_color=ACC_DARK,
                               unselected_color=BASE, unselected_hover_color=HOVER, text_color=FG).pack(anchor="w", padx=20, pady=(4, 6))
        ctk.CTkLabel(cm, text="Full-screen: the video fills the whole LCD and the sections sit on top of it.",
                     font=font(12), text_color=DIM).pack(anchor="w", padx=20)
        ctk.CTkLabel(cm, text="SECTION BACKGROUND OVER THE VIDEO", font=font(10, "bold", num=True),
                     text_color=DIM).pack(anchor="w", padx=20, pady=(14, 4))
        self.panel_bg = tk.StringVar(value={"solid": "Solid", "clear": "Transparent"}.get(self.cfg.get("panel_bg"), "Glass"))
        ctk.CTkSegmentedButton(cm, values=["Solid", "Glass", "Transparent"], variable=self.panel_bg,
                               font=font(13), height=36, corner_radius=10, fg_color=BASE,
                               selected_color=ACC_DARK, selected_hover_color=ACC_DARK,
                               unselected_color=BASE, unselected_hover_color=HOVER, text_color=FG).pack(anchor="w", padx=20, pady=(0, 18))
        c2 = self.card(p, "Fit")
        self.fit = tk.StringVar(value={"cover": "Fill", "contain": "Fit whole"}[m.get("fit", "cover")])
        ctk.CTkSegmentedButton(c2, values=["Fill", "Fit whole"], variable=self.fit,
                               font=font(13), height=36, corner_radius=10, fg_color=BASE,
                               selected_color=ACC_DARK, selected_hover_color=ACC_DARK,
                               unselected_color=BASE, unselected_hover_color=HOVER, text_color=FG).pack(anchor="w", padx=20, pady=(4, 18))
        ctk.CTkLabel(p, text="MP4 · MOV · AVI · MKV · WEBM · GIF · PNG · JPG — large videos are shrunk once for the LCD.",
                     font=font(12), text_color=DIM).pack(anchor="w")
        self.set_media(self.media_path.get())

    def set_media(self, path):
        self.media_path.set(path)
        name = os.path.basename(path) if path else "Nothing selected"
        self.media_name.configure(text=name)
        img = thumbnail(path) if path and os.path.isfile(path) else None
        self._thumb_img = ctk.CTkImage(img, size=img.size) if img else None
        self.thumb.configure(image=self._thumb_img, text="" if img else "▶  No video")

    def pick_media(self):
        src = filedialog.askopenfilename(title="Video or animation", filetypes=[
            ("Video / animation / image", "*.mp4 *.mov *.avi *.mkv *.webm *.gif *.m4v *.wmv *.png *.jpg *.jpeg *.webp *.bmp"),
            ("All files", "*.*")])
        if not src:
            return
        self.flash("Preparing video…")
        self.progress.set(0)

        def work():
            try:
                dst = media.prepare(src, progress=lambda f: self.root.after(0, self.progress.set, f))
                self.root.after(0, self.media_ready, dst)
            except Exception as e:
                self.root.after(0, messagebox.showerror, "Video", str(e))

        threading.Thread(target=work, daemon=True).start()

    def media_ready(self, dst):
        self.progress.set(1)
        self.set_media(dst)
        self.apply()

    def page_colors(self, p):
        self.header(p, "Colors", "Pick a preset or set each color")
        c = self.card(p, "Presets")
        grid = ctk.CTkFrame(c, fg_color="transparent")
        grid.pack(fill="x", padx=14, pady=(0, 14))
        for i, (name, vals) in enumerate(PRESETS.items()):
            t = {**dash.DEFAULT_THEME, **vals}
            tile = ctk.CTkFrame(grid, fg_color=t["card"], corner_radius=12, border_width=2, border_color=t["edge"])
            tile.grid(row=0, column=i, padx=6, sticky="ew")
            grid.grid_columnconfigure(i, weight=1)
            dots = ctk.CTkFrame(tile, fg_color="transparent")
            dots.pack(pady=(14, 6))
            for col in (t["accent"], t["fg"], t["edge"]):
                ctk.CTkFrame(dots, width=14, height=14, corner_radius=7, fg_color=col).pack(side="left", padx=2)
            ctk.CTkLabel(tile, text=name, font=font(12, "bold"), text_color=t["accent"]).pack(pady=(0, 12))
            for w in (tile, dots, *dots.winfo_children(), *tile.winfo_children()):
                w.bind("<Button-1>", lambda e, v=vals: self.set_colors(v))
                w.configure(cursor="hand2")
        c2 = self.card(p, "Custom colors")
        g = ctk.CTkFrame(c2, fg_color="transparent")
        g.pack(fill="x", padx=20, pady=(0, 16))
        self.swatches = {}
        for i, (key, label) in enumerate(COLOR_NAMES.items()):
            r, col = divmod(i, 2)
            cell = ctk.CTkFrame(g, fg_color="transparent")
            cell.grid(row=r, column=col, sticky="w", padx=(0, 30), pady=6)
            sw = ctk.CTkButton(cell, text="", width=36, height=36, corner_radius=18, border_width=2,
                               border_color=BORDER, command=lambda k=key: self.pick_color(k))
            sw.pack(side="left")
            box = ctk.CTkFrame(cell, fg_color="transparent")
            box.pack(side="left", padx=10)
            ctk.CTkLabel(box, text=label, font=font(13), text_color=FG).pack(anchor="w")
            hexl = ctk.CTkLabel(box, text="", font=font(11, num=True), text_color=DIM)
            hexl.pack(anchor="w")
            self.swatches[key] = (sw, hexl)
        self.paint_swatches()

    def set_colors(self, vals):
        self.colors = {**dash.DEFAULT_THEME, **vals}
        self.paint_swatches()
        self.flash("Preset applied — press Save")

    def pick_color(self, key):
        c = colorchooser.askcolor(color=self.colors.get(key), title=COLOR_NAMES[key])[1]
        if c:
            self.colors[key] = c
            self.paint_swatches()

    def paint_swatches(self):
        for k, (b, hexl) in self.swatches.items():
            col = self.colors.get(k, "#000000")
            b.configure(fg_color=col, hover_color=col)
            hexl.configure(text=col.upper())

    def page_devices(self, p):
        self.header(p, "Devices", "Which ones show in the Hardware section")
        c = self.card(p, "Sensors")
        try:
            with open(dash.DEVICES_PATH, encoding="utf-8") as fh:
                names = json.load(fh)
        except (OSError, ValueError):
            names = []
        hidden = set(self.cfg["hidden_devices"])
        names += [n for n in hidden if n not in names]
        self.dev_vars = {n: tk.BooleanVar(value=n not in hidden) for n in names}
        for n, v in self.dev_vars.items():
            r = ctk.CTkFrame(c, fg_color=BASE, corner_radius=10)
            r.pack(fill="x", padx=12, pady=4)
            self.switch(r, n, v).pack(side="left", padx=14, pady=10)
        if not names:
            ctk.CTkLabel(c, text="The list appears once the dashboard has run.", font=font(13), text_color=DIM).pack(anchor="w", padx=20)
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

    def page_notes(self, p):
        self.header(p, "Notes", "Your own text on the screen — enable it in Layout")
        c = self.card(p, "Title")
        self.title = tk.StringVar(value=self.cfg.get("title", ""))
        ctk.CTkEntry(c, textvariable=self.title, height=38, corner_radius=10, font=font(14), fg_color=BASE,
                     border_color=BORDER, text_color=FG).pack(fill="x", padx=20, pady=(0, 18))
        c2 = self.card(p, "Text — one item per line")
        self.notes = ctk.CTkTextbox(c2, height=260, corner_radius=10, font=font(14), fg_color=BASE,
                                    border_color=BORDER, border_width=1, text_color=FG)
        self.notes.pack(fill="x", padx=20, pady=(0, 18))
        lines = [it if isinstance(it, str) else it.get("text", "") for it in self.cfg.get("items") or []]
        self.notes.insert("1.0", "\n".join(lines))

    # ── save / reset ────────────────────────────────────────────────
    # ── live preview ────────────────────────────────────────────────
    PREVIEW_W, PREVIEW_H = 320, 600

    def build_preview(self, root):
        """Right-hand column: the screen as it will look, redrawn from the unsaved settings."""
        col = ctk.CTkFrame(root, width=self.PREVIEW_W + 40, corner_radius=0, fg_color=SIDE)
        col.pack(side="right", fill="y")
        col.pack_propagate(False)
        ctk.CTkLabel(col, text="LIVE PREVIEW", font=font(10, "bold", num=True), text_color=DIM).pack(anchor="w", padx=20, pady=(26, 8))
        self.preview = tk.Canvas(col, width=self.PREVIEW_W, height=120, bg="#000000", highlightthickness=0,
                                 cursor="fleur")
        self.preview.pack(padx=20)
        self.preview.bind("<ButtonPress-1>", self._pv_press)
        self.preview.bind("<B1-Motion>", self._pv_motion)
        self.preview.bind("<ButtonRelease-1>", self._pv_release)
        self.preview.bind("<MouseWheel>", self._pv_wheel)
        ctk.CTkLabel(col, text="Drag a section to move it.\nDrag its corner ◢ or scroll to resize.\n"
                               "Press Save to send it to the LCD.",
                     font=font(12), text_color=DIM, justify="left").pack(anchor="w", padx=20, pady=12)
        self._pv_view = self._pv_src = self._pv_src_path = None
        self._pv_out, self._pv_busy, self._pv_boxes, self._pv_size, self._drag = None, False, {}, (1, 1), None
        self.root.after(600, self._preview_tick)

    def _preview_tick(self):
        if not self.preview.winfo_exists():
            return
        self._preview_show()
        self._preview_request()
        self.root.after(1000, self._preview_tick)

    def _preview_request(self):
        if self._pv_busy or self._drag:
            return
        try:
            cfg = json.loads(json.dumps(self.collect()))
        except (tk.TclError, ValueError, AttributeError):
            return
        self._pv_busy = True
        threading.Thread(target=self._preview_render, args=(cfg,), daemon=True).start()

    def _preview_show(self):
        """Put the worker's latest frame on the canvas, with handles on each section in free mode."""
        if self._pv_out is None or self._drag:
            return
        from PIL import ImageTk
        (img, boxes), self._pv_out = self._pv_out, None
        self._pv_photo, self._pv_boxes, self._pv_size = ImageTk.PhotoImage(img), boxes, img.size
        cv = self.preview
        cv.configure(width=img.width, height=img.height)
        cv.delete("all")
        cv.create_image(0, 0, anchor="nw", image=self._pv_photo)
        if self.layout_var.get() == "Free":
            for x0, y0, x1, y1 in boxes.values():
                cv.create_rectangle(x0, y0, x1 - 1, y1 - 1, outline=ACC, dash=(3, 3))
                cv.create_polygon(x1 - 9, y1 - 1, x1 - 1, y1 - 1, x1 - 1, y1 - 9, fill=ACC, outline="")

    def _pv_hit(self, e):
        """Topmost section under the mouse, and whether the click is on its resize corner."""
        for name, (x0, y0, x1, y1) in reversed(list(self._pv_boxes.items())):
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                return name, (x0, y0, x1, y1), (x1 - e.x) + (y1 - e.y) < 18
        return None, None, False

    def _pv_press(self, e):
        name, box, corner = self._pv_hit(e)
        if not name:
            return
        if self.layout_var.get() != "Free":
            self.layout_var.set("Free")  # dragging is how you switch to a free layout
        self._drag = {"name": name, "box": box, "corner": corner, "x": e.x, "y": e.y,
                      "rect": self.preview.create_rectangle(*box, outline=FG, width=2)}

    def _pv_motion(self, e):
        d = self._drag
        if not d:
            return
        x0, y0, x1, y1 = d["box"]
        dx, dy = e.x - d["x"], e.y - d["y"]
        if d["corner"]:  # keep the section's proportions while resizing
            k = max(0.15, 1 + max(dx / max(1, x1 - x0), dy / max(1, y1 - y0)))
            new = (x0, y0, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k)
        else:
            new = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        d["new"] = new
        self.preview.coords(d["rect"], *new)

    def _pv_release(self, _e):
        d, self._drag = self._drag, None
        if not d or "new" not in d:
            return
        self._set_free(d["name"], d["box"], d["new"])

    def _pv_wheel(self, e):
        name, box, _ = self._pv_hit(e)
        if not name:
            return
        if self.layout_var.get() != "Free":
            self.layout_var.set("Free")
        k = 1.06 if e.delta > 0 else 1 / 1.06
        x0, y0, x1, y1 = box
        self._set_free(name, box, (x0, y0, x0 + (x1 - x0) * k, y0 + (y1 - y0) * k))

    def _set_free(self, name, old, new):
        """Store a section's new place (fractions of the screen) and size, then redraw."""
        pw, ph = self._pv_size
        f = self.free.get(name) or {}
        scale = float(f.get("scale", 1.0)) * (new[2] - new[0]) / max(1, old[2] - old[0])
        lo, hi = dash.FREE_SCALE
        self.free[name] = {"x": round(max(0.0, new[0] / pw), 4), "y": round(max(0.0, new[1] / ph), 4),
                           "scale": round(min(hi, max(lo, scale)), 3)}
        self._preview_request()

    def _preview_render(self, cfg):
        try:
            native = self.screens[self.screen].get("native") or DEFAULT_SIZE.get(self.screen, (960, 540))
            o = cfg.get("orientation")
            portrait = o == "portrait" or (o not in ("portrait", "landscape") and native[0] > 3 * native[1])
            vw, vh = small_screen.view_size(native, portrait)
            scale = max(1.0, small_screen.DESIGN_WIDTH / min(vw, vh))
            if self._pv_view is None:
                stats.start()
                self._pv_view = dash.ImageDashboard(round(vw * scale), round(vh * scale))
            v = self._pv_view
            v.resize(round(vw * scale), round(vh * scale))
            img = v.render(cfg)
            slot = v.player
            if slot.path and os.path.isfile(slot.path):
                if slot.path != self._pv_src_path:
                    self._pv_src, self._pv_src_path = media.VideoSource(slot.path), slot.path
                x, y, w, h = (round(n) for n in slot.box)
                frame = self._pv_src.frame(w, h, slot.fit or "cover")
                if frame is not None:
                    if v.overlay is not None:
                        img = Image.new("RGBA", img.size, (0, 0, 0, 255))
                        img.paste(frame, ((img.width - frame.width) // 2, (img.height - frame.height) // 2))
                        img.alpha_composite(v.overlay)
                        img = img.convert("RGB")
                    else:
                        img = img.copy()
                        img.paste(frame, (x, y))
            k = min(self.PREVIEW_W / img.width, self.PREVIEW_H / img.height)
            boxes = {n: tuple(c * k for c in b) for n, b in v.boxes.items()}
            self._pv_out = (img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS), boxes)
        except Exception as e:  # never let the preview take the window down
            print("preview:", type(e).__name__, e)
        finally:
            self._pv_busy = False

    def flash(self, text):
        self.status.configure(text=text)

    def collect(self):
        cfg = self.cfg
        cfg["show"] = {s: v.get() for s, v in self.show_vars.items()}
        for k in [k for k in cfg if k.startswith("show_")]:
            del cfg[k]  # old-style flags would override the switches
        cfg["processes"] = int(self.procs.get())
        cfg["notes_height"] = int(self.notes_h.get())
        cfg["media"] = {"path": self.media_path.get(),
                        "fit": "contain" if self.fit.get() == "Fit whole" else "cover",
                        "mode": "background" if self.media_mode.get().startswith("Full") else "section"}
        cfg["panel_bg"] = {"Solid": "solid", "Transparent": "clear"}.get(self.panel_bg.get(), "glass")
        cfg["theme"] = self.colors
        cfg["orientation"] = ORIENT[self.orient.get()]
        cfg["city"] = self.city.get().strip()
        cfg["frame"] = self.frame_names[self.frame_var.get()]
        cfg["layout_mode"] = "free" if self.layout_var.get() == "Free" else "auto"
        cfg["free"] = dict(self.free)
        cfg["gap"] = int(self.gap_var.get())
        if self.small:
            cfg["flip"] = self.flip.get()
        cfg["hidden_devices"] = [n for n, v in self.dev_vars.items() if not v.get()]
        cfg["title"] = self.title.get()
        cfg["items"] = [ln for ln in self.notes.get("1.0", "end").splitlines() if ln.strip()]
        return cfg

    # ── orientation ─────────────────────────────────────────────────
    @staticmethod
    def current_orientation():
        try:
            import extended_display
            return extended_display.current_orientation()
        except Exception:
            return None

    def apply_orientation(self, want):
        if want == self.current_orientation():
            return ""
        try:
            import extended_display
            ok = extended_display.set_orientation(want == "portrait")
        except Exception:
            ok = False
        return "\nScreen turned — it restarts in a few seconds" if ok else "\nCouldn't turn the screen (is it connected?)"

    # ── updates ─────────────────────────────────────────────────────
    def _check_quietly(self):
        try:
            tag, url, page = updater.latest()
        except Exception:
            return  # offline: stay silent, the button still works
        if url and updater.is_newer(tag):
            self.update_info = (tag, url)
            self.root.after(0, lambda: self.update_btn.configure(text=f"Update to {tag}", fg_color=ACC,
                                                                   text_color=BASE, hover_color=ACC_HOVER))

    def check_update(self):
        self.flash("Checking for updates…")

        def work():
            try:
                tag, url, page = updater.latest()
            except Exception as e:
                self.root.after(0, self.flash, f"Update check failed:\n{e}")
                return
            if not url or not updater.is_newer(tag):
                self.root.after(0, self.flash, f"✓ You're up to date (v{VERSION})")
                return
            self.root.after(0, self.offer_update, tag, url)

        threading.Thread(target=work, daemon=True).start()

    def offer_update(self, tag, url):
        if not messagebox.askyesno("Update available", f"Version {tag} is available (you have v{VERSION}).\n\n"
                                   "Download and install it now? The screen restarts for a moment."):
            self.flash("")
            return
        self.flash("Downloading update…")

        def work():
            try:
                exe = updater.download(url, progress=lambda f: self.root.after(0, self.flash, f"Downloading… {f * 100:.0f}%"))
            except Exception as e:
                self.root.after(0, self.flash, f"Download failed:\n{e}")
                return
            self.root.after(0, self.install_update, exe)

        threading.Thread(target=work, daemon=True).start()

    def install_update(self, exe):
        if updater.run_installer(exe):
            self.flash("Installing…")
            self.root.after(1500, self.root.destroy)  # the installer closes old copies anyway
        else:
            self.flash("Install was cancelled")

    def apply(self):
        try:
            cfg = self.collect()
            save(cfg, self.path)
            note = "" if self.small else self.apply_orientation(cfg["orientation"])
            self.flash("✓ Saved\nThe LCD updates in 2 s" + note)
        except (OSError, ValueError, tk.TclError) as e:
            messagebox.showerror("Save", str(e))

    def switch_screen(self, label):
        """Rebuild the window for the other screen's settings file."""
        screen = next(k for k, v in self.screens.items() if v["label"] == label)
        if screen == self.screen:
            return
        for w in self.root.winfo_children():
            w.destroy()
        Settings(self.root, screen)

    def reset(self):
        if messagebox.askyesno("Reset", f"Reset all {self.screens[self.screen]['name']} settings to defaults? (the video stays)"):
            cfg = json.loads(json.dumps(dash.DEFAULTS))
            cfg.update(json.loads(json.dumps(EXTRA_DEFAULTS.get(self.screen, {}))))
            cfg["media"]["path"] = self.media_path.get()
            save(cfg, self.path)
            for w in self.root.winfo_children():
                w.destroy()
            Settings(self.root, self.screen)


def main():
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        pass
    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    Settings(root)
    try:  # dark title bar even when Windows itself is in light mode
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        root.withdraw()
        root.deiconify()  # repaint so the new title bar colour shows
    except (OSError, AttributeError, NameError):
        pass
    root.mainloop()


if __name__ == "__main__":
    main()
