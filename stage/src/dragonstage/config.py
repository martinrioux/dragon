"""Configuration: what is connected and where. Read from stage.toml."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
SEARCH = [Path("stage.toml"), PROJECT / "stage.toml", PROJECT / "stage.example.toml"]
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]*")


@dataclass
class HttpConfig:
    host: str = "127.0.0.1"
    port: int = 8800


@dataclass
class DmxConfig:
    driver: str = "off"             # "off", "open" (plain FTDI cable) or "pro" (Enttec DMX USB Pro and clones)
    port: str = ""                  # /dev/serial/by-id/...
    fps: int = 30


@dataclass
class HueConfig:
    bridge: str = ""                # bridge IP; empty = off
    key: str = ""                   # from `stage hue-pair <ip>`


@dataclass
class WledConfig:
    host: str = ""                  # empty = off
    leds: int = 120


@dataclass
class MqttConfig:
    host: str = ""                  # empty = off
    port: int = 1883
    user: str = ""
    password: str = ""
    prefix: str = "stage"


@dataclass
class InfraredConfig:
    host: str = ""                  # Broadlink hub IP; empty = off


@dataclass
class DragonConfig:
    url: str = ""                   # dragonvoice HTTP control; empty = off


@dataclass
class VoiceConfig:
    model: str = ""                 # folder of a Vosk model; empty = off
    device: str = ""                # arecord -L name; empty = default microphone
    min_confidence: float = 0.8


@dataclass
class TwitchConfig:
    client_id: str = ""             # empty = off
    speak_reward: str = ""          # reward whose text the dragon reads aloud
    speak_follows: bool = True
    cooldown_s: float = 20          # minimum time between two scenes triggered by viewers


@dataclass
class SoundConfig:
    enabled: bool = True
    volume: float = 0.8


@dataclass
class Fixture:
    id: str
    name: str = ""
    output: str = "dmx"             # dmx, hue or wled
    groups: list[str] = field(default_factory=list)
    x: float = 0.5                  # position on the plan, 0..1
    y: float = 0.5
    address: int = 0                # dmx: first channel (1..512)
    channels: str = "rgb"           # dmx: one letter per channel: r g b w, d dimmer, f always full, 0 always zero
    light: str = ""                 # hue: light id, from `stage hue-lights`
    start: int = 0                  # wled: first LED and number of LEDs
    count: int = 0


@dataclass
class SmokeMachine:
    id: str
    name: str = ""
    output: str = "dmx"             # dmx or mqtt
    address: int = 0                # dmx
    level: int = 255
    topic: str = ""                 # mqtt
    on: str = "on"
    off: str = "off"
    max_on_s: float = 5             # safety limits, whatever the scene asks for
    min_off_s: float = 10


@dataclass
class Config:
    http: HttpConfig = field(default_factory=HttpConfig)
    dmx: DmxConfig = field(default_factory=DmxConfig)
    hue: HueConfig = field(default_factory=HueConfig)
    wled: WledConfig = field(default_factory=WledConfig)
    mqtt: MqttConfig = field(default_factory=MqttConfig)
    infrared: InfraredConfig = field(default_factory=InfraredConfig)
    dragon: DragonConfig = field(default_factory=DragonConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    twitch: TwitchConfig = field(default_factory=TwitchConfig)
    sound: SoundConfig = field(default_factory=SoundConfig)
    screens: list[str] = field(default_factory=lambda: ["tv", "projector"])
    fixtures: list[Fixture] = field(default_factory=list)
    smoke: list[SmokeMachine] = field(default_factory=list)
    root: Path = PROJECT            # folder holding scenes/ and media/

    def targets(self) -> dict[str, list[str]]:
        """Everything a scene can aim at -> fixture ids, from least to most specific."""
        result = {"all": [f.id for f in self.fixtures]}
        for fixture in self.fixtures:
            for group in fixture.groups:
                result.setdefault(group, []).append(fixture.id)
        for fixture in self.fixtures:
            result[fixture.id] = [fixture.id]
        return result


def _build(cls, data: dict, where: str):
    known = {f.name for f in fields(cls)}
    if unknown := set(data) - known:
        raise ValueError(f"{where}: unknown key {', '.join(sorted(unknown))}")
    return cls(**data)


def _check(config: Config) -> None:
    if config.dmx.driver not in ("off", "open", "pro"):
        raise ValueError('[dmx] driver must be "off", "open" or "pro"')
    if config.dmx.driver != "off" and not config.dmx.port:
        raise ValueError("[dmx] port is missing (see `ls /dev/serial/by-id/`)")
    names = [f.id for f in config.fixtures] + [g for g in {g for f in config.fixtures for g in f.groups}] + ["all"]
    machines = [m.id for m in config.smoke]
    for group in (names, machines, config.screens):
        if len(set(group)) != len(group):
            raise ValueError(f"ids must be unique (a fixture and a group cannot share a name): {', '.join(sorted(group))}")
        for name in group:
            if not ID_RE.fullmatch(name):
                raise ValueError(f"bad id {name!r}: use lower case letters, digits and dashes")
    used: dict[int, str] = {}
    spans = [(f.id, f.address, len(f.channels)) for f in config.fixtures if f.output == "dmx"]
    spans += [(m.id, m.address, 1) for m in config.smoke if m.output == "dmx"]
    for name, address, size in spans:
        if address < 1 or address + size - 1 > 512:
            raise ValueError(f"{name}: DMX channels must be within 1..512")
        for channel in range(address, address + size):
            if channel in used:
                raise ValueError(f"{name} and {used[channel]} both use DMX channel {channel}")
            used[channel] = name
    for fixture in config.fixtures:
        if fixture.output not in ("dmx", "hue", "wled"):
            raise ValueError(f"{fixture.id}: output must be dmx, hue or wled")
        if set(fixture.channels) - set("rgbwdf0"):
            raise ValueError(f"{fixture.id}: channels may only contain r g b w d f 0")
    for machine in config.smoke:
        if machine.output not in ("dmx", "mqtt"):
            raise ValueError(f"{machine.id}: output must be dmx or mqtt")
        if machine.max_on_s <= 0 or machine.min_off_s < 0:
            raise ValueError(f"{machine.id}: max_on_s must be positive and min_off_s not negative")


def load(path: str | None = None) -> tuple[Config, Path]:
    candidates = [Path(path)] if path else SEARCH
    source = next((p for p in candidates if p.exists()), None)
    if source is None:
        raise FileNotFoundError(path or "stage.toml")
    with open(source, "rb") as handle:
        data = tomllib.load(handle)
    config = Config(root=source.resolve().parent)
    config.fixtures = [_build(Fixture, item, "fixtures") for item in data.pop("fixtures", [])]
    config.smoke = [_build(SmokeMachine, item, "smoke") for item in data.pop("smoke", [])]
    config.screens = data.pop("screens", config.screens)
    for key, value in data.items():
        section = getattr(config, key, None)
        if not is_dataclass(section):
            raise ValueError(f"unknown section [{key}]")
        setattr(config, key, _build(type(section), value, f"[{key}]"))
    _check(config)
    return config, source
