"""Hardware profiles, one per dragon. Pick one with [rig] model in the config."""

from __future__ import annotations

from importlib import import_module

from ..config import RigConfig
from .base import Robot
from .link import DryLink, SerialLink

MODELS = {"v1": "v1:DragonV1", "v2": "v2:DragonV2"}


def robot_class(model: str) -> type[Robot]:
    if model not in MODELS:
        raise ValueError(f"unknown [rig] model {model!r}; known: {', '.join(MODELS)}")
    module, name = MODELS[model].split(":")
    return getattr(import_module(f".{module}", __name__), name)


def make_robot(cfg: RigConfig, dry_run: bool = False, trace: str | None = None) -> Robot:
    cls = robot_class(cfg.model)
    if dry_run:
        return cls(cfg, DryLink(), trace)
    link = SerialLink(cfg.port, cfg.baud, cls.model, cls.firmware_hint)
    robot = cls(cfg, link, trace)
    link.on_connect = robot.on_connect  # later reconnections resend the robot's state
    return robot
