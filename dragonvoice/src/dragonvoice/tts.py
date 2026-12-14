"""Speech synthesis and audio analysis: text -> wav + the loudness curve that drives the jaw."""

from __future__ import annotations

import itertools
import subprocess
import tempfile
import threading
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import VoiceConfig

ENVELOPE_HZ = 100


@dataclass
class Clip:
    path: Path
    duration: float
    envelope: np.ndarray                 # mouth opening 0..1, ENVELOPE_HZ samples per second
    beats: list[tuple[float, float]] = field(default_factory=list)  # (time, strength) of stressed syllables
    temporary: bool = True

    def mouth(self, t: float) -> float:
        index = int(t * ENVELOPE_HZ)
        return float(self.envelope[index]) if 0 <= index < len(self.envelope) else 0.0

    def cleanup(self) -> None:
        if self.temporary:
            self.path.unlink(missing_ok=True)


def analyse(path: Path, temporary: bool = True) -> Clip:
    """Measure a 16-bit wav: loudness envelope shaped for a jaw, plus syllable beats."""
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise ValueError(f"{path}: expected 16-bit audio")
        rate = wav.getframerate()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32)
        if wav.getnchannels() > 1:
            samples = samples.reshape(-1, wav.getnchannels()).mean(axis=1)
    hop = rate // ENVELOPE_HZ
    count = len(samples) // hop
    if count == 0:
        return Clip(path, 0.0, np.zeros(1, dtype=np.float32), [], temporary)
    rms = np.sqrt((samples[: count * hop].reshape(count, hop) ** 2).mean(axis=1))
    loud = np.percentile(rms, 95) or 1.0
    level = np.clip(rms / loud, 0, 1)
    level[level < 0.08] = 0  # noise gate: breaths and reverb tails keep the mouth shut
    level = level**0.7

    # A jaw opens fast and closes a little slower.
    envelope = np.empty_like(level)
    value = 0.0
    for i, target in enumerate(level):
        value += (target - value) * (0.6 if target > value else 0.25)
        envelope[i] = value

    # Beats: peaks of the syllable-rate loudness, at least 0.35 s apart.
    window = int(0.15 * ENVELOPE_HZ)
    smooth = np.convolve(level, np.ones(window) / window, mode="same")
    beats: list[tuple[float, float]] = []
    for i in range(1, count - 1):
        if smooth[i] > 0.35 and smooth[i] >= smooth[i - 1] and smooth[i] > smooth[i + 1]:
            t = i / ENVELOPE_HZ
            if beats and t - beats[-1][0] < 0.35:
                if smooth[i] > beats[-1][1]:
                    beats[-1] = (t, float(smooth[i]))
            else:
                beats.append((t, float(smooth[i])))
    return Clip(path, count / ENVELOPE_HZ, envelope, beats, temporary)


class Voice:
    def __init__(self, cfg: VoiceConfig):
        self.cfg = cfg
        self.workdir = Path(tempfile.mkdtemp(prefix="dragonvoice-"))
        self.counter = itertools.count()
        self.lock = threading.Lock()
        self.piper = None
        self.sound_cache: dict[str, Clip] = {}

    def _piper(self):
        if self.piper is None:
            from piper import PiperVoice

            model = Path(self.cfg.model).expanduser()
            if not model.exists():
                raise FileNotFoundError(
                    f"Piper voice not found: {model}\n"
                    f"Download it with:\n  mkdir -p {model.parent} && cd {model.parent} && "
                    f"python -m piper.download_voices {model.stem}"
                )
            self.piper = PiperVoice.load(str(model))
        return self.piper

    def _run(self, command: list[str]) -> None:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(f"{command[0]} failed: {result.stderr.strip()}")

    def synth(self, text: str) -> Clip:
        """Speak `text` into a wav file (with the dragon voice effects) and analyse it."""
        with self.lock:
            index = next(self.counter)
            raw = self.workdir / f"raw{index}.wav"
            out = self.workdir / f"say{index}.wav"
            if self.cfg.engine == "piper":
                from piper import SynthesisConfig

                options = SynthesisConfig(
                    length_scale=1.0 / self.cfg.speed,
                    speaker_id=self.cfg.speaker if self.cfg.speaker >= 0 else None,
                )
                with wave.open(str(raw), "wb") as wav:
                    self._piper().synthesize_wav(text, wav, syn_config=options)
            elif self.cfg.engine == "command":
                self._run([part.format(text=text, out=str(raw)) for part in self.cfg.command])
            else:
                raise ValueError(f"unknown voice engine {self.cfg.engine!r}")
            # sox also normalises whatever the engine produced to 16-bit mono
            self._run(["sox", str(raw), "-b", "16", "-c", "1", str(out), *self.cfg.effects])
            raw.unlink(missing_ok=True)
            return analyse(out)

    def sound(self, path: str) -> Clip:
        """Load a sound effect file (cached)."""
        if path not in self.sound_cache:
            source = Path(path).expanduser()
            if not source.exists():
                raise FileNotFoundError(f"sound file not found: {source}")
            out = self.workdir / f"sound{next(self.counter)}.wav"
            self._run(["sox", str(source), "-b", "16", "-c", "1", str(out)])
            self.sound_cache[path] = analyse(out, temporary=False)
        return self.sound_cache[path]
