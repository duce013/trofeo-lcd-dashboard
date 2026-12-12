"""ARGB lighting through OpenRGB's SDK server (127.0.0.1:6742).

OpenRGB detects the hardware (motherboard ARGB headers, GPU, RAM, ...); this module keeps its
server running, lists devices, applies colors/modes, and remembers the setup in rgb.json so the
logon task can put it back after a reboot.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time

DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", "."), "TrofeoLCD")
RGB_PATH = os.path.join(DATA_DIR, "rgb.json")
HOST, PORT = "127.0.0.1", 6742
OPENRGB_CANDIDATES = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "OpenRGB", "OpenRGB.exe"),
                      os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "OpenRGB", "OpenRGB.exe"),
                      os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "OpenRGB", "OpenRGB.exe")]
NO_WINDOW = 0x08000000
SETTLE_S = 0.3      # pause between a mode change and its colors
QUIET_S = 3         # rgb.json must be unchanged this long before the keeper re-applies it
REASSERT_S = 300    # and it re-applies anyway this often (GPU dark after sleep / driver reset)
MAX_ZONE_LEDS = 300  # OpenRGB's lib doesn't expose each header's limit; it rejects too-large sizes itself


def openrgb_exe() -> str | None:
    return next((p for p in OPENRGB_CANDIDATES if os.path.isfile(p)), None)


def server_up(timeout=0.5) -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=timeout):
            return True
    except OSError:
        return False


OPENRGB_CFG = os.path.join(os.environ.get("APPDATA", ""), "OpenRGB", "OpenRGB.json")


def disable_openrgb_autoprofile() -> bool:
    """OpenRGB can load its own saved profile at start ("setprofile": true), which fights our colors.
    Flip only that key (text edit: the file can contain duplicate keys a JSON round-trip would lose)."""
    try:
        with open(OPENRGB_CFG, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return False
    new = text.replace('"setprofile": true', '"setprofile": false')
    if new == text:
        return False
    with open(OPENRGB_CFG + ".trofeo-backup", "w", encoding="utf-8") as f:
        f.write(text)  # one-step undo
    with open(OPENRGB_CFG, "w", encoding="utf-8") as f:
        f.write(new)
    return True


def ensure_server(wait_s=60) -> bool:
    """Make sure OpenRGB runs with its SDK server; restarts it hidden if it runs without one.
    Needs admin (OpenRGB's manifest asks for it), which the logon task has."""
    if server_up():
        return True
    exe = openrgb_exe()
    if not exe:
        return False
    subprocess.run(["taskkill", "/IM", "OpenRGB.exe", "/F"], capture_output=True, creationflags=NO_WINDOW)
    time.sleep(1.5)
    subprocess.Popen([exe, "--server", "--startminimized"], creationflags=NO_WINDOW)
    end = time.time() + wait_s
    while time.time() < end:
        if server_up():
            time.sleep(3)  # let it finish detecting devices
            return True
        time.sleep(1)
    return False


def hex_to_rgb(h: str, gain=None):
    """'#rrggbb' -> RGBColor, with optional per-device calibration gains {'r','g','b'} in percent:
    LEDs on different parts render the same value differently, gains make them match."""
    from openrgb.utils import RGBColor
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    if gain:
        r, g, b = (min(255, round(v * float(gain.get(k, 100)) / 100)) for v, k in ((r, "r"), (g, "g"), (b, "b")))
    return RGBColor(r, g, b)


def load() -> dict:
    try:
        with open(RGB_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = RGB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, RGB_PATH)


def device_keys(devices) -> list[str]:
    """Stable keys; identical devices (two RAM sticks) get #0, #1 in OpenRGB order."""
    seen, keys = {}, []
    for d in devices:
        n = seen.get(d.name, 0)
        seen[d.name] = n + 1
        keys.append(f"{d.name}#{n}")
    return keys


def mode_info(mode) -> dict:
    """What a mode lets you set. Ranges keep OpenRGB's order: (slowest, fastest) / (dimmest, brightest);
    some boards count speed downwards (ASRock: 255 -> 0)."""
    def rng(lo, hi):
        a, b = getattr(mode, lo, None), getattr(mode, hi, None)
        return (a, b) if a is not None and b is not None and a != b else None
    cm = getattr(getattr(mode, "color_mode", None), "name", "")
    return {"speed": rng("speed_min", "speed_max"), "brightness": rng("brightness_min", "brightness_max"),
            "per_led": cm == "PER_LED", "mode_colors": cm == "MODE_SPECIFIC",
            "colors": cm in ("PER_LED", "MODE_SPECIFIC"), "n_colors": getattr(mode, "colors_min", None) or 1}


PATTERNS = ("solid", "segments", "gradient", "alternate")


def pattern_colors(colors: list[str], n: int, pattern: str) -> list[str]:
    """Spread several colors over n LEDs: solid / segments (equal blocks) / gradient / alternate."""
    colors = [c for c in colors if c] or ["#000000"]
    if n <= 0:
        return []
    if pattern == "solid" or len(colors) == 1:
        return [colors[0]] * n
    if pattern == "alternate":
        return [colors[i % len(colors)] for i in range(n)]
    if pattern == "segments":
        return [colors[min(len(colors) - 1, i * len(colors) // n)] for i in range(n)]
    rgbs = [tuple(int(c.lstrip("#")[j:j + 2], 16) for j in (0, 2, 4)) for c in colors]  # gradient
    out = []
    for i in range(n):
        pos = i / max(1, n - 1) * (len(rgbs) - 1)
        a, t = int(pos), pos - int(pos)
        b = min(a + 1, len(rgbs) - 1)
        out.append("#%02x%02x%02x" % tuple(round(rgbs[a][k] + (rgbs[b][k] - rgbs[a][k]) * t) for k in range(3)))
    return out


def colors_of(cfg: dict) -> list[str]:
    """Color list from a device/zone setting; older files stored a single 'color'."""
    return list(cfg.get("colors") or ([cfg["color"]] if cfg.get("color") else []))


def scale(pct, rng):
    """0-100 % from the settings window -> the device's own value for that mode."""
    lo, hi = rng
    return round(lo + (hi - lo) * max(0, min(100, float(pct))) / 100)


class Rgb:
    """A connection to OpenRGB; calls raise if it went away."""

    def __init__(self, name="TrofeoLCD"):
        from openrgb import OpenRGBClient
        self.client = OpenRGBClient(HOST, PORT, name)

    @property
    def devices(self):
        return self.client.devices

    def describe(self) -> list[dict]:
        out = []
        for key, d in zip(device_keys(self.devices), self.devices):
            out.append({"key": key, "name": d.name, "type": d.type.name, "leds": len(d.leds),
                        "active": d.modes[d.active_mode].name if d.modes else "",
                        "modes": [m.name for m in d.modes],
                        "zones": [{"name": z.name, "leds": len(z.leds), "type": z.type.name,
                                   "min": getattr(z, "leds_min", None), "max": getattr(z, "leds_max", None)}
                                  for z in d.zones]})
        return out

    def mode(self, key: str, name: str):
        d = self.devices[device_keys(self.devices).index(key)]
        return next((m for m in d.modes if m.name == name), None)

    def apply(self, key: str, cfg: dict):
        """cfg: {mode, color, zones: {zone: color}, speed, brightness, sizes: {zone: leds}}."""
        if cfg.get("enabled") is False:  # left to its own firmware / vendor app
            return
        d = self.devices[device_keys(self.devices).index(key)]
        for z in d.zones:  # addressable headers: tell OpenRGB how many LEDs are really connected
            n = (cfg.get("sizes") or {}).get(z.name)
            if n and 1 <= int(n) <= MAX_ZONE_LEDS and int(n) != len(z.leds):
                z.resize(int(n))
        mode = next((m for m in d.modes if m.name == (cfg.get("mode") or "Static")), None)
        if mode is None:
            return
        info = mode_info(mode)
        if cfg.get("speed") is not None and info["speed"]:
            mode.speed = scale(cfg["speed"], info["speed"])
        if cfg.get("brightness") is not None and info["brightness"]:
            mode.brightness = scale(cfg["brightness"], info["brightness"])
        colors, gain = colors_of(cfg), cfg.get("gain")
        if colors and info["mode_colors"]:  # effects with their own color slots (e.g. RAM Color Pulse)
            k = max(1, info["n_colors"])
            mode.colors = [hex_to_rgb(colors[i % len(colors)], gain) for i in range(k)]
        d.set_mode(mode)
        if not colors or not info["per_led"]:
            return
        time.sleep(SETTLE_S)  # some controllers (ASUS GPU) drop colors sent right after a mode change
        pattern = cfg.get("pattern") or "solid"
        zones = cfg.get("zones") or {}
        for z in d.zones:  # a zone's own colors/pattern when set, else the device's
            zc = zones.get(z.name)
            if isinstance(zc, str):  # older files: one color per zone
                zc = {"colors": [zc]}
            zcolors, zpattern = (colors_of(zc), zc.get("pattern") or pattern) if zc else (colors, pattern)
            leds = pattern_colors(zcolors or colors, len(z.leds), zpattern)
            if leds:
                rgbs = [hex_to_rgb(c, gain) for c in leds]
                for _ in range(2 if d.type.name == "GPU" else 1):  # GPUs over SMBus can miss a write
                    z.set_colors(rgbs)

    def apply_all(self, data: dict) -> int:
        keys, n = device_keys(self.devices), 0
        items = sorted((data.get("devices") or {}).items(), key=lambda kv: "GPU" in kv[0].upper() or "RADEON" in kv[0].upper())
        for key, cfg in items:  # GPU last: its slow SMBus writes don't delay the rest
            if key in keys:  # a device that isn't connected now is skipped, its settings kept
                self.apply(key, cfg)
                n += 1
        return n

    def close(self):
        try:
            self.client.disconnect()
        except Exception:
            pass


def keeper(stop: threading.Event, log=print):
    """Logon task thread: keep OpenRGB's server up and put rgb.json's lighting back.

    The settings window applies changes live itself, so this only re-applies when the file has been
    quiet for a few seconds (no storm of re-sends while you click around) and every few minutes
    (some GPUs go dark after sleep or a driver reset)."""
    if disable_openrgb_autoprofile():
        log("[rgb] turned off OpenRGB's own startup profile (it fought our colors)")
    applied_mtime, applied_at, announced = None, 0.0, False
    while not stop.is_set():
        if not os.path.isfile(RGB_PATH):
            stop.wait(5)
            continue
        if not ensure_server():
            if not announced:
                log("[rgb] OpenRGB not found or its server did not start")
                announced = True
            stop.wait(30)
            continue
        mtime = os.path.getmtime(RGB_PATH)
        changed = mtime != applied_mtime and time.time() - mtime > QUIET_S
        if changed or time.time() - applied_at > REASSERT_S:
            try:
                r = Rgb("TrofeoLCD-keeper")
                n = r.apply_all(load())
                r.close()
                if changed:
                    log(f"[rgb] applied lighting to {n} device(s)")
                applied_mtime, applied_at, announced = mtime, time.time(), False
            except Exception as e:
                log(f"[rgb] apply failed: {type(e).__name__}: {e}")
                stop.wait(10)
        stop.wait(2)


def start(log=print) -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=keeper, args=(stop, log), daemon=True, name="rgb").start()
    return stop


if __name__ == "__main__":
    assert device_keys([type("D", (), {"name": "RAM"})(), type("D", (), {"name": "RAM"})(),
                        type("D", (), {"name": "GPU"})()]) == ["RAM#0", "RAM#1", "GPU#0"]
    print("server up:", server_up(), "| exe:", openrgb_exe())
    r = Rgb("TrofeoLCD-test")
    for dev in r.describe():
        print(dev["key"], dev["type"], dev["leds"], "|", ", ".join(f"{z['name']}({z['leds']} {z['min']}-{z['max']})" for z in dev["zones"]))
    for key, name in (("Corsair Vengeance RGB DDR5#0", "Color Pulse"), ("ASRock B760M PG Riptide#0", "Breathing")):
        m = r.mode(key, name)
        print(key, name, "->", mode_info(m) if m else "n/a")
    r.close()
