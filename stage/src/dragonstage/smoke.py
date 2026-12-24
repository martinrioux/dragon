"""Smoke rhythm, with limits no scene, viewer or trigger can exceed."""

from __future__ import annotations

from .config import SmokeMachine


class Smoke:
    def __init__(self, machine: SmokeMachine):
        self.machine = machine
        self.programs: dict[str, tuple[float, dict]] = {}   # who asked -> (start time, {delay, on, off})
        self.on = False
        self.since = -1e9                                   # last time it switched on or off

    def start(self, key: str, puff: dict, now: float) -> None:
        self.programs[key] = (now, puff)

    def cancel(self, prefix: str = "") -> None:
        self.programs = {k: v for k, v in self.programs.items() if not k.startswith(prefix)}

    def _wanted(self, now: float) -> bool:
        wanted = False
        for key, (start, puff) in list(self.programs.items()):
            t = now - start - puff["delay"]
            if t < 0:
                continue
            if puff["off"] == 0:
                if t >= puff["on"]:
                    del self.programs[key]
                else:
                    wanted = True
            elif t % (puff["on"] + puff["off"]) < puff["on"]:
                wanted = True
        return wanted

    def tick(self, now: float) -> bool:
        wanted = self._wanted(now)
        if self.on and (not wanted or now - self.since >= self.machine.max_on_s):
            self.on, self.since = False, now
        elif not self.on and wanted and now - self.since >= self.machine.min_off_s:
            self.on, self.since = True, now
        return self.on
