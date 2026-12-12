"""Runners for the panels that aren't Windows displays:

  5.5"  Thermalright 87AD:70DB USB LCD (960x540), JPEG frames, ~20 fps
  3.5"  Turing Smart Screen rev A (serial 1A86:5722, 320x480), RGB565 bands, only what changed

Each draws its own dashboard as an image (ImageDashboard: same sections and style as the big
screen, own settings file), pastes in the video frame, turns it for the chosen orientation and
sends it. Small panels are drawn at the big screen's design width and scaled down, so the
layout fits instead of overflowing.
"""
from __future__ import annotations

import io
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import lcd_dashboard as dash  # noqa: E402
import media  # noqa: E402
from bulk_lcd import BulkLcd  # noqa: E402
from turing_lcd import TuringLcd  # noqa: E402

BASE_REFRESH_S = 2.0    # stats/settings redraw, like the big screen
RETRY_S = 5.0
DESIGN_WIDTH = 462      # the dashboard's layout is designed for the 9.16" short side
JPEG_QUALITY = 85


def _send_jpeg(lcd, img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=JPEG_QUALITY)
    lcd.send_jpeg(buf.getvalue())


def _open_trofeo():
    import trofeo  # 9.16" Trofeo Vision, LY bulk protocol; it reports problems via SystemExit
    try:
        return trofeo.Trofeo(trofeo.find_device()).open().handshake()
    except SystemExit as e:
        raise IOError(str(e)) from None


def _send_trofeo(t, img):
    t.send_pil(img)


@dataclass(frozen=True)
class Panel:
    tag: str
    name: str
    path: str                          # settings file
    open: Callable[[], object]
    native: Callable[[object], tuple]  # device -> (w, h) as the panel takes frames
    send: Callable[[object, object], None]
    video_fps: float
    idle_s: float                      # resend period with no video (keepalive / stats)
    describe: Callable[[object], str]


PANELS = [
    Panel('9.16in', 'Trofeo Vision 9.16"', dash.CUSTOM_PATH, _open_trofeo, lambda t: (t.width, t.height), _send_trofeo,
          video_fps=24, idle_s=1.0,  # LY panels show their logo ~2-3 s after the last frame
          describe=lambda t: f"PM={t.pm} {t.width}x{t.height}"),
    Panel('5.5in', 'Thermalright 5.5"', dash.SMALL_PATH, lambda: BulkLcd().open(), lambda d: d.resolution, _send_jpeg,
          video_fps=20, idle_s=0.5,  # the 5.5" shows its logo ~2 s after the last frame
          describe=lambda d: f"PM={d.pm} SUB={d.sub} {d.resolution[0]}x{d.resolution[1]}"),
    Panel('3.5in', 'Turing Smart Screen 3.5"', dash.TURING_PATH, lambda: TuringLcd().open(), lambda d: d.size,
          lambda d, img: d.send_image(img),
          video_fps=8, idle_s=1.0,  # serial link: only changed bands are sent, a full frame is ~1.4 s
          describe=lambda d: f"{d.size[0]}x{d.size[1]} on serial"),
]


def log(tag, msg):
    print(f"[{time.strftime('%H:%M:%S')}] [{tag}] {msg}", flush=True)


PANELS_PATH = os.path.join(dash.DATA_DIR, "panels.json")  # what's plugged in, for the settings window
_status_lock = threading.Lock()


def set_status(panel: Panel, connected: bool, size=None):
    """Record a panel as seen (and whether it's connected now); the settings list is built from this."""
    import json
    with _status_lock:
        try:
            with open(PANELS_PATH, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        entry = data.get(panel.tag, {})
        entry.update(name=panel.name, path=panel.path, connected=connected, seen=time.strftime("%Y-%m-%d %H:%M"))
        if size:
            entry["size"] = list(size)
        data[panel.tag] = entry
        tmp = PANELS_PATH + ".tmp"
        try:
            os.makedirs(dash.DATA_DIR, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, PANELS_PATH)
        except OSError:
            pass


def orient(img, native, flip: bool):
    """Turn the drawn view into the panel's native frame."""
    if (img.width > img.height) != (native[0] > native[1]):
        img = img.transpose(media.Image.Transpose.ROTATE_90)
    if flip:
        img = img.transpose(media.Image.Transpose.ROTATE_180)
    return img


def view_size(native, portrait: bool):
    w, h = sorted(native, reverse=not portrait)  # portrait: (short, long); landscape: (long, short)
    return w, h


def stream(panel: Panel, lcd, stop: threading.Event):
    native = panel.native(lcd)
    view = slot = src = overlay = None
    src_key, base, base_at, flip, scale = None, None, 0.0, False, 1.0
    while not stop.is_set():
        t0 = time.perf_counter()
        if time.time() - base_at >= BASE_REFRESH_S:
            cfg = dash.load_custom(panel.path)
            o = cfg.get("orientation")
            # unset ("auto"): very wide panels like the 9.16" are usually mounted standing up
            portrait = o == "portrait" or (o not in ("portrait", "landscape") and native[0] > 3 * native[1])
            vw, vh = view_size(native, portrait)
            scale = max(1.0, DESIGN_WIDTH / min(vw, vh))
            rw, rh = round(vw * scale), round(vh * scale)
            if view is None:
                view = dash.ImageDashboard(rw, rh)
            view.resize(rw, rh)
            base = view.render(cfg)
            overlay = view.overlay  # set when the video fills the screen under the sections
            if scale > 1:
                base = base.resize((vw, vh), media.Image.LANCZOS)
                if overlay is not None:
                    overlay = overlay.resize((vw, vh), media.Image.LANCZOS)
            base_at, slot, flip = time.time(), view.player, bool(cfg.get("flip"))
            key = (slot.path, slot.fit)
            if key != src_key:
                if src:
                    src.close()
                src, src_key = (media.VideoSource(slot.path) if slot.path and os.path.isfile(slot.path) else None), key
        img = base
        if src and slot.box:
            x, y, w, h = (round(v / scale) for v in slot.box)
            frame = src.frame(w, h, slot.fit or "cover")
            if frame is not None:
                if overlay is not None:
                    img = media.Image.new("RGBA", base.size, (0, 0, 0, 255))
                    img.paste(frame, ((base.width - frame.width) // 2, (base.height - frame.height) // 2))
                    img.alpha_composite(overlay)
                    img = img.convert("RGB")
                else:
                    img = base.copy()
                    img.paste(frame, (x, y))
        panel.send(lcd, orient(img, native, flip))
        period = 1 / panel.video_fps if (src and src.animated and slot.box) else panel.idle_s
        stop.wait(max(0.0, period - (time.perf_counter() - t0)))


def run(panel: Panel, stop: threading.Event):
    """Keep one panel fed; quietly waits while it is unplugged or busy (e.g. its vendor app owns it)."""
    announced = False
    while not stop.is_set():
        try:
            lcd = panel.open()
        except Exception as e:
            if not announced:
                log(panel.tag, f"waiting for the panel: {e}")
                announced = True
            stop.wait(RETRY_S)
            continue
        announced = False
        log(panel.tag, f"connected {panel.describe(lcd)}")
        set_status(panel, True, panel.native(lcd))
        try:
            stream(panel, lcd, stop)
        except Exception as e:
            log(panel.tag, f"stream stopped: {type(e).__name__}: {e}")
        finally:
            lcd.close()
            set_status(panel, False)
        stop.wait(2.0)


def start(only: str | None = None) -> threading.Event:
    stop = threading.Event()
    for p in PANELS:
        if only in (None, p.tag):
            threading.Thread(target=run, args=(p, stop), daemon=True, name=f"panel-{p.tag}").start()
    return stop


if __name__ == "__main__":
    assert view_size((960, 540), True) == (540, 960) and view_size((320, 480), False) == (480, 320)
    from PIL import Image
    assert orient(Image.new("RGB", (480, 320)), (320, 480), False).size == (320, 480)
    assert orient(Image.new("RGB", (960, 540)), (960, 540), True).size == (960, 540)
    import hw_info
    hw_info.snapshot()
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    stop = start(sys.argv[2] if len(sys.argv) > 2 else None)
    time.sleep(secs)
    stop.set()
    time.sleep(1)
