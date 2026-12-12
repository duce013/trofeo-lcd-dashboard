"""Driver for Turing Smart Screen 3.5" (revision A, USB serial 1A86:5722 "USB35INCHIPSV2", 320x480).

Protocol from mathoudebine/turing-smart-screen-python (library/lcd/lcd_comm_rev_a.py):
serial 115200 8N1 with RTS/CTS; every command is 6 bytes packing x, y, ex, ey (10 bits each)
and a command code; DISPLAY_BITMAP is followed by the region's pixels as little-endian RGB565.
The link is slow (a full frame is 300 KB), so send_image() only sends the bands that changed.
"""
from __future__ import annotations

import numpy as np
import serial
from serial.tools.list_ports import comports

VID, PID, SERIAL_NO = 0x1A86, 0x5722, "USB35INCHIPSV2"
HELLO, SET_BRIGHTNESS, SET_ORIENTATION, DISPLAY_BITMAP = 69, 110, 121, 197
SCREEN_OFF, SCREEN_ON = 108, 109
SIZES = {bytes([1] * 6): (320, 480), bytes([2] * 6): (480, 800), bytes([3] * 6): (600, 1024)}
BAND = 16  # rows per dirty-check band


def find_port() -> str | None:
    for p in comports():
        if p.serial_number == SERIAL_NO or (p.vid, p.pid) == (VID, PID):
            return p.device
    return None


def command(cmd: int, x: int = 0, y: int = 0, ex: int = 0, ey: int = 0) -> bytes:
    return bytes([x >> 2, ((x & 3) << 6) + (y >> 4), ((y & 15) << 4) + (ex >> 6),
                  ((ex & 63) << 2) + (ey >> 8), ey & 255, cmd])


def rgb565le(img) -> bytes:
    a = np.asarray(img.convert("RGB"), dtype=np.uint16)
    v = ((a[..., 0] >> 3) << 11) | ((a[..., 1] >> 2) << 5) | (a[..., 2] >> 3)
    return v.astype("<u2").tobytes()


class TuringLcd:
    def __init__(self):
        self.ser = None
        self.size = (320, 480)   # native portrait width x height
        self.prev = None         # last frame sent, as an RGB565 numpy array

    @staticmethod
    def present() -> bool:
        return find_port() is not None

    def open(self):
        port = find_port()
        if not port:
            raise IOError("Turing screen (1A86:5722) not connected")
        self.ser = serial.Serial(port, 115200, timeout=1, rtscts=True)
        self.ser.write(bytes([HELLO] * 6))
        self.size = SIZES.get(self.ser.read(6), (320, 480))  # the original 3.5" does not answer
        self.ser.reset_input_buffer()
        w, h = self.size  # keep the panel in portrait; landscape views are rotated in software
        buf = bytearray(16)
        buf[0:6] = command(SET_ORIENTATION)
        buf[6:11] = bytes([100, w >> 8, w & 255, h >> 8, h & 255])
        self.ser.write(bytes(buf))
        self.prev = None
        return self

    def brightness(self, percent: int):
        level = int(255 - max(0, min(100, percent)) / 100 * 255)  # the panel counts 0 = brightest
        self.ser.write(command(SET_BRIGHTNESS, level))

    def _blit(self, pixels: np.ndarray, x: int, y: int):
        h, w = pixels.shape
        self.ser.write(command(DISPLAY_BITMAP, x, y, x + w - 1, y + h - 1))
        data = pixels.astype("<u2").tobytes()
        step = self.size[0] * 8
        for i in range(0, len(data), step):
            self.ser.write(data[i:i + step])

    def send_image(self, img) -> int:
        """Send a native-size image, only the bands that changed; returns how many bands went out."""
        a = np.frombuffer(rgb565le(img), dtype="<u2").reshape(img.size[1], img.size[0])
        sent, y, h = 0, 0, a.shape[0]
        while y < h:  # group consecutive changed bands into one transfer
            if self.prev is not None and np.array_equal(a[y:y + BAND], self.prev[y:y + BAND]):
                y += BAND
                continue
            y1 = y + BAND
            while y1 < h and (self.prev is None or not np.array_equal(a[y1:y1 + BAND], self.prev[y1:y1 + BAND])):
                y1 += BAND
            self._blit(a[y:y1], 0, y)
            sent += (min(y1, h) - y + BAND - 1) // BAND
            y = y1
        self.prev = a
        return sent

    def close(self):
        if self.ser is not None:
            self.ser.close()
            self.ser = None


if __name__ == "__main__":
    c = command(DISPLAY_BITMAP, 0, 0, 319, 479)
    assert c == bytes([0, 0, 4, 0xFD, 0xDF, 197]), c.hex()
    from PIL import Image
    px = np.frombuffer(rgb565le(Image.new("RGB", (2, 1), (255, 0, 0))), dtype="<u2")
    assert list(px) == [0xF800, 0xF800], px
    print("protocol ok; port:", find_port())
