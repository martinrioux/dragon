"""The dragon: a client of dragonvoice's HTTP control."""

from __future__ import annotations

import logging
from collections.abc import Callable

import aiohttp

log = logging.getLogger(__name__)


class Dragon:
    def __init__(self, url: str, on_status: Callable[[str], None]):
        self.url = url.rstrip("/")
        self.on_status = on_status

    async def post(self, path: str, **body) -> None:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
                async with session.post(self.url + path, json=body) as reply:
                    if reply.status == 200:
                        self.on_status("ok")
                    else:
                        self.on_status(f"{path} refused: {(await reply.text())[:200]}")
        except (aiohttp.ClientError, TimeoutError) as error:
            self.on_status(f"dragonvoice not reachable at {self.url} ({type(error).__name__})")
