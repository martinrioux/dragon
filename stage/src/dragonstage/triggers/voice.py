"""Voice cues, recognised offline by Vosk.

Vosk is only told the registered phrases, so it is light and accurate; anything else said
at the table comes out as "[unk]" and is ignored.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ..config import VoiceConfig

log = logging.getLogger(__name__)

RATE = 16000


def normalise(phrase: str) -> str:
    """'Que l’orage commence!' -> "que l'orage commence", the way French Vosk models spell it."""
    return " ".join(re.sub(r"[^\w' -]", " ", phrase.lower().replace("’", "'")).split())


def match(result: dict, phrases: dict[str, str], min_confidence: float) -> str | None:
    """Vosk result -> the registered phrase, if all of it was heard clearly."""
    words = [w for w in result.get("result", []) if w["word"] != "[unk]"]
    heard = " ".join(w["word"] for w in words)
    for spoken, phrase in phrases.items():
        size = len(spoken.split())
        for start in range(len(words) - size + 1):
            part = words[start : start + size]
            if " ".join(w["word"] for w in part) == spoken:
                confidence = sum(w["conf"] for w in part) / size
                log.info("heard %r (confidence %.2f)", phrase, confidence)
                if confidence >= min_confidence:
                    return phrase
    if heard:
        log.debug("heard %r, no cue", heard)
    return None


class VoiceCues(threading.Thread):
    def __init__(
        self,
        config: VoiceConfig,
        phrases: Callable[[], list[str]],
        on_phrase: Callable[[str], None],
        on_status: Callable[[str], None],
        source: list[str] | None = None,
    ):
        super().__init__(name="voice", daemon=True)
        self.config, self.phrases, self.on_phrase, self.on_status = config, phrases, on_phrase, on_status
        device = ["-D", config.device] if config.device else []
        self.source = source or ["arecord", "-q", *device, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
        self.process: subprocess.Popen | None = None
        self.running = True

    def run(self) -> None:
        try:
            import vosk
        except ImportError:
            self.on_status("vosk is not installed: pip install 'dragonstage[voice]'")
            return
        folder = Path(self.config.model).expanduser()
        if not folder.is_dir():
            self.on_status(f"no Vosk model in {folder}")
            return
        vosk.SetLogLevel(-1)
        model = vosk.Model(str(folder))
        while self.running:
            try:
                self._session(vosk, model)
                if self.running:
                    self.on_status("the microphone stopped; retrying")
            except OSError as error:
                self.on_status(f"no microphone: {error}")
            except Exception as error:
                log.exception("voice cues")
                self.on_status(str(error))
            for _ in range(30):
                if self.running:
                    time.sleep(0.1)

    def _recogniser(self, vosk, model, phrases: dict[str, str]):
        unknown = sorted({w for spoken in phrases for w in spoken.split() if model.vosk_model_find_word(w) < 0})
        self.on_status(f"cues with these words cannot be recognised: {', '.join(unknown)}" if unknown else "ok")
        recogniser = vosk.KaldiRecognizer(model, RATE, json.dumps([*phrases, "[unk]"], ensure_ascii=False))
        recogniser.SetWords(True)
        return recogniser

    def _session(self, vosk, model) -> None:
        self.process = subprocess.Popen(self.source, stdout=subprocess.PIPE)
        phrases: dict[str, str] | None = None
        recogniser = None
        try:
            while self.running and (data := self.process.stdout.read(RATE // 5 * 2)):   # 0.2 s
                current = {normalise(p): p for p in self.phrases()}
                if current != phrases:
                    phrases = current
                    recogniser = self._recogniser(vosk, model, phrases) if phrases else None
                if recogniser and recogniser.AcceptWaveform(data):
                    if phrase := match(json.loads(recogniser.Result()), phrases, self.config.min_confidence):
                        self.on_phrase(phrase)
            if recogniser and self.running:
                if phrase := match(json.loads(recogniser.FinalResult()), phrases, self.config.min_confidence):
                    self.on_phrase(phrase)
        finally:
            self.process.kill()
            self.process.wait()

    def close(self) -> None:
        self.running = False
        if self.process:
            self.process.kill()
