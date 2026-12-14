"""What every dragon hardware profile provides to the rest of dragonvoice."""

from __future__ import annotations

import time

from ..config import RigConfig
from ..pose import POSE_FIELDS, Pose


class Robot:
    model = ""
    firmware_hint = ""   # shown when the controller does not answer
    # axes `dragon calibrate` lets you move, with their range
    axes: dict[str, tuple[float, float]] = {}

    def __init__(self, cfg: RigConfig, link, trace_path: str | None = None):
        self.cfg = cfg
        self.link = link
        self.trace = open(trace_path, "w") if trace_path else None
        self.start = time.monotonic()
        if self.trace:
            self.trace.write("t," + ",".join(POSE_FIELDS) + ",command\n")

    # -- implemented by each dragon ------------------------------------------

    def encode(self, pose: Pose) -> bytes:
        """One frame of motion -> the command line for the controller."""
        raise NotImplementedError

    def smoke(self, duration_ms: int) -> None:
        pass

    def set_mood(self, mood: str) -> None:
        """Mood changed (eye colour, OLED expression...)."""

    def on_connect(self) -> None:
        """The controller (re)connected: resend anything it does not remember."""

    def send_raw(self, values: list[str]) -> str:
        """`raw ...` in `dragon calibrate`: drive actuators directly. Returns what was sent."""
        raise ValueError("raw mode is not available for this dragon")

    # -- shared --------------------------------------------------------------

    def send(self, pose: Pose) -> None:
        command = self.encode(pose)
        if self.trace:
            values = ",".join(f"{getattr(pose, name):.3f}" for name in POSE_FIELDS)
            self.trace.write(f"{time.monotonic() - self.start:.3f},{values},{command.decode().strip()}\n")
        self.link.write(command)

    def describe(self, pose: Pose) -> str:
        return self.encode(pose).decode().strip()

    def close(self) -> None:
        if self.trace:
            self.trace.close()
        self.link.close()
