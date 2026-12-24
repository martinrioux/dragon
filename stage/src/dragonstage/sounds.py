"""Sound: loops and one-shots through the PC's speakers, plus built-in weather made from filtered noise."""

from __future__ import annotations

import asyncio
import logging
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

RATE = 44100
CACHE = Path.home() / ".cache/dragonstage"


def _noise(seconds: float, low: float, high: float, rng) -> np.ndarray:
    """Noise between two frequencies. Built in the frequency domain, so it loops without a click."""
    count = int(seconds * RATE)
    spectrum = np.fft.rfft(rng.standard_normal(count))
    freq = np.fft.rfftfreq(count, 1 / RATE)
    gain = 1 / (1 + (freq / high) ** 4) * (1 - 1 / (1 + (freq / low) ** 4))
    signal = np.fft.irfft(spectrum * gain, count)
    return signal / np.abs(signal).max()


def _rain(rng):
    return 0.8 * _noise(10, 800, 9000, rng) + 0.3 * _noise(10, 80, 500, rng)


def _wind(rng):
    t = np.arange(12 * RATE) / RATE
    gust = 0.55 + 0.3 * np.sin(2 * np.pi * t / 12) + 0.15 * np.sin(2 * np.pi * t / 4 + 1)
    return _noise(12, 120, 450, rng) * gust + 0.25 * _noise(12, 500, 900, rng) * gust**3


def _fire(rng):
    signal = 0.35 * _noise(10, 60, 300, rng)
    for start in rng.integers(0, len(signal) - 2000, 90):
        length = int(rng.integers(200, 1500))
        signal[start : start + length] += rng.standard_normal(length) * np.exp(-np.arange(length) / length * 6) * rng.uniform(0.1, 0.6)
    return signal


def _thunder(rng):
    t = np.arange(6 * RATE) / RATE
    rumble = _noise(6, 25, 140, rng) * np.exp(-t / 1.6) * (0.7 + 0.3 * np.sin(2 * np.pi * t * 1.3))
    crack = _noise(6, 200, 3000, rng) * np.exp(-t / 0.18)
    return (rumble + 0.7 * crack) * np.minimum(1, t / 0.01)


BUILTIN = {"rain": _rain, "wind": _wind, "fire": _fire, "thunder": _thunder}


def builtin_file(name: str) -> Path:
    path = CACHE / f"{name}.wav"
    if not path.exists():
        signal = BUILTIN[name](np.random.default_rng(7))
        signal = (signal / np.abs(signal).max() * 0.85 * 32767).astype(np.int16)
        CACHE.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        with wave.open(str(temporary), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(signal.tobytes())
        temporary.replace(path)
    return path


class Speaker:
    def __init__(self, enabled: bool, volume: float, media: Path):
        self.volume = volume
        self.media = media
        self.cache: dict[str, object] = {}
        self.playing: dict[str, list] = {}     # who asked -> channels
        self.generation: dict[str, int] = {}
        self.mixer = None
        if enabled:
            try:
                import pygame

                pygame.mixer.init(RATE, -16, 2, 1024)
                pygame.mixer.set_num_channels(32)
                self.mixer = pygame.mixer
            except Exception as error:   # no sound card must not stop the lights
                log.error("sound is off: %s", error)

    def _load(self, file: str):
        if file not in self.cache:
            path = builtin_file(file[8:]) if file.startswith("builtin:") else self.media / file
            self.cache[file] = self.mixer.Sound(str(path))
        return self.cache[file]

    async def play(self, key: str, sounds: list[dict], fade_s: float = 0.0) -> None:
        """Replace whatever `key` was playing."""
        self.stop(key, fade_s)
        if not self.mixer:
            return
        generation = self.generation[key]
        for spec in sounds:
            try:
                sound = await asyncio.to_thread(self._load, spec["file"])
            except Exception as error:
                log.error("cannot play %s: %s", spec["file"], error)
                continue
            if self.generation[key] != generation:
                return   # stopped or replaced while the file was loading
            channel = sound.play(loops=-1 if spec["loop"] else 0, fade_ms=int(fade_s * 1000) if spec["loop"] else 0)
            if channel:
                channel.set_volume(spec["volume"] * self.volume)
                self.playing.setdefault(key, []).append((channel, sound))

    def stop(self, key: str, fade_s: float = 0.0) -> None:
        self.generation[key] = self.generation.get(key, 0) + 1
        for channel, sound in self.playing.pop(key, []):
            if channel.get_sound() is sound:   # the mixer may have given the channel to someone else
                channel.fadeout(max(50, int(fade_s * 1000)))

    def close(self) -> None:
        if self.mixer:
            self.mixer.quit()
