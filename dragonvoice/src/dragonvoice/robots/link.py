"""Transports to a dragon's controller: USB serial, the simulator (TCP), or nothing (dry run)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


def identify(reply: bytes) -> str | None:
    """Handshake reply -> dragon model ("v1", "v2"...), or None if it is not a dragon."""
    words = reply.decode(errors="replace").split()
    if not words or words[0] != "DRAGON":
        return None
    model = words[1] if len(words) > 1 else ""
    return {"2": "v1"}.get(model, model)  # early v1 firmware answered "DRAGON 2"


class SerialLink:
    """Line-based link with handshake and automatic reconnection.

    `url` is a serial device (/dev/ttyUSB0) or anything pyserial understands, such as
    socket://localhost:7777 for the simulator.
    """

    RETRY_S = 2.0

    def __init__(self, url: str, baud: int, model: str, firmware_hint: str, on_connect: Callable[[], None] | None = None):
        import serial  # imported here so --dry-run works without pyserial

        self._serial = serial
        self.url, self.baud, self.model, self.firmware_hint = url, baud, model, firmware_hint
        self.on_connect = on_connect
        self.port = None
        self.next_retry = 0.0
        self._open()

    def _open(self) -> None:
        port = self._serial.serial_for_url(self.url, self.baud, timeout=0.3, write_timeout=0.5)
        # Opening the port resets most ESP32 dev boards; wait for the firmware to answer.
        deadline = time.monotonic() + 6.0
        while time.monotonic() < deadline:
            port.write(b"?\n")
            found = identify(port.readline())
            if found is None:
                continue
            if found != self.model:
                port.close()
                raise ConnectionError(
                    f"{self.url} is dragon {found}, but the config says [rig] model = \"{self.model}\""
                )
            port.reset_input_buffer()
            self.port = port
            log.info("dragon %s connected on %s", self.model, self.url)
            if self.on_connect:
                self.on_connect()  # resend state the controller forgets when it restarts
            return
        port.close()
        raise ConnectionError(
            f"no dragon firmware answering on {self.url} (is {self.firmware_hint} flashed and the port right?)"
        )

    def write(self, data: bytes) -> None:
        if self.port is None:
            if time.monotonic() < self.next_retry:
                return
            self.next_retry = time.monotonic() + self.RETRY_S
            try:
                self._open()
            except (OSError, ConnectionError) as error:
                log.warning("dragon still disconnected: %s", error)
                return
        try:
            self.port.write(data)
            if self.port.in_waiting:
                for line in self.port.read(self.port.in_waiting).splitlines():
                    if line.startswith(b"ERR"):
                        log.warning("firmware: %s", line.decode(errors="replace"))
        except OSError as error:
            log.error("lost the dragon link: %s", error)
            try:
                self.port.close()
            except OSError:
                pass
            self.port = None
            self.next_retry = time.monotonic() + self.RETRY_S

    def close(self) -> None:
        if self.port:
            self.port.close()


class DryLink:
    """No hardware: commands are dropped (logged at debug level)."""

    def write(self, data: bytes) -> None:
        if not data.startswith(b"P "):
            log.info("(dry run) %s", data.decode(errors="replace").strip())

    def close(self) -> None:
        pass
