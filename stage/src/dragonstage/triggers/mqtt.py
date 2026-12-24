"""MQTT: scenes triggered by buttons, Home Assistant, Node-RED...; also drives smoke machines on smart plugs.

<prefix>/go    payload = scene id        <prefix>/state     (published, retained) current scene
<prefix>/stop  any payload               <prefix>/say       payload = text for the dragon
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

import aiomqtt

from ..config import Config
from ..show import Show

log = logging.getLogger(__name__)


class Mqtt:
    def __init__(self, config: Config, show: Show, on_status: Callable[[str], None]):
        self.config, self.show, self.on_status = config.mqtt, show, on_status
        self.machines = {m.id: m for m in config.smoke if m.output == "mqtt"}
        self.smoke: dict[str, bool] = dict.fromkeys(self.machines, False)
        self.wake = asyncio.Event()

    def update(self, frame: dict, smoke: dict[str, bool]) -> None:
        wanted = {name: smoke[name] for name in self.machines}
        if wanted != self.smoke:
            self.smoke = wanted
            self.wake.set()

    def changed(self) -> None:
        self.wake.set()

    def _will(self) -> aiomqtt.Will | None:
        """If this PC dies, the broker itself switches the (first) smoke machine off."""
        for machine in self.machines.values():
            return aiomqtt.Will(machine.topic, machine.off, qos=1)
        return None

    async def run(self) -> None:
        cfg = self.config
        while True:
            try:
                async with aiomqtt.Client(
                    cfg.host, cfg.port, username=cfg.user or None, password=cfg.password or None,
                    will=self._will(), keepalive=5,
                ) as client:  # fmt: skip
                    await client.subscribe(f"{cfg.prefix}/+")
                    self.on_status("ok")
                    sender = asyncio.create_task(self._send(client))
                    try:
                        await self._listen(client)
                    finally:
                        sender.cancel()
                        for machine in self.machines.values():
                            await client.publish(machine.topic, machine.off, qos=1)
            except aiomqtt.MqttError as error:
                self.on_status(str(error))
                await asyncio.sleep(3)

    async def _send(self, client: aiomqtt.Client) -> None:
        sent_smoke: dict[str, bool] = {}
        sent_state = None
        while True:
            self.wake.clear()
            for name, on in self.smoke.items():
                if sent_smoke.get(name) != on:
                    machine = self.machines[name]
                    await client.publish(machine.topic, machine.on if on else machine.off, qos=1)
                    sent_smoke[name] = on
            state = json.dumps({"scene": self.show.base.id, "name": self.show.base.scene["name"]})
            if state != sent_state:
                await client.publish(f"{self.config.prefix}/state", state, retain=True)
                sent_state = state
            await self.wake.wait()

    async def _listen(self, client: aiomqtt.Client) -> None:
        async for message in client.messages:
            if message.retain:        # an old command kept by the broker is not a new order
                continue
            topic = message.topic.value.rsplit("/", 1)[1]
            payload = (message.payload or b"").decode(errors="replace").strip()
            try:
                if topic == "go":
                    self.show.go(payload, "MQTT")
                elif topic == "stop":
                    self.show.stop()
                elif topic == "say" and payload:
                    self.show.say(payload)
            except ValueError as error:
                log.warning("MQTT %s: %s", message.topic, error)
