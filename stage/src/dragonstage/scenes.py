"""Scenes: one JSON file each, checked before they are saved or played."""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from .config import ID_RE, Config
from .effects import EFFECTS
from .sounds import BUILTIN

log = logging.getLogger(__name__)

COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
OVERLAYS = ("rain", "snow", "fog", "embers", "stars")
TWITCH_EVENTS = ("sub", "gift", "cheer", "raid", "follow")   # plus "reward:<title>"
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_TYPES = {".mp4", ".webm"}
SOUND_TYPES = {".wav", ".ogg", ".mp3"}


def _number(data: dict, key: str, default: float, low: float, high: float) -> float:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise ValueError(f"{key} must be a number between {low:g} and {high:g}")
    return value


def _color(value) -> str:
    if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
        raise ValueError(f"bad colour {value!r}, expected #rrggbb")
    return value.lower()


def _dict(value, what: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{what} must be an object")
    return value


def _list(data: dict, key: str) -> list:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    return value


def media_files(root: Path) -> dict[str, list[str]]:
    folder = root / "media"
    names = sorted(p.name for p in folder.iterdir() if p.is_file()) if folder.exists() else []
    kinds = {"images": IMAGE_TYPES, "videos": VIDEO_TYPES, "sounds": SOUND_TYPES}
    return {kind: [n for n in names if Path(n).suffix.lower() in types] for kind, types in kinds.items()}


def _media_name(value, types: set[str]) -> str:
    """A plain file name inside media/ (never a path). The file itself may be missing: it is reported when played."""
    if not isinstance(value, str) or Path(value).name != value or Path(value).suffix.lower() not in types:
        raise ValueError(f"bad media file {value!r}")
    return value


def validate(data: dict, config: Config) -> dict:
    """Return a clean copy of a scene, or raise ValueError saying what is wrong."""
    _dict(data, "scene")
    targets = config.targets()
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("the scene needs a name")
    kind = data.get("kind", "scene")
    if kind not in ("scene", "moment"):
        raise ValueError("kind must be scene or moment")
    scene: dict = {"name": name.strip(), "kind": kind, "transition": _number(data, "transition", 2, 0, 60)}
    if kind == "moment":
        scene["duration"] = _number(data, "duration", 5, 0.2, 600)

    scene["lights"] = {}
    for target, look in _dict(data.get("lights", {}), "lights").items():
        if target not in targets:
            raise ValueError(f"unknown light or group {target!r}")
        _dict(look, "a light")
        scene["lights"][target] = {"color": _color(look.get("color")), "level": _number(look, "level", 1, 0, 1)}

    scene["effects"] = []
    for effect in _list(data, "effects"):
        _dict(effect, "an effect")
        if effect.get("type") not in EFFECTS:
            raise ValueError(f"unknown effect {effect.get('type')!r}")
        clean = {
            "type": effect["type"],
            "target": effect.get("target", "all"),
            "color": _color(effect.get("color", "#ffffff")),
            "amount": _number(effect, "amount", 0.5, 0, 1),
            "speed": _number(effect, "speed", 0.5, 0, 1),
        }
        if clean["target"] not in targets:
            raise ValueError(f"unknown light or group {clean['target']!r}")
        if clean["type"] == "lightning":
            clean["thunder"] = bool(effect.get("thunder", True))
        scene["effects"].append(clean)

    scene["screens"] = {}
    for screen, look in _dict(data.get("screens", {}), "screens").items():
        if screen not in config.screens:
            raise ValueError(f"unknown screen {screen!r}")
        _dict(look, "a screen")
        overlays = _list(look, "overlays")
        if any(o not in OVERLAYS for o in overlays):
            raise ValueError(f"overlays must be among {', '.join(OVERLAYS)}")
        media = look.get("media") or ""
        scene["screens"][screen] = {
            "color": _color(look.get("color", "#000000")),
            "media": _media_name(media, IMAGE_TYPES | VIDEO_TYPES) if media else "",
            "overlays": overlays,
        }

    scene["sounds"] = []
    for sound in _list(data, "sounds"):
        _dict(sound, "a sound")
        file = sound.get("file")
        if file not in [f"builtin:{b}" for b in BUILTIN]:
            _media_name(file, SOUND_TYPES)
        scene["sounds"].append(
            {"file": file, "volume": _number(sound, "volume", 0.7, 0, 1), "loop": bool(sound.get("loop", True))}
        )

    scene["smoke"] = []
    machines = [m.id for m in config.smoke]
    for puff in _list(data, "smoke"):
        _dict(puff, "smoke")
        if puff.get("machine") not in machines:
            raise ValueError(f"unknown smoke machine {puff.get('machine')!r}")
        scene["smoke"].append(
            {
                "machine": puff["machine"],
                "delay": _number(puff, "delay", 0, 0, 600),
                "on": _number(puff, "on", 2, 0.1, 60),
                "off": _number(puff, "off", 0, 0, 3600),   # 0 = a single puff
            }
        )

    scene["infrared"] = _list(data, "infrared")     # buttons, pressed in this order when the scene starts
    for button in scene["infrared"]:
        if not isinstance(button, str) or not ID_RE.fullmatch(button):
            raise ValueError(f"bad infrared button {button!r}")

    dragon = data.get("dragon", "")
    if not isinstance(dragon, str) or len(dragon) > 1000:
        raise ValueError("the dragon's text must be at most 1000 characters")
    scene["dragon"] = dragon.strip()

    triggers = _dict(data.get("triggers", {}), "triggers")
    voice = [str(p).strip().lower() for p in _list(triggers, "voice") if str(p).strip()]
    twitch = [str(t).strip() for t in _list(triggers, "twitch") if str(t).strip()]
    for trigger in twitch:
        if trigger not in TWITCH_EVENTS and not (trigger.startswith("reward:") and trigger[7:].strip()):
            raise ValueError(f"bad Twitch trigger {trigger!r}: use {', '.join(TWITCH_EVENTS)} or reward:<title>")
    scene["triggers"] = {"voice": voice, "twitch": twitch}
    return scene


class Library:
    def __init__(self, config: Config):
        self.config = config
        self.folder = config.root / "scenes"
        self.folder.mkdir(exist_ok=True)
        self.scenes: dict[str, dict] = {}
        for path in sorted(self.folder.glob("*.json")):
            try:
                if not ID_RE.fullmatch(path.stem):
                    raise ValueError("file names may only use lower case letters, digits and dashes")
                self.scenes[path.stem] = validate(json.loads(path.read_text()), config)
            except ValueError as error:
                log.error("%s ignored: %s", path, error)

    def save(self, scene_id: str, data: dict) -> dict:
        if not ID_RE.fullmatch(scene_id):
            raise ValueError("scene ids may only use lower case letters, digits and dashes")
        scene = validate(data, self.config)
        for other, existing in self.scenes.items():
            shared = set(existing["triggers"]["voice"]) & set(scene["triggers"]["voice"])
            if other != scene_id and shared:
                raise ValueError(f"the phrase {shared.pop()!r} already triggers {existing['name']}")
        temporary = self.folder / f".{scene_id}.tmp"
        temporary.write_text(json.dumps(scene, indent=2, ensure_ascii=False) + "\n")
        os.replace(temporary, self.folder / f"{scene_id}.json")
        self.scenes[scene_id] = scene
        return scene

    def delete(self, scene_id: str) -> None:
        del self.scenes[scene_id]
        (self.folder / f"{scene_id}.json").unlink(missing_ok=True)

    def phrases(self) -> dict[str, str]:
        return {phrase: sid for sid, scene in self.scenes.items() for phrase in scene["triggers"]["voice"]}

    def for_twitch(self, trigger: str) -> str | None:
        wanted = trigger.casefold()
        return next((s for s, d in self.scenes.items() if wanted in [t.casefold() for t in d["triggers"]["twitch"]]), None)
