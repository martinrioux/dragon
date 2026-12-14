"""Dragon v2: tentacle (continuum) neck, OLED eyes.

Not written yet: it needs the mechanism details (see v2_hardware/README.md). The Pose already
carries what OLED eyes need (gaze_x, gaze_y, blink, plus the mood through set_mood).
"""

from __future__ import annotations

from .base import Robot


class DragonV2(Robot):
    model = "v2"
    firmware_hint = "v2_hardware/firmware"

    def __init__(self, *args, **kwargs):
        raise ValueError("the dragon v2 hardware profile is not written yet (see v2_hardware/README.md)")
