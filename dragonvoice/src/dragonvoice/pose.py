"""What the dragon is doing in one frame, independent of how a particular dragon is built.

The motion engine produces a Pose 50 times per second; each dragon's hardware profile
(robots/v1.py, robots/v2.py...) turns it into commands for its own mechanism.
"""

from __future__ import annotations

from dataclasses import dataclass, fields


@dataclass
class Pose:
    turn: float = 0.0    # head yaw, -1 .. 1 (full travel of that dragon)
    pitch: float = 0.0   # head down .. up, -1 .. 1
    lean: float = 0.0    # head roll / sideways tilt, -1 .. 1
    jaw: float = 0.0     # 0 closed .. 1 open
    eyes: float = 0.0    # eye brightness, 0 .. 1
    blink: float = 0.0   # 0 eyes open .. 1 eyelids closed
    gaze_x: float = 0.0  # where the eyes look inside the head: -1 left .. 1 right
    gaze_y: float = 0.0  #                                      -1 down .. 1 up


POSE_FIELDS = tuple(f.name for f in fields(Pose))
