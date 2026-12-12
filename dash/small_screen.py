"""Runner for the second panel: a Thermalright 87AD:70DB USB LCD (the 5.5" 960x540).

It isn't a Windows display, so the dashboard is drawn as an image (ImageDashboard, same
sections and style as the big screen, own settings in custom_small.json), the video frame is
pasted in, the result is turned for the chosen orientation and sent as JPEG.
"""
from __future__ import annotations

import io
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
import lcd_dashboard as dash  # noqa: E402
import media  # noqa: E402
from bulk_lcd import BulkLcd  # noqa: E402

VIDEO_FPS = 20          # bulk USB comfortably carries ~20 JPEG frames/s at 960x540
KEEPALIVE_S = 0.5       # the panel shows its logo ~2 s after the last frame
BASE_REFRESH_S = 2.0    # stats/settings redraw, like the big screen
RETRY_S = 5.0
JPEG_QUALITY = 85


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] [5.5in] {msg}", flush=True)


def orient(img, portrait: bool, flip: bool):
    """Turn the drawn view into the panel's native landscape frame."""
    if portrait:
        img = img.transpose(media.Image.Transpose.ROTATE_90)
    if flip:
        img = img.transpose(media.Image.Transpose.ROTATE_180)
    return img


def stream(lcd: BulkLcd, stop: threading.Event):
    W, H = lcd.resolution
    view = slot = src = None
    src_key, base, base_at = None, None, 0.0
    portrait = flip = False
    while not stop.is_set():
        t0 = time.perf_counter()
        if time.time() - base_at >= BASE_REFRESH_S:
            cfg = dash.load_custom(dash.SMALL_PATH)
            portrait = cfg.get("orientation") == "portrait"
            vw, vh = (H, W) if portrait else (W, H)
            if view is None:
                view = dash.ImageDashboard(vw, vh)
            view.resize(vw, vh)
            base, base_at = view.render(cfg), time.time()
            slot = view.player
            # TRCC turns SUB 5/7 panels 180°, but the user's 960x540 (SUB 7) is upright unturned
            flip = bool(cfg.get("flip"))
            key = (slot.path, slot.fit)
            if key != src_key:
                if src:
                    src.close()
                src, src_key = (media.VideoSource(slot.path) if slot.path and os.path.isfile(slot.path) else None), key
        img = base
        if src and slot.box:
            x, y, w, h = slot.box
            frame = src.frame(w, h, slot.fit or "cover")
            if frame is not None:
                img = base.copy()
                img.paste(frame, (x, y))
        buf = io.BytesIO()
        orient(img, portrait, flip).save(buf, "JPEG", quality=JPEG_QUALITY)
        lcd.send_jpeg(buf.getvalue())
        period = 1 / VIDEO_FPS if (src and src.animated and slot.box) else KEEPALIVE_S
        stop.wait(max(0.0, period - (time.perf_counter() - t0)))


def run(stop: threading.Event | None = None):
    """Keep the panel fed; quietly waits while it is unplugged or busy (e.g. TRCC owns it)."""
    stop = stop or threading.Event()
    announced = False
    while not stop.is_set():
        try:
            lcd = BulkLcd().open()
        except Exception as e:
            if not announced:
                log(f"waiting for the panel: {e}")
                announced = True
            stop.wait(RETRY_S)
            continue
        announced = False
        log(f"connected PM={lcd.pm} SUB={lcd.sub} {lcd.resolution[0]}x{lcd.resolution[1]}")
        try:
            stream(lcd, stop)
        except Exception as e:
            log(f"stream stopped: {type(e).__name__}: {e}")
        finally:
            lcd.close()
        stop.wait(2.0)


def start() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run, args=(stop,), daemon=True, name="small-screen").start()
    return stop


if __name__ == "__main__":
    import hw_info
    hw_info.snapshot()
    stop = start()
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    time.sleep(secs)
    stop.set()
    time.sleep(1)
