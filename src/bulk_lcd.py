"""Driver for Thermalright raw-bulk LCDs, USB 87AD:70DB (e.g. the 5.5" 960x540 panel).

Protocol (USBLCDNEW "ThreadSendDeviceData"), cross-checked against
Lexonight1/thermalright-trcc-linux adapters/device/bulk_lcd.py:
  handshake  write 64 bytes (12 34 56 78, byte 56 = 1) -> read up to 1024 bytes,
             resp[24] = PM (model code, 0 = no panel), resp[36] = SUB (mount variant)
  frame      64-byte header (magic, cmd=2 JPEG, width, height, [56]=2, [60]=payload length)
             + JPEG, written in 16 KiB chunks to EP 0x01, zero-length packet on 512 alignment
The panel falls back to its logo ~2 s after the last frame, so keep sending.
"""
from __future__ import annotations

import struct

import usb.core
import usb.util

VID, PID = 0x87AD, 0x70DB
EP_OUT, EP_IN = 0x01, 0x81
MAGIC = bytes([0x12, 0x34, 0x56, 0x78])
HANDSHAKE = MAGIC + bytes(52) + bytes([1]) + bytes(7)
CHUNK = 16 * 1024
TIMEOUT_MS = 5000

# PM -> native (width, height); everything else in this family is 480x480 (FBL 72).
PM_RESOLUTION = {
    5: (320, 240), 7: (640, 480), 9: (854, 480), 10: (960, 540), 11: (854, 480), 12: (800, 480),
    13: (960, 320), 14: (640, 480), 15: (640, 172), 16: (960, 540), 17: (960, 320), 18: (960, 320),
    20: (854, 480), 32: (320, 320), 63: (1600, 720), 64: (1600, 720), 65: (1920, 462), 66: (1920, 462),
    68: (1280, 480), 69: (1920, 440),
}
RGB565_PMS = {32, 50}  # these take raw RGB565, not JPEG — not supported here


def frame_header(width: int, height: int, payload_len: int) -> bytes:
    h = bytearray(64)
    h[0:4] = MAGIC
    struct.pack_into("<IIII", h, 4, 2, width, height, 0)  # cmd 2 = JPEG
    struct.pack_into("<II", h, 56, 2, payload_len)
    return bytes(h)


def _backend():
    try:
        import libusb_package
        return libusb_package.get_libusb1_backend()
    except Exception:
        return None


class BulkLcd:
    def __init__(self):
        self.dev = None
        self.pm = self.sub = 0
        self.resolution = (480, 480)

    @staticmethod
    def present() -> bool:
        return usb.core.find(idVendor=VID, idProduct=PID, backend=_backend()) is not None

    def open(self):
        dev = usb.core.find(idVendor=VID, idProduct=PID, backend=_backend())
        if dev is None:
            raise IOError("87AD:70DB not connected")
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass  # already configured (WinUSB) — fine
        dev.write(EP_OUT, HANDSHAKE, 1000)
        resp = bytes(dev.read(EP_IN, 1024, 1000))
        if len(resp) < 41 or resp[24] == 0:
            usb.util.dispose_resources(dev)
            raise IOError(f"87AD:70DB handshake rejected (len={len(resp)})")
        self.dev, self.pm, self.sub = dev, resp[24], resp[36]
        if self.pm in RGB565_PMS:
            self.close()
            raise IOError(f"panel PM={self.pm} needs RGB565, not supported")
        self.resolution = PM_RESOLUTION.get(self.pm, (480, 480))
        return self

    def send_jpeg(self, jpeg: bytes):
        w, h = self.resolution
        frame = frame_header(w, h, len(jpeg)) + jpeg
        for off in range(0, len(frame), CHUNK):
            chunk = frame[off:off + CHUNK]
            if self.dev.write(EP_OUT, chunk, TIMEOUT_MS) < len(chunk):
                raise IOError("short USB write")
        if len(frame) % 512 == 0:
            self.dev.write(EP_OUT, b"", TIMEOUT_MS)  # zero-length packet ends the transfer

    def close(self):
        if self.dev is not None:
            usb.util.dispose_resources(self.dev)
            self.dev = None


if __name__ == "__main__":
    hdr = frame_header(960, 540, 1234)
    assert hdr[:4] == MAGIC and struct.unpack_from("<IIII", hdr, 4) == (2, 960, 540, 0)
    assert struct.unpack_from("<II", hdr, 56) == (2, 1234) and len(hdr) == 64
    print("header ok; present:", BulkLcd.present())
