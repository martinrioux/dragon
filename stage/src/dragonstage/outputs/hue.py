"""Philips Hue through the bridge's local API (v2).

The bridge accepts about 10 commands per second in total, so the lights take turns: the one
furthest from its wanted colour goes first, and the bridge fades between two updates. Good for
ambience; fast effects such as lightning belong on the DMX spots.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import aiohttp

from ..config import Config

THRESHOLD = 0.02
PERIOD_S = 0.11


def to_xy(rgb: tuple[float, float, float]) -> tuple[float, float]:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    x = 0.4124 * r + 0.3576 * g + 0.1805 * b
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = 0.0193 * r + 0.1192 * g + 0.9505 * b
    total = x + y + z
    return (round(x / total, 4), round(y / total, 4)) if total else (0.3127, 0.329)


def command(rgb: tuple[float, float, float], fade_s: float) -> dict:
    top = max(rgb)
    body: dict = {"on": {"on": top > 0.01}, "dynamics": {"duration": int(fade_s * 1000)}}
    if top > 0.01:
        x, y = to_xy(tuple(c / top for c in rgb))
        body |= {"dimming": {"brightness": round(100 * top, 1)}, "color": {"xy": {"x": x, "y": y}}}
    return body


class Hue:
    def __init__(self, config: Config, on_status: Callable[[str], None], scheme: str = "https"):
        self.config = config.hue
        self.on_status = on_status
        self.lights = {f.id: f.light for f in config.fixtures if f.output == "hue" and f.light}
        self.wanted: dict[str, tuple] = {}
        self.sent: dict[str, tuple] = {}
        self.base = f"{scheme}://{self.config.bridge}/clip/v2/resource/light/"

    def update(self, frame: dict, smoke: dict) -> None:
        self.wanted = {name: frame[name] for name in self.lights}

    def pending(self) -> list[str]:
        """Lights that need an update, most urgent first."""
        gap = {
            name: max(abs(a - b) for a, b in zip(color, self.sent.get(name, (9, 9, 9))))
            for name, color in self.wanted.items()
        }
        return sorted((n for n, g in gap.items() if g > THRESHOLD), key=gap.get, reverse=True)

    async def run(self) -> None:
        # The bridge's certificate is signed by Signify's private authority, for its id rather than its IP.
        async with aiohttp.ClientSession(
            headers={"hue-application-key": self.config.key},
            connector=aiohttp.TCPConnector(ssl=False),
            timeout=aiohttp.ClientTimeout(total=3),
        ) as session:
            while True:
                queue = self.pending()
                if queue:
                    name, color = queue[0], self.wanted[queue[0]]
                    try:
                        body = command(color, max(0.2, len(queue) * PERIOD_S))
                        async with session.put(self.base + self.lights[name], json=body) as reply:
                            if reply.status == 429:
                                await asyncio.sleep(1)
                            elif reply.status >= 400:
                                self.on_status(f"{name}: bridge answered {reply.status}")
                                self.sent[name] = color      # do not hammer the bridge with a bad light id
                            else:
                                self.sent[name] = color
                                self.on_status("ok")
                    except (aiohttp.ClientError, TimeoutError) as error:
                        self.on_status(f"bridge unreachable ({type(error).__name__})")
                        await asyncio.sleep(3)
                await asyncio.sleep(PERIOD_S)


async def pair(bridge: str) -> str:
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as session:
        async with session.post(f"https://{bridge}/api", json={"devicetype": "stage#pc", "generateclientkey": True}) as reply:
            answer = (await reply.json(content_type=None))[0]
    if "error" in answer:
        raise ValueError(f"{answer['error']['description']} (press the round button on the bridge, then retry within 30 s)")
    return answer["success"]["username"]


async def list_lights(bridge: str, key: str) -> list[tuple[str, str]]:
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as session:
        async with session.get(f"https://{bridge}/clip/v2/resource/light", headers={"hue-application-key": key}) as reply:
            reply.raise_for_status()
            return [(item["id"], item["metadata"]["name"]) for item in (await reply.json())["data"]]
