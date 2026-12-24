"""DMX through a USB cable. Runs in its own thread because DMX must be repeated continuously."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from ..config import Config

log = logging.getLogger(__name__)

STALE_S = 1.0    # if the show stops updating, smoke is switched off after this long
RETRY_S = 2.0


def encode(channels: str, rgb: tuple[float, float, float]) -> bytes:
    """A colour as the bytes one spot expects, for its channel layout."""
    r, g, b = rgb
    values = {"f": 1.0, "0": 0.0}
    if "w" in channels:
        values["w"] = min(rgb)
        r, g, b = (c - values["w"] for c in rgb)
    if "d" in channels:      # dimmer channel: keep the colour at full resolution, dim with the dimmer
        values["d"] = max(r, g, b, values.get("w", 0))
        top = values["d"] or 1
        r, g, b = r / top, g / top, b / top
        if "w" in values:
            values["w"] /= top
    values |= {"r": r, "g": g, "b": b}
    return bytes(round(255 * min(1.0, max(0.0, values[c]))) for c in channels)


class Dmx:
    def __init__(self, config: Config, on_status: Callable[[str], None]):
        self.config = config
        self.on_status = on_status
        self.fixtures = [f for f in config.fixtures if f.output == "dmx"]
        self.machines = [m for m in config.smoke if m.output == "dmx"]
        self.lock = threading.Lock()
        self.universe = bytearray(512)
        self.updated = time.monotonic()
        self.running = True
        self.port = None
        self.thread = threading.Thread(target=self._loop, name="dmx", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def update(self, frame: dict, smoke: dict[str, bool]) -> None:
        universe = bytearray(512)
        for fixture in self.fixtures:
            data = encode(fixture.channels, frame[fixture.id])
            universe[fixture.address - 1 : fixture.address - 1 + len(data)] = data
        for machine in self.machines:
            universe[machine.address - 1] = machine.level if smoke[machine.id] else 0
        with self.lock:
            self.universe = universe
            self.updated = time.monotonic()

    def current(self) -> bytes:
        with self.lock:
            universe = bytearray(self.universe)
            stale = time.monotonic() - self.updated > STALE_S
        if stale:
            for machine in self.machines:
                universe[machine.address - 1] = 0
        return bytes(universe)

    def _open(self):
        import serial

        if self.config.dmx.driver == "open":
            return serial.Serial(self.config.dmx.port, 250000, stopbits=serial.STOPBITS_TWO, write_timeout=1)
        return serial.Serial(self.config.dmx.port, 57600, write_timeout=1)

    def _send(self, universe: bytes) -> None:
        data = b"\x00" + universe
        if self.config.dmx.driver == "open":
            self.port.break_condition = True      # at least 88 us; sleep always takes longer than asked
            time.sleep(0.0002)
            self.port.break_condition = False
            time.sleep(0.00002)
            self.port.write(data)
            self.port.flush()
        else:
            self.port.write(b"\x7e\x06" + len(data).to_bytes(2, "little") + data + b"\xe7")

    def _loop(self) -> None:
        period = 1 / self.config.dmx.fps
        while self.running:
            started = time.monotonic()
            try:
                if self.port is None:
                    self.port = self._open()
                    self.on_status("ok")
                self._send(self.current())
            except OSError as error:              # includes serial.SerialException
                self.on_status(str(error))
                self._close()
                time.sleep(RETRY_S)
            time.sleep(max(0.001, period - (time.monotonic() - started)))

    def _close(self) -> None:
        if self.port:
            try:
                self.port.close()
            except OSError:
                pass
        self.port = None

    def close(self) -> None:
        """Everything to zero: many DMX devices keep their last value when the signal stops."""
        self.running = False
        if self.thread.is_alive():
            self.thread.join(timeout=4)
        if self.port:
            try:
                for _ in range(3):
                    self._send(bytes(512))
            except OSError:
                pass
        self._close()
