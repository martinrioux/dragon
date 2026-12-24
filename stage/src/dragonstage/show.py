"""The show: which scene is on, what every light, screen, speaker and smoke machine does right now."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Callable

from .config import Config
from .effects import BLACK, EFFECTS, Rgb, mix, parse
from .scenes import Library
from .smoke import Smoke
from .sounds import Speaker

log = logging.getLogger(__name__)

FPS = 40
HOUSE_LIGHTS = {
    "name": "House lights", "kind": "scene", "transition": 1.0,
    "lights": {"all": {"color": "#ffc58f", "level": 0.6}},
    "effects": [], "screens": {}, "sounds": [], "smoke": [], "infrared": [], "dragon": "",
}  # fmt: skip


class Look:
    """A scene or moment being played."""

    def __init__(self, scene: dict, scene_id: str | None, targets: dict[str, list[str]], now: float):
        self.scene, self.id, self.started = scene, scene_id, now
        self.colors: dict[str, Rgb] = {}
        for target, names in targets.items():       # ordered: all, then groups, then single lights
            if target in scene["lights"]:
                look = scene["lights"][target]
                self.colors.update(dict.fromkeys(names, parse(look["color"], look["level"])))
        self.effects = [EFFECTS[e["type"]](e, targets[e["target"]]) for e in scene["effects"]]

    def apply(self, frame: dict[str, Rgb], now: float) -> list:
        """Draw this look over the frame. Returns the lightning effects that struck."""
        frame.update(self.colors)
        return [e for e in self.effects if e.apply(frame, now - self.started)]


class Show:
    def __init__(self, config: Config, library: Library, speaker: Speaker):
        self.config, self.library, self.speaker = config, library, speaker
        self.targets = config.targets()
        now = time.monotonic()
        self.frame: dict[str, Rgb] = {f.id: BLACK for f in config.fixtures}
        self.previous_frame = dict(self.frame)
        self.base = Look(HOUSE_LIGHTS, None, self.targets, now)
        self.moments: dict[str, Look] = {}
        self.smoke = {m.id: Smoke(m) for m in config.smoke}
        self.armed = {"voice": True, "twitch": True}
        self.status: dict[str, str] = {}            # output or trigger -> "ok" or what is wrong
        self.history: list[dict] = []
        self.dragon = None                          # outputs.dragon.Dragon
        self.infrared = None                        # outputs.infrared.Infrared
        self.on_frame: list[Callable[[dict[str, Rgb], dict[str, bool]], None]] = []
        self.on_change: list[Callable[[], None]] = []
        self.on_strike: list[Callable[[], None]] = []
        self.last_viewer_scene = -1e9
        self.moment_count = 0
        self.thunder_count = 0
        self.tasks: set[asyncio.Task] = set()

    # -- commands ---------------------------------------------------------------

    def go(self, scene_id: str, source: str = "") -> None:
        if scene_id not in self.library.scenes:
            raise ValueError(f"unknown scene {scene_id!r}")
        self.play(self.library.scenes[scene_id], scene_id, source)

    def play(self, scene: dict, scene_id: str | None = None, source: str = "") -> None:
        now = time.monotonic()
        look = Look(scene, scene_id, self.targets, now)
        if scene["kind"] == "moment":
            self.moment_count += 1
            key = f"moment{self.moment_count}"
            self.moments[key] = look
            fade = 0.0
        else:
            key, fade = "scene", scene["transition"]
            self.previous_frame = dict(self.frame)
            self.base = look
            for smoke in self.smoke.values():
                smoke.cancel("scene")
        self._spawn(self.speaker.play(key, scene["sounds"], fade))
        for index, puff in enumerate(scene["smoke"]):
            self.smoke[puff["machine"]].start(f"{key}/{index}", puff, now)
        if self.infrared and scene["infrared"]:
            self.infrared.press(scene["infrared"])
        if scene["dragon"]:
            self.say(scene["dragon"])
        self.note(f"{scene['name']}" + (f" ({source})" if source else ""))

    def stop(self) -> None:
        """Back to house lights: no smoke, no sound, no effects, and the dragon stops talking."""
        for smoke in self.smoke.values():
            smoke.cancel()
        for key in list(self.speaker.playing):
            self.speaker.stop(key, 0.3)
        self.speaker.stop("scene", 0.3)
        for key in self.moments:                    # also those whose sound is still loading
            self.speaker.stop(key, 0.3)
        self.moments.clear()
        self.play(HOUSE_LIGHTS, None)
        if self.dragon:
            self._spawn(self.dragon.post("/skip"))

    def say(self, text: str) -> None:
        """Trusted text; dragonvoice tags such as [roar] are allowed."""
        if self.dragon:
            self._spawn(self.dragon.post("/say", text=text))
        else:
            log.info("(no dragon) %s", text)

    def dragon_event(self, template: str, **words: str) -> None:
        """A dragonvoice template. The words may come from viewers: dragonvoice cleans them."""
        if self.dragon:
            self._spawn(self.dragon.post("/event", template=template, **words))

    def on_phrase(self, phrase: str) -> None:
        scene_id = self.library.phrases().get(phrase)
        if scene_id and self.armed["voice"]:
            self.go(scene_id, "voice")

    def on_twitch(self, kind: str, user: str, reward: str = "", text: str = "") -> None:
        if not self.armed["twitch"]:
            return
        cfg = self.config.twitch
        if kind == "reward" and cfg.speak_reward and reward.casefold() == cfg.speak_reward.casefold():
            self.dragon_event("chat", user=user, message=text)
            self.note(f"{user} made the dragon speak")
        if kind == "follow" and cfg.speak_follows:
            self.dragon_event("follow", user=user)
        scene_id = self.library.for_twitch(f"reward:{reward}" if kind == "reward" else kind)
        if scene_id:
            now = time.monotonic()
            if now - self.last_viewer_scene < cfg.cooldown_s:
                self.note(f"{user}: too soon after the last viewer scene, skipped")
                return
            self.last_viewer_scene = now
            self.go(scene_id, f"Twitch, {user}")

    def arm(self, trigger: str, on: bool) -> None:
        if trigger not in self.armed:
            raise ValueError("only voice and twitch can be armed")
        self.armed[trigger] = bool(on)
        self.changed()

    # -- state ------------------------------------------------------------------

    def note(self, text: str) -> None:
        log.info("%s", text)
        self.history = [{"time": time.strftime("%H:%M:%S"), "text": text}, *self.history[:19]]
        self.changed()

    def set_status(self, name: str, status: str) -> None:
        if self.status.get(name) != status:
            self.status[name] = status
            log.log(logging.INFO if status == "ok" else logging.WARNING, "%s: %s", name, status)
            self.changed()

    def changed(self) -> None:
        for callback in self.on_change:
            callback()

    def state(self) -> dict:
        return {
            "scene": self.base.id,
            "scene_name": self.base.scene["name"],
            "moments": [m.id for m in self.moments.values()],
            "armed": self.armed,
            "status": self.status,
            "history": self.history,
        }

    def screen(self, name: str) -> dict:
        """What a screen shows now: the latest moment that uses it, else the scene."""
        for look in [*reversed(self.moments.values()), self.base]:
            if name in look.scene["screens"]:
                return {**look.scene["screens"][name], "transition": look.scene["transition"]}
        return {"color": "#000000", "media": "", "overlays": [], "transition": self.base.scene["transition"]}

    def _spawn(self, coroutine) -> None:
        task = asyncio.get_running_loop().create_task(coroutine)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    # -- clock ------------------------------------------------------------------

    def tick(self, now: float) -> None:
        frame = {name: BLACK for name in self.frame}
        strikes = self.base.apply(frame, now)
        transition = self.base.scene["transition"]
        if transition and now - self.base.started < transition:
            k = (now - self.base.started) / transition
            frame = {name: mix(self.previous_frame[name], color, k) for name, color in frame.items()}
        for key, look in list(self.moments.items()):
            age, duration = now - look.started, look.scene["duration"]
            if age >= duration:
                del self.moments[key]
                self.speaker.stop(key, 0.5)
                if self.infrared and look.scene["infrared"]:     # give the candles back to the scene
                    self.infrared.press(self.base.scene["infrared"])
                self.changed()
                continue
            fade = min(look.scene["transition"], duration / 2)
            k = min(1.0, age / fade, (duration - age) / fade) if fade else 1.0
            over = dict(frame)
            strikes += look.apply(over, now)
            frame = {name: mix(color, over[name], k) for name, color in frame.items()}
        self.frame = frame
        if strikes:
            for callback in self.on_strike:
                callback()
            if any(e.thunder for e in strikes):
                self._spawn(self._thunder())
        smoke = {name: machine.tick(now) for name, machine in self.smoke.items()}
        for callback in self.on_frame:
            callback(frame, smoke)

    async def _thunder(self) -> None:
        self.thunder_count += 1
        key = f"thunder{self.thunder_count % 4}"    # a few can overlap
        base = self.base
        await asyncio.sleep(random.uniform(0.2, 1.2))
        if self.base is base:
            await self.speaker.play(key, [{"file": "builtin:thunder", "volume": random.uniform(0.6, 1), "loop": False}])

    async def run(self) -> None:
        while True:
            try:
                self.tick(time.monotonic())
            except Exception:
                log.exception("error while rendering the show")
            await asyncio.sleep(1 / FPS)
