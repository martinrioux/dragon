"""Drive the dragon with a game controller (Xbox, or anything SDL knows: PlayStation, 8BitDo...).

Works over USB, Bluetooth or the Xbox wireless adapter. Button names follow the Xbox layout.
Sticks steer the head and hand it back to the automatic motion when released; triggers open
the jaw and dim the eyes; buttons run the actions configured in [gamepad.buttons].
"""

from __future__ import annotations

import logging
import os
import threading
import time

from .config import GamepadConfig
from .motion import GESTURES, MOODS, Manual

log = logging.getLogger(__name__)

POLL_S = 0.02


def _sdl():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")   # no window needed
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
    os.environ.setdefault("SDL_NO_SIGNAL_HANDLERS", "1")  # keep Ctrl+C working
    import pygame
    from pygame._sdl2 import controller

    pygame.display.init()      # SDL only delivers controller events with the video subsystem up
    controller.init()
    buttons = {
        "a": pygame.CONTROLLER_BUTTON_A, "b": pygame.CONTROLLER_BUTTON_B,
        "x": pygame.CONTROLLER_BUTTON_X, "y": pygame.CONTROLLER_BUTTON_Y,
        "lb": pygame.CONTROLLER_BUTTON_LEFTSHOULDER, "rb": pygame.CONTROLLER_BUTTON_RIGHTSHOULDER,
        "back": pygame.CONTROLLER_BUTTON_BACK, "start": pygame.CONTROLLER_BUTTON_START,
        "guide": pygame.CONTROLLER_BUTTON_GUIDE,
        "ls": pygame.CONTROLLER_BUTTON_LEFTSTICK, "rs": pygame.CONTROLLER_BUTTON_RIGHTSTICK,
        "up": pygame.CONTROLLER_BUTTON_DPAD_UP, "down": pygame.CONTROLLER_BUTTON_DPAD_DOWN,
        "left": pygame.CONTROLLER_BUTTON_DPAD_LEFT, "right": pygame.CONTROLLER_BUTTON_DPAD_RIGHT,
    }
    axes = {
        "lx": pygame.CONTROLLER_AXIS_LEFTX, "ly": pygame.CONTROLLER_AXIS_LEFTY,
        "rx": pygame.CONTROLLER_AXIS_RIGHTX, "ry": pygame.CONTROLLER_AXIS_RIGHTY,
        "lt": pygame.CONTROLLER_AXIS_TRIGGERLEFT, "rt": pygame.CONTROLLER_AXIS_TRIGGERRIGHT,
    }
    return pygame, controller, buttons, axes


def _shape(value: float, deadzone: float) -> float:
    """Stick value -1..1 with a dead zone, rescaled so the response starts at 0."""
    if abs(value) < deadzone:
        return 0.0
    sign = 1 if value > 0 else -1
    return sign * min(1.0, (abs(value) - deadzone) / (1 - deadzone))


def check_action(action: str) -> None:
    """Raise ValueError for a button action that cannot work, so typos show up at start-up."""
    kind, _, argument = action.partition(":")
    if kind in ("gesture", "act") and argument not in GESTURES:
        raise ValueError(f"[gamepad.buttons] unknown gesture in {action!r}; known: {', '.join(sorted(GESTURES))}")
    if kind == "mood" and argument not in MOODS:
        raise ValueError(f"[gamepad.buttons] unknown mood in {action!r}; known: {', '.join(MOODS)}")
    if kind not in ("gesture", "act", "mood", "say", "event", "smoke", "sleep", "skip", ""):
        raise ValueError(f"[gamepad.buttons] unknown action {action!r}")


class Gamepad(threading.Thread):
    def __init__(self, cfg: GamepadConfig, app):
        super().__init__(name="gamepad", daemon=True)
        self.cfg = cfg
        self.app = app
        self.director = app.director
        self.performer = app.director.performer
        self.performer.manual_hold_s = cfg.hold_s
        for name, action in cfg.buttons.items():
            check_action(action)
        self.pad = None

    # -- actions ---------------------------------------------------------------

    def do(self, action: str) -> None:
        kind, _, argument = action.partition(":")
        log.info("gamepad: %s", action)
        if kind == "gesture":                       # immediate, no sound
            self.performer.trigger(argument)
        elif kind == "act":                          # with its sound; queued after current speech
            self.director.act(argument)
        elif kind == "mood":
            self.director.set_mood(argument)
        elif kind == "say":
            self.app.say(argument)
        elif kind == "event":                        # event:follow user=Bob
            template, *pairs = argument.split()
            self.app.event(template, **dict(pair.split("=", 1) for pair in pairs))
        elif kind == "smoke":
            self.director.rig.smoke(int(argument) if argument else self.app.config.motion.smoke_ms)
        elif kind == "sleep":                        # toggle
            self.director.act("wake" if self.performer.asleep else "sleep")
        elif kind == "skip":
            self.director.skip()

    def _rumble(self, strength: float, ms: int) -> None:
        if self.pad and self.cfg.rumble:
            try:
                self.pad.rumble(strength, strength, ms)
            except Exception:  # not every controller / driver supports it
                pass

    # -- loop --------------------------------------------------------------------

    def run(self) -> None:
        try:
            pygame, controller, buttons, axes = _sdl()
        except ImportError:
            log.error("gamepad support needs pygame: pip install pygame")
            return
        names = {code: name for name, code in buttons.items()}
        warned = False
        while True:
            for event in pygame.event.get():
                if event.type == pygame.CONTROLLERDEVICEADDED and self.pad is None:
                    self.pad = controller.Controller(event.device_index)
                    log.info("gamepad connected: %s", self.pad.name)
                    self._rumble(0.4, 200)
                elif event.type == pygame.CONTROLLERDEVICEREMOVED and self.pad is not None:
                    if not self.pad.attached():
                        log.warning("gamepad disconnected")
                        self.pad = None
                        self.performer.manual = Manual()
                elif event.type == pygame.CONTROLLERBUTTONDOWN and self.pad is not None:
                    action = self.cfg.buttons.get(names.get(event.button, ""), "")
                    if action:
                        try:
                            self.do(action)
                        except Exception:
                            log.exception("gamepad action %r failed", action)

            if self.pad is None:
                if not warned and controller.get_count() == 0:
                    log.info("no gamepad yet; plug one in or pair it, it will be picked up")
                    warned = True
                time.sleep(0.2)
                continue

            def axis(name: str) -> float:
                return self.pad.get_axis(axes[name]) / 32767

            invert = -1 if self.cfg.invert_y else 1
            turn = _shape(axis("lx"), self.cfg.deadzone)
            pitch = -_shape(axis("ly"), self.cfg.deadzone) * invert  # stick up = head up
            lean = _shape(axis("rx"), self.cfg.deadzone)
            self.performer.manual = Manual(
                turn=turn * self.cfg.turn_range,
                pitch=pitch * self.cfg.pitch_range,
                lean=lean * self.cfg.lean_range,
                jaw=_shape(axis("rt"), 0.05),
                dim=_shape(axis("lt"), 0.05),
                steering=bool(turn or pitch or lean),
            )
            time.sleep(POLL_S)


def monitor() -> None:
    """`dragon pad`: print what the controller sends, to check it is seen and mapped right."""
    pygame, controller, buttons, axes = _sdl()
    names = {code: name for name, code in buttons.items()}
    pad = None
    print("Waiting for a controller... (Ctrl+C to quit)", flush=True)
    last = ""
    while True:
        for event in pygame.event.get():
            if event.type == pygame.CONTROLLERDEVICEADDED and pad is None:
                pad = controller.Controller(event.device_index)
                print(f"connected: {pad.name}", flush=True)
            elif event.type == pygame.CONTROLLERDEVICEREMOVED:
                print("disconnected", flush=True)
                pad = None
            elif event.type == pygame.CONTROLLERBUTTONDOWN:
                print(f"\nbutton {names.get(event.button, event.button)}", flush=True)
        if pad is not None:
            line = "  ".join(f"{name} {pad.get_axis(code) / 32767:+.2f}" for name, code in axes.items())
            if line != last:
                print("\r" + line, end="", flush=True)
                last = line
        time.sleep(0.05)
