"""Light effects. Each one changes the colours of its target lights, 40 times per second."""

from __future__ import annotations

import math
import random

Rgb = tuple[float, float, float]
BLACK: Rgb = (0.0, 0.0, 0.0)


def parse(color: str, level: float = 1.0) -> Rgb:
    return tuple(int(color[i : i + 2], 16) / 255 * level for i in (1, 3, 5))


def mix(a: Rgb, b: Rgb, k: float) -> Rgb:
    k = min(1.0, max(0.0, k))
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def scale(a: Rgb, k: float) -> Rgb:
    return tuple(min(1.0, max(0.0, x * k)) for x in a)


class Effect:
    def __init__(self, spec: dict, fixtures: list[str]):
        self.fixtures = fixtures
        self.color = parse(spec["color"])
        self.amount = spec["amount"]
        self.speed = spec["speed"]
        self.thunder = spec.get("thunder", False)

    def apply(self, frame: dict[str, Rgb], t: float) -> bool:
        """Change the frame in place. Returns True at the instant a lightning bolt strikes."""
        raise NotImplementedError


class Flicker(Effect):
    """Candles and torches: every light wavers on its own."""

    def apply(self, frame, t):
        rate = 2 + 8 * self.speed
        for index, name in enumerate(self.fixtures):
            wave = sum(math.sin(t * rate * f + index * p) for f, p in ((1.0, 1.7), (1.73, 3.1), (2.91, 5.3))) / 3
            frame[name] = scale(frame[name], 1 - self.amount * (0.35 + 0.45 * wave))
        return False


class Breathe(Effect):
    """All lights slowly drift towards the effect colour and back."""

    def apply(self, frame, t):
        k = (1 - math.cos(t * 2 * math.pi * (0.05 + 0.45 * self.speed))) / 2 * self.amount
        for name in self.fixtures:
            frame[name] = mix(frame[name], self.color, k)
        return False


class Wave(Effect):
    """The effect colour travels from light to light (wind, water, magic)."""

    def apply(self, frame, t):
        for index, name in enumerate(self.fixtures):
            phase = t * (0.05 + 0.6 * self.speed) - index / len(self.fixtures)
            k = max(0.0, math.cos(phase * 2 * math.pi)) ** 2 * self.amount
            frame[name] = mix(frame[name], self.color, k)
        return False


class Sparkle(Effect):
    """Random short glints (rain, stars, embers)."""

    def __init__(self, spec, fixtures):
        super().__init__(spec, fixtures)
        self.glints: dict[str, float] = {}
        self.last = 0.0

    def apply(self, frame, t):
        chance = (0.1 + 1.4 * self.speed) * max(0.0, t - self.last)   # glints per light and second
        self.last = t
        for name in self.fixtures:
            if random.random() < chance:
                self.glints[name] = t
            age = t - self.glints.get(name, -9)
            if age < 0.6:
                frame[name] = mix(frame[name], self.color, self.amount * (1 - age / 0.6))
        return False


class Lightning(Effect):
    """Bolts at random intervals: one flash and one weaker echo, never closer than 1.5 s apart.

    That keeps it under three flashes per second, the usual limit for photosensitive people.
    """

    GAP_S = 1.5

    def __init__(self, spec, fixtures):
        super().__init__(spec, fixtures)
        self.struck = -9.0
        self.next = random.uniform(0.3, 1.5)

    def apply(self, frame, t):
        strike = t >= self.next
        if strike:
            self.struck = t
            self.next = t + self.GAP_S + random.expovariate(1 / (1 + 19 * (1 - self.speed)))
        age = t - self.struck
        flash = max(math.exp(-age * 14), 0.6 * math.exp(-(age - 0.4) * 8) if age >= 0.4 else 0.0)
        for name in self.fixtures:
            frame[name] = mix(frame[name], self.color, flash * self.amount)
        return strike


EFFECTS: dict[str, type[Effect]] = {
    "flicker": Flicker,
    "breathe": Breathe,
    "wave": Wave,
    "sparkle": Sparkle,
    "lightning": Lightning,
}
