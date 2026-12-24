"""Dragon v1: roll disc + two-servo differential neck joint + jaw, LED eyes, smoke pump.

Mechanism (from the Bottango project): a vertical back plate carries a disc turned by
ROT_MOTOR, which ROLLS the head around its forward axis. At the end of the neck, SM1/SM2
form a differential pair: moving in opposite directions tilts the head up/down, moving
together turns it left/right.

Firmware: hardware/dragon_v1/firmware/dragon_esp32/dragon_esp32.ino. Protocol, one line per command:
  P <rot> <sm1> <sm2> <jaw> <eyes>   0..1000 each
  C <r> <g> <b> <r> <g> <b>          eye colour, flame colour
  S <ms>                             smoke pump
"""

from __future__ import annotations

from ..motion import MOODS
from ..pose import Pose
from .base import Robot


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


class DragonV1(Robot):
    model = "v1"
    firmware_hint = "hardware/dragon_v1/firmware/dragon_esp32"
    axes = {"turn": (-1, 1), "pitch": (-1, 1), "lean": (-1, 1), "jaw": (0, 1), "eyes": (0, 1)}

    def __init__(self, *args, **kwargs):
        self.colors: bytes | None = None
        super().__init__(*args, **kwargs)

    def channels(self, pose: Pose) -> list[int]:
        """Pose -> the five firmware channels (ROT, SM1, SM2, JAW, eye brightness), each 0..1000.

        turn (left/right) and pitch (up/down) go to the SM1/SM2 differential pair. From the
        Bottango pose blend: up = (SM1 0, SM2 1), down = (1, 0), left = (0, 0), right = (1, 1).
        lean (roll) goes to ROT_MOTOR.
        Gaze is ignored (LED eyes cannot look around); blinking dims the LEDs.
        """
        cfg = self.cfg
        turn = pose.turn * cfg.turn_gain
        pitch = pose.pitch * cfg.pitch_gain
        lean = _clamp(pose.lean * cfg.lean_gain, -1, 1)
        reach = abs(pitch) + abs(turn)  # both share the differential's travel
        if reach > 1:
            pitch /= reach
            turn /= reach
        eyes = _clamp(pose.eyes) * (1 - 0.9 * _clamp(pose.blink))
        values = [
            0.5 + 0.5 * lean,
            0.5 + 0.5 * (turn - pitch),
            0.5 + 0.5 * (turn + pitch),
            cfg.jaw_closed + (cfg.jaw_open - cfg.jaw_closed) * _clamp(pose.jaw),
            eyes * cfg.eyes_max,
        ]
        return [round(1000 * _clamp(v)) for v in values]

    def encode(self, pose: Pose) -> bytes:
        return ("P " + " ".join(map(str, self.channels(pose))) + "\n").encode()

    def describe(self, pose: Pose) -> str:
        return f"channels {self.channels(pose)}  (ROT SM1 SM2 JAW EYES)"

    def send_raw(self, values: list[str]) -> str:
        numbers = [max(0, min(1000, int(v))) for v in values]
        if len(numbers) != 5:
            raise ValueError("raw needs 5 values: ROT SM1 SM2 JAW EYES (0..1000)")
        self.link.write(("P " + " ".join(map(str, numbers)) + "\n").encode())
        return f"channels {numbers}"

    def smoke(self, duration_ms: int) -> None:
        self.link.write(f"S {max(1, min(1000, duration_ms))}\n".encode())

    def set_mood(self, mood: str) -> None:
        eyes, flame = MOODS[mood].eye_rgb, MOODS[mood].flame_rgb
        command = ("C " + " ".join(str(max(0, min(255, int(v)))) for v in (*eyes, *flame)) + "\n").encode()
        if command != self.colors:
            self.colors = command
            self.link.write(command)

    def on_connect(self) -> None:
        if self.colors:
            self.link.write(self.colors)
