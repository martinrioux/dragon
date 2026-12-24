"""LED strip driven by WLED, over its realtime UDP protocol (WLED falls back to its own preset if we stop)."""

from __future__ import annotations

import logging
import socket
import time

from ..config import Config

log = logging.getLogger(__name__)

UDP_PORT = 21324
DNRGB = 4               # protocol with a start index, up to 489 LEDs per packet
HOLD_S = 2


class Wled:
    def __init__(self, config: Config, port: int = UDP_PORT):
        self.address = (config.wled.host, port)
        self.leds = config.wled.leds
        self.fixtures = [f for f in config.fixtures if f.output == "wled"]
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setblocking(False)
        self.last = b""
        self.sent = 0.0

    def update(self, frame: dict, smoke: dict) -> None:
        pixels = bytearray(3 * self.leds)
        for fixture in self.fixtures:
            color = bytes(round(255 * c) for c in frame[fixture.id])
            end = min(self.leds, fixture.start + (fixture.count or self.leds))
            pixels[3 * fixture.start : 3 * end] = color * max(0, end - fixture.start)
        now = time.monotonic()
        if bytes(pixels) == self.last and now - self.sent < HOLD_S / 2:
            return
        self.last, self.sent = bytes(pixels), now
        for start in range(0, self.leds, 489):
            header = bytes([DNRGB, HOLD_S, start >> 8, start & 255])
            try:
                self.socket.sendto(header + self.last[3 * start : 3 * (start + 489)], self.address)
            except OSError as error:
                log.debug("wled: %s", error)

    def close(self) -> None:
        self.socket.close()
