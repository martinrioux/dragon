"""Dragon v2: tentacle (continuum) neck, OLED eyes.

Only runs with --dry-run for now: speech, moods, Twitch and HTTP control all work, and --trace
records the motion, but driving the real neck needs the mechanism details and a firmware
(see hardware/dragon_v2/README.md).
"""

from __future__ import annotations

from ..pose import POSE_FIELDS, Pose
from .base import Robot
from .link import DryLink


class DragonV2(Robot):
    model = "v2"
    firmware_hint = "hardware/dragon_v2/firmware"
    axes = {
        "turn": (-1, 1), "pitch": (-1, 1), "lean": (-1, 1), "jaw": (0, 1),
        "eyes": (0, 1), "blink": (0, 1), "gaze_x": (-1, 1), "gaze_y": (-1, 1),
    }  # fmt: skip

    def __init__(self, cfg, link, trace_path=None):
        if not isinstance(link, DryLink):
            link.close()
            raise ValueError("dragon v2 only works with --dry-run for now (see hardware/dragon_v2/README.md)")
        super().__init__(cfg, link, trace_path)

    def encode(self, pose: Pose) -> bytes:
        """Placeholder: the pose itself, in thousandths. Tentacle kinematics will replace it."""
        return ("P " + " ".join(str(round(1000 * getattr(pose, name))) for name in POSE_FIELDS) + "\n").encode()

    def smoke(self, duration_ms: int) -> None:
        self.link.write(f"S {max(1, min(1000, duration_ms))}\n".encode())

    def set_mood(self, mood: str) -> None:
        self.link.write(f"M {mood}\n".encode())
