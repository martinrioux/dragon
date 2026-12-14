"""Configuration: built-in defaults, overridden by a TOML file."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path

DEFAULT_GROWL = Path(__file__).resolve().parent / "media/growl.wav"

CONFIG_SEARCH = [Path("dragon.toml"), Path.home() / ".config/dragonvoice/dragon.toml"]


@dataclass
class RigConfig:
    model: str = "v1"               # which dragon: "v1" (pivot neck, LED eyes) or "v2" (tentacle, OLED eyes)
    port: str = "/dev/ttyUSB0"      # ESP32 serial port, or "socket://localhost:7777" for the simulator
    baud: int = 115200
    fps: int = 50
    # Dragon v1 calibration. Each axis is scaled by its gain; a negative gain reverses it.
    turn_gain: float = 1.0          # head left/right (SM1+SM2 together), + = Bottango pose "right"
    pitch_gain: float = 1.0         # head up/down (SM1/SM2 opposite), + = up
    lean_gain: float = 1.0          # head roll (ROT_MOTOR disc)
    jaw_closed: float = 0.0         # jaw servo position (0..1) with the mouth closed
    jaw_open: float = 1.0           # jaw servo position (0..1) with the mouth fully open
    eyes_max: float = 1.0


@dataclass
class VoiceConfig:
    engine: str = "piper"           # "piper" or "command"
    model: str = "~/.local/share/dragonvoice/voices/fr_FR-tom-medium.onnx"
    speaker: int = -1               # for multi-speaker piper voices
    speed: float = 1.0              # > 1 = faster
    # engine = "command": any program that writes a wav. {text} and {out} are substituted.
    command: list[str] = field(default_factory=lambda: ["espeak-ng", "-v", "fr", "-w", "{out}", "{text}"])
    # sox effect chain applied to every utterance (empty list = raw voice)
    effects: list[str] = field(
        default_factory=lambda: ["pitch", "-350", "bass", "+4", "pad", "0", "0.25", "reverb", "35", "60", "40"]
    )
    player: list[str] = field(default_factory=lambda: ["aplay", "-q"])
    audio_latency_ms: int = 80      # time between starting the player and hearing sound
    jaw_lead_ms: int = 60           # servo lag: the jaw is commanded this much ahead of the sound


@dataclass
class MotionConfig:
    energy: float = 1.0             # global scale of head movement
    jaw_gain: float = 1.0           # > 1 opens the mouth wider for the same loudness
    idle: bool = True               # look around / blink between sentences
    sleep_after_s: int = 0          # fall asleep after this much silence (0 = never)
    smoke_ms: int = 100             # pump time for [smoke] / [roar] (max 1000); 0 disables smoke


@dataclass
class TextConfig:
    max_chars: int = 300            # longer chat messages are cut at a word boundary
    allow_tags_from_chat: bool = False
    link_word: str = "lien"         # spoken instead of URLs
    blocked_words: list[str] = field(default_factory=list)
    blocked_replacement: str = "bip"


@dataclass
class TwitchConfig:
    channel: str = ""               # empty = Twitch disabled
    read_all: bool = False          # read every chat message with templates.chat
    say_command: str = "!dragon"    # "!dragon bonjour" -> templates.chat
    ask_command: str = "!ask"       # "!ask ..." -> LLM answer ("" = disabled)
    user_cooldown_s: int = 20
    ignore_users: list[str] = field(default_factory=lambda: ["nightbot", "streamelements", "streamlabs", "moobot"])


@dataclass
class LLMConfig:
    model: str = "claude-opus-5-5"
    effort: str = "low"             # low keeps replies fast
    language: str = "français"
    persona: str = (
        "Tu es un vieux dragon animatronique grognon mais attachant, qui vit sur le bureau d'un streamer "
        "Twitch et commente ce que les spectateurs lui disent."
    )
    max_history: int = 12           # exchanges kept as conversation memory
    refusal_fallback: bool = True   # let another model answer when this one declines; turn off for
                                    # models without server-side fallbacks (e.g. Haiku)
    refusal_line: str = "[shake] Non. Un dragon ne répond pas à ça."


@dataclass
class GamepadConfig:
    enabled: bool = True            # used whenever a controller is connected
    deadzone: float = 0.15
    invert_y: bool = False
    hold_s: float = 1.5             # after releasing the sticks, wait this long before going back to auto
    turn_range: float = 1.0         # how far full stick deflection moves each axis (1 = full travel)
    pitch_range: float = 1.0
    lean_range: float = 0.8
    rumble: bool = True
    # Button -> action. Buttons: a b x y lb rb back start guide ls rs up down left right.
    # Actions: gesture:<name> (now, silent)  act:<name> (with its sound, after current speech)
    #          mood:<name>  say:<text>  event:<template> key=value  smoke[:ms]  sleep (toggle)  skip
    buttons: dict[str, str] = field(
        default_factory=lambda: {
            "a": "gesture:nod",
            "b": "gesture:shake",
            "x": "act:laugh",
            "y": "act:roar",
            "lb": "smoke",
            "rb": "gesture:tilt",
            "up": "mood:happy",
            "down": "mood:sad",
            "left": "mood:curious",
            "right": "mood:angry",
            "ls": "mood:neutral",
            "rs": "say:[happy] Bonjour tout le monde!",
            "back": "skip",
            "start": "sleep",
        }
    )


@dataclass
class HttpConfig:
    port: int = 0                   # 0 = disabled; e.g. 8765 for Streamer.bot / curl
    host: str = "127.0.0.1"


@dataclass
class Config:
    rig: RigConfig = field(default_factory=RigConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    text: TextConfig = field(default_factory=TextConfig)
    twitch: TwitchConfig = field(default_factory=TwitchConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    http: HttpConfig = field(default_factory=HttpConfig)
    gamepad: GamepadConfig = field(default_factory=GamepadConfig)
    # Fixed sentences with varying words: `dragon event follow user=Bob`
    templates: dict[str, str] = field(
        default_factory=lambda: {
            "chat": "{user} dit: {message}",
            "ask": "{user} demande: {message}",   # read aloud while the LLM thinks; "" to skip
            "follow": "[happy] Merci {user} pour le follow!",
            "sub": "[happy] {user} vient de s'abonner! [roar]",
            "subgift": "[happy] {user} offre un abonnement! Quelle générosité! [nod]",
            "raid": "[roar] Un raid de {user}! Bienvenue à tous!",
        }
    )
    # What performative tags sound like: a wav file, or "say:<text>" to use the voice.
    sounds: dict[str, str] = field(
        default_factory=lambda: {"roar": str(DEFAULT_GROWL), "laugh": "say:Ha! Ha! Ha! Ha! Ha!"}
    )


def _apply(target, data: dict, where: str) -> None:
    known = {f.name: f for f in fields(target)}
    for key, value in data.items():
        if key not in known:
            raise ValueError(f"unknown config key {where}{key}")
        current = getattr(target, key)
        if is_dataclass(current):
            _apply(current, value, f"{where}{key}.")
        elif isinstance(current, dict):
            current.update(value)
        else:
            setattr(target, key, value)


def load(path: str | None = None) -> Config:
    config = Config()
    candidates = [Path(path)] if path else CONFIG_SEARCH
    for candidate in candidates:
        if candidate.exists():
            with open(candidate, "rb") as handle:
                _apply(config, tomllib.load(handle), "")
            break
    else:
        if path:
            raise FileNotFoundError(path)
    return config
