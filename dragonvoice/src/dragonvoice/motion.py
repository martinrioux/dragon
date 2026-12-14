"""Turns "what the dragon is doing right now" into a head pose, 50 times per second.

Layers, added together:
  1. attention  - where the head rests; wanders slowly, follows the mood, drops when asleep
  2. breathing  - a slow, small pitch oscillation
  3. beats      - a small nod on each stressed syllable of the sentence being spoken
  4. gestures   - keyframed moves: nod, shake, tilt, roar...
  5. jaw        - follows the loudness of the audio
  6. eyes       - brightness by mood, blinks, and gaze (the eyes lead the head)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .config import MotionConfig
from .pose import Pose
from .tts import Clip


@dataclass
class Mood:
    pitch: float        # resting head height
    lean: float
    beat: float         # how strongly speech is punctuated
    eyes: float         # brightness
    eye_rgb: tuple[int, int, int]
    flame_rgb: tuple[int, int, int]


MOODS = {
    "neutral": Mood(0.10, 0.0, 1.0, 0.75, (255, 110, 0), (255, 60, 0)),
    "happy": Mood(0.22, 0.0, 1.3, 0.90, (255, 190, 0), (255, 120, 0)),
    "angry": Mood(-0.08, 0.0, 1.6, 1.00, (255, 0, 0), (255, 0, 0)),
    "sad": Mood(-0.35, 0.1, 0.5, 0.45, (0, 60, 255), (60, 0, 120)),
    "curious": Mood(0.15, 0.22, 0.9, 0.85, (0, 255, 120), (255, 60, 0)),
    "sleepy": Mood(-0.30, -0.1, 0.4, 0.30, (140, 60, 0), (80, 20, 0)),
}

# Keyframes are (time, offset). Times are seconds, or fractions of the sound's
# length when "stretch" is set. "smoke" = when the pump fires.
GESTURES: dict[str, dict] = {
    "nod": {"pitch": [(0, 0), (0.22, -0.40), (0.48, 0.06), (0.72, -0.25), (1.00, 0)]},
    "shake": {"turn": [(0, 0), (0.20, -0.35), (0.50, 0.35), (0.80, -0.30), (1.10, 0.22), (1.40, 0)]},
    "tilt": {
        "lean": [(0, 0), (0.30, 0.50), (0.90, 0.50), (1.25, 0)],
        "pitch": [(0, 0), (0.30, 0.15), (0.90, 0.15), (1.25, 0)],
    },
    "lookleft": {"turn": [(0, 0), (0.40, -0.70), (1.30, -0.70), (1.80, 0)]},
    "lookright": {"turn": [(0, 0), (0.40, 0.70), (1.30, 0.70), (1.80, 0)]},
    "lookup": {"pitch": [(0, 0), (0.35, 0.60), (1.10, 0.60), (1.50, 0)]},
    "lookdown": {"pitch": [(0, 0), (0.35, -0.60), (1.10, -0.60), (1.50, 0)]},
    "bow": {"pitch": [(0, 0), (0.50, -0.85), (1.20, -0.85), (1.80, 0)]},
    "roar": {
        "stretch": True,
        "pitch": [(0, 0), (0.10, -0.30), (0.30, 0.70), (0.80, 0.60), (1.0, 0)],
        "turn": [(0, 0), (0.40, -0.25), (0.75, 0.25), (1.0, 0)],
        "eyes": [(0, 0), (0.15, 1), (0.85, 1), (1.0, 0)],
        "smoke": 0.30,
    },
    "laugh": {
        "stretch": True,
        "pitch": [(0, 0), (0.10, 0.38), (0.20, 0.15), (0.30, 0.40), (0.40, 0.15), (0.50, 0.40),
                  (0.60, 0.15), (0.70, 0.40), (0.85, 0.20), (1.0, 0)],
        "lean": [(0, 0), (0.25, 0.15), (0.55, -0.15), (0.80, 0.10), (1.0, 0)],
    },
    "smoke": {
        "pitch": [(0, 0), (0.25, 0.25), (0.90, 0.25), (1.20, 0)],
        "jaw": [(0, 0), (0.20, 0.7), (0.90, 0.7), (1.20, 0)],
        "smoke": 0.25,
    },
    # wake: the head rises on its own (attention layer); this adds the look-around
    # from the original Bottango "wake_up" animation.
    "wake": {"lean": [(0, 0), (0.6, 0), (1.1, 0.45), (1.6, -0.50), (2.2, 0.45), (2.7, 0)]},
    "sleep": {"pitch": [(0, 0), (2.5, 0)]},
}
SILENT_STRETCH_S = 2.0


def gesture_duration(name: str, clip: Clip | None) -> float:
    gesture = GESTURES[name]
    if gesture.get("stretch"):
        return clip.duration if clip else SILENT_STRETCH_S
    return max(track[-1][0] for axis, track in gesture.items() if axis not in ("stretch", "smoke"))


def _track(keys: list[tuple[float, float]], t: float) -> float:
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t < t1:
            x = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * x * x * (3 - 2 * x)  # smoothstep
    return keys[-1][1]


def _bump(x: float) -> float:
    return math.cos(x * math.pi / 2) ** 2 if abs(x) < 1 else 0.0


class Spring:
    """Critically damped follower: smooth, never overshoots."""

    def __init__(self, value: float = 0.0):
        self.value = value
        self.velocity = 0.0

    def step(self, target: float, omega: float, dt: float) -> float:
        self.velocity += (omega * omega * (target - self.value) - 2 * omega * self.velocity) * dt
        self.value += self.velocity * dt
        return self.value


@dataclass
class _Running:
    name: str
    start: float    # performance time at which the gesture begins
    scale: float    # time stretch
    smoked: bool = False


@dataclass
class Manual:
    """Live input from a game controller. Head axes -1..1, jaw and dim 0..1."""

    turn: float = 0.0
    pitch: float = 0.0
    lean: float = 0.0
    jaw: float = 0.0
    dim: float = 0.0        # 1 = eyes fully dimmed
    steering: bool = False  # a stick is deflected: the head follows the controller


class Performer:
    def __init__(self, cfg: MotionConfig, jaw_lead_s: float = 0.06, seed: int | None = None):
        self.cfg = cfg
        self.jaw_lead = jaw_lead_s
        self.random = random.Random(seed)
        self.mood = "neutral"
        self.asleep = False
        self.on_smoke = lambda duration_ms: None

        self.turn, self.pitch, self.lean, self.eyes = Spring(), Spring(-0.9), Spring(), Spring()
        self.attention = (0.0, 0.0, 0.0)
        self.next_wander = 0.0
        self.next_blink = 3.0
        self.clip: Clip | None = None
        self.speaking = False
        self.beat_scale = 1.0
        self.gestures: list[_Running] = []
        # game controller
        self.manual = Manual()
        self.manual_weight = 0.0      # 0 = automatic head, 1 = head follows the sticks
        self.manual_hold_s = 1.5      # keep steering this long after the sticks are released
        self.last_steering = -1e9
        self.overlays: list[_Running] = []  # gestures fired live, on the wall clock
        self.pending_overlays: list[str] = []

    # -- what to perform -----------------------------------------------------

    def begin(self, clip: Clip | None, mood: str, gestures: list[tuple[float, str]], excited: bool = False) -> float:
        """Start performing a sentence or an act. Returns how long it lasts."""
        self.mood = mood
        self.clip = clip
        self.speaking = clip is not None
        self.beat_scale = 1.3 if excited else 1.0
        self.gestures = []
        duration = clip.duration if clip else 0.0
        for position, name in gestures:
            if name == "sleep":
                self.asleep = True
            elif name == "wake":
                self.asleep = False
            length = gesture_duration(name, clip)
            stretch = GESTURES[name].get("stretch", False)
            # co-speech gestures start where their tag sits in the sentence, but must fit before the end
            start = 0.0 if stretch else max(0.0, min(position * duration, duration - length))
            self.gestures.append(_Running(name, start, length if stretch else 1.0))
            duration = max(duration, start + length)
        self.next_wander = 0.0  # pick a fresh place to look for this sentence
        return duration

    def trigger(self, name: str) -> None:
        """Perform a gesture right now, on top of whatever is going on (game controller buttons)."""
        self.pending_overlays.append(name)

    def end(self) -> None:
        self.clip = None
        self.speaking = False
        self.gestures = []

    # -- every frame ---------------------------------------------------------

    def tick(self, now: float, dt: float, t: float | None) -> Pose:
        """`t` is the time into the current performance (None when idle)."""
        mood = MOODS[self.mood]
        energy = self.cfg.energy

        # 0. game controller: how much the sticks take over from the automatic head
        manual = self.manual
        if manual.steering:
            self.last_steering = now
            if self.asleep:
                self.asleep = False
        steering = now - self.last_steering < self.manual_hold_s
        rate = dt / 0.25 if steering else -dt / 1.0
        self.manual_weight = min(1.0, max(0.0, self.manual_weight + rate))
        weight = self.manual_weight

        # 1. attention
        if self.asleep:
            target, omega, eye_target = (0.0, -0.9, 0.0), 1.6, 0.0
        else:
            if now >= self.next_wander:
                if self.speaking:  # address the audience, drift a little
                    self.attention = (self.random.uniform(-0.22, 0.22), self.random.uniform(0.0, 0.12), self.random.uniform(-0.08, 0.08))
                    self.next_wander = now + self.random.uniform(1.8, 3.5)
                elif self.cfg.idle:
                    self.attention = (self.random.uniform(-0.55, 0.55), self.random.uniform(-0.12, 0.22), self.random.uniform(-0.2, 0.2))
                    self.next_wander = now + self.random.uniform(3.0, 8.0)
                else:
                    self.attention = (0.0, 0.0, 0.0)
                    self.next_wander = now + 5.0
            target = (self.attention[0] * energy, self.attention[1] * energy + mood.pitch, self.attention[2] * energy + mood.lean)
            omega = 4.5 if self.speaking else 2.5
            eye_target = min(1.0, mood.eyes + (0.1 if self.speaking else 0.0))
            if weight > 0:
                stick = (manual.turn, manual.pitch + mood.pitch, manual.lean)
                target = tuple(a + (b - a) * weight for a, b in zip(target, stick))
                omega += (9.0 - omega) * weight

        pose = Pose(
            turn=self.turn.step(target[0], omega, dt),
            pitch=self.pitch.step(target[1], omega, dt),
            lean=self.lean.step(target[2], omega, dt),
            eyes=self.eyes.step(eye_target, 3.0, dt),
        )
        # the eyes get to the new target first, then the head catches up (only OLED eyes show it)
        pose.gaze_x = max(-1.0, min(1.0, 2.5 * (target[0] - pose.turn)))
        pose.gaze_y = max(-1.0, min(1.0, 2.5 * (target[1] - pose.pitch)))

        # 2. breathing
        pose.pitch += (0.05 if self.asleep else 0.025) * math.sin(now * 2 * math.pi / (6.0 if self.asleep else 4.5))

        if t is not None:
            # 3. beats
            if self.clip:
                strength = 0.13 * mood.beat * self.beat_scale * energy
                for index, (beat_time, loudness) in enumerate(self.clip.beats):
                    weight = _bump((t + 0.05 - beat_time) / 0.17) * loudness
                    pose.pitch -= strength * weight
                    pose.lean += 0.35 * strength * weight * (1 if index % 2 else -1)
                # 5. jaw
                pose.jaw = min(1.0, self.clip.mouth(t + self.jaw_lead) * self.cfg.jaw_gain)

            # 4. gestures
            for running in self.gestures:
                gesture = GESTURES[running.name]
                local = (t - running.start) / running.scale
                if local < 0:
                    continue
                pose.turn += energy * _track(gesture.get("turn", [(0, 0)]), local)
                pose.pitch += energy * _track(gesture.get("pitch", [(0, 0)]), local)
                pose.lean += energy * _track(gesture.get("lean", [(0, 0)]), local)
                pose.jaw = max(pose.jaw, _track(gesture.get("jaw", [(0, 0)]), local))
                pose.eyes = max(pose.eyes, _track(gesture.get("eyes", [(0, 0)]), local))
                if "smoke" in gesture and not running.smoked and local >= gesture["smoke"]:
                    running.smoked = True
                    if self.cfg.smoke_ms > 0:
                        self.on_smoke(self.cfg.smoke_ms)

        # gestures fired from the controller run on the wall clock
        while self.pending_overlays:
            name = self.pending_overlays.pop(0)
            self.overlays.append(_Running(name, now, gesture_duration(name, None) if GESTURES[name].get("stretch") else 1.0))
        for running in list(self.overlays):
            gesture = GESTURES[running.name]
            local = (now - running.start) / running.scale
            if local > gesture_duration(running.name, None) / running.scale + 0.05:
                self.overlays.remove(running)
                continue
            pose.turn += energy * _track(gesture.get("turn", [(0, 0)]), local)
            pose.pitch += energy * _track(gesture.get("pitch", [(0, 0)]), local)
            pose.lean += energy * _track(gesture.get("lean", [(0, 0)]), local)
            pose.jaw = max(pose.jaw, _track(gesture.get("jaw", [(0, 0)]), local))
            pose.eyes = max(pose.eyes, _track(gesture.get("eyes", [(0, 0)]), local))
            if "smoke" in gesture and not running.smoked and local >= gesture["smoke"]:
                running.smoked = True
                if self.cfg.smoke_ms > 0:
                    self.on_smoke(self.cfg.smoke_ms)

        # triggers: the jaw adds to the automatic one, the eyes are dimmed
        pose.jaw = max(pose.jaw, manual.jaw)
        pose.eyes *= 1.0 - manual.dim

        # 6. blink
        if self.asleep:
            pose.blink = 1.0
        elif now >= self.next_blink + 0.14:
            self.next_blink = now + self.random.uniform(2.5, 7.0)
        elif now >= self.next_blink:
            pose.blink = 1.0
        return pose
