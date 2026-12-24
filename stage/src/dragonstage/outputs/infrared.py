"""Infrared through a Broadlink RM4 Mini: scenes press buttons learned from a real remote (candles...).

Infrared is one-way: there is no telling whether the candles received a command, or what colour they are.
Learned buttons are kept in ir_codes.json, next to the config.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import broadlink
from broadlink.exceptions import BroadlinkException, ReadError, StorageError

log = logging.getLogger(__name__)

GAP_S = 0.4          # cheap receivers miss a command that follows another too closely
ERRORS = (BroadlinkException, OSError, ValueError)


def codes_file(root: Path) -> Path:
    return root / "ir_codes.json"


def load_codes(root: Path) -> dict[str, str]:
    path = codes_file(root)
    return json.loads(path.read_text()) if path.exists() else {}


def save_code(root: Path, button: str, packet: bytes) -> None:
    codes = load_codes(root) | {button: packet.hex()}
    temporary = root / ".ir_codes.tmp"
    temporary.write_text(json.dumps(codes, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, codes_file(root))


def connect(host: str):
    device = broadlink.hello(host, timeout=3)
    if not hasattr(device, "send_data"):
        raise ValueError(f"the device at {host} ({device.model}) cannot send infrared")
    if device.is_locked:
        raise ValueError("the hub is locked: turn off 'Lock device' in its settings in the Broadlink app")
    device.auth()
    device.timeout = 3
    return device


def learn(device, timeout_s: float = 20) -> bytes:
    """Wait for a button press on a remote pointed at the hub."""
    device.enter_learning()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        time.sleep(0.5)
        try:
            return device.check_data()
        except (ReadError, StorageError):      # nothing received yet
            continue
    raise ValueError("no infrared received; hold the remote a few centimetres from the hub and press briefly")


class Infrared:
    def __init__(self, host: str, root: Path, on_status: Callable[[str], None]):
        self.host, self.root, self.on_status = host, root, on_status
        self.buttons: list[str] = []
        self.wake = asyncio.Event()
        self.device = None

    def press(self, buttons: list[str]) -> None:
        """Replaces what is still waiting: only the latest scene's colours matter."""
        self.buttons = list(buttons)
        self.wake.set()

    def _send(self, button: str) -> None:
        code = load_codes(self.root).get(button)
        if code is None:
            raise ValueError(f"button {button!r} has not been learned: stage ir-learn {button}")
        for attempt in (0, 1):
            try:
                if self.device is None:
                    self.device = connect(self.host)
                self.device.send_data(bytes.fromhex(code))
                return
            except (BroadlinkException, OSError):      # the hub restarted: log in again, once
                self.device = None
                if attempt:
                    raise

    async def run(self) -> None:
        while True:
            await self.wake.wait()
            self.wake.clear()
            while self.buttons:
                button = self.buttons.pop(0)
                try:
                    await asyncio.to_thread(self._send, button)
                    self.on_status("ok")
                except ERRORS as error:
                    self.on_status(str(error) or type(error).__name__)
                await asyncio.sleep(GAP_S)
