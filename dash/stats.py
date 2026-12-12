"""Background numbers for the extra dashboard sections: network speed, CPU/GPU history,
disk usage and weather. One thread samples once a second; drawing code only reads."""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from collections import deque

import psutil

import hw_info

HISTORY = 60  # seconds of graph history
WEATHER_EVERY_S = 15 * 60
_hist = {k: deque(maxlen=HISTORY) for k in ("cpu_load", "cpu_temp", "gpu_load", "gpu_temp", "down", "up")}
_now: dict = {}
_weather: dict = {}
_lock = threading.Lock()
_started = False
_city = ""

# WMO weather codes -> short text (open-meteo)
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
       51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 61: "Rain", 63: "Rain", 65: "Heavy rain",
       71: "Snow", 73: "Snow", 75: "Heavy snow", 80: "Showers", 81: "Showers", 82: "Showers",
       95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def fmt_rate(bps: float) -> str:
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if bps < 1024 or unit == "GB/s":
            return f"{bps:.0f} {unit}" if unit == "B/s" else f"{bps:.1f} {unit}"
        bps /= 1024
    return ""


def _sample_loop():
    last = psutil.net_io_counters()
    last_t = time.time()
    while True:
        time.sleep(1)
        cur, t = psutil.net_io_counters(), time.time()
        dt = max(1e-3, t - last_t)
        down, up = (cur.bytes_recv - last.bytes_recv) / dt, (cur.bytes_sent - last.bytes_sent) / dt
        last, last_t = cur, t
        m = hw_info.metrics()
        if "cpu_load" not in m:  # LHM not ready (or no admin): psutil still knows the load
            m["cpu_load"] = psutil.cpu_percent()
        with _lock:
            _now.update(m, down=down, up=up)
            for k in _hist:
                if k in _now:
                    _hist[k].append(_now[k])


def _weather_loop():
    while True:
        city = _city
        if city:
            try:
                q = urllib.parse.quote(city)
                with urllib.request.urlopen(f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1", timeout=15) as r:
                    place = (json.load(r).get("results") or [None])[0]
                if place:
                    url = ("https://api.open-meteo.com/v1/forecast?latitude={}&longitude={}"
                           "&current=temperature_2m,weather_code,relative_humidity_2m,wind_speed_10m"
                           ).format(place["latitude"], place["longitude"])
                    with urllib.request.urlopen(url, timeout=15) as r:
                        cur = json.load(r).get("current") or {}
                    with _lock:
                        _weather.clear()
                        _weather.update(city=place.get("name", city), temp=cur.get("temperature_2m"),
                                        text=WMO.get(cur.get("weather_code"), ""), hum=cur.get("relative_humidity_2m"),
                                        wind=cur.get("wind_speed_10m"), for_city=city)
            except Exception as e:
                with _lock:
                    _weather.update(error=str(e)[:60], for_city=city)
        for _ in range(WEATHER_EVERY_S):  # wake early when the city changes
            time.sleep(1)
            if _city != city:
                break


def start():
    global _started
    if not _started:
        _started = True
        hw_info.snapshot()
        threading.Thread(target=_sample_loop, daemon=True, name="stats").start()
        threading.Thread(target=_weather_loop, daemon=True, name="weather").start()


def now() -> dict:
    start()
    with _lock:
        return dict(_now)


def history(key: str) -> list:
    start()
    with _lock:
        return list(_hist.get(key, ()))


def weather(city: str) -> dict:
    global _city
    start()
    _city = (city or "").strip()
    with _lock:
        return dict(_weather) if _weather.get("for_city") == _city else {}


def disks() -> list:
    """[(mount, used_bytes, total_bytes)] for fixed drives."""
    out = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        out.append((p.mountpoint.rstrip("\\"), u.used, u.total))
    return out


if __name__ == "__main__":
    assert fmt_rate(512) == "512 B/s" and fmt_rate(2048) == "2.0 KB/s" and fmt_rate(3 * 1024 ** 2) == "3.0 MB/s"
    start()
    time.sleep(4)
    print("now:", {k: round(v, 1) for k, v in now().items()})
    print("disks:", [(m, round(u / 2 ** 30), round(t / 2 ** 30)) for m, u, t in disks()])
    weather("Tbilisi")
    time.sleep(4)
    print("weather:", weather("Tbilisi"))
