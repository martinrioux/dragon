"""Web server: the scene builder, the pages shown on the TV and the projector, and the HTTP API."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

from .config import Config
from .effects import EFFECTS
from .outputs.infrared import load_codes
from .scenes import OVERLAYS, TWITCH_EVENTS, Library, media_files, validate
from .show import Show
from .sounds import BUILTIN

WEB = Path(__file__).parent / "web"
PREVIEW_HZ = 15


@web.middleware
async def guard(request: web.Request, handler):
    """Refuse requests made by other web sites open in the same browser; report bad input as JSON."""
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc != request.host:
        raise web.HTTPForbidden(text="cross-site request")
    try:
        return await handler(request)
    except KeyError as error:
        return web.json_response({"error": f"missing or unknown: {error}"}, status=400)
    except (ValueError, TypeError) as error:
        return web.json_response({"error": str(error)}, status=400)


class Server:
    def __init__(self, config: Config, show: Show, library: Library):
        self.config, self.show, self.library = config, show, library
        self.controls: dict[web.WebSocketResponse, asyncio.Queue] = {}
        self.screens: dict[web.WebSocketResponse, tuple[str, asyncio.Queue]] = {}
        self.shown: dict[str, dict] = {}
        self.last_frame = 0.0
        show.on_frame.append(self.frame)
        show.on_change.append(self.changed)
        show.on_strike.append(self.strike)
        self.app = web.Application(middlewares=[guard])
        (config.root / "media").mkdir(exist_ok=True)
        self.app.add_routes(
            [
                web.get("/", lambda r: web.FileResponse(WEB / "index.html")),
                web.get("/screen/{name}", self.screen_page),
                web.get("/ws", self.control_socket),
                web.get("/ws/screen/{name}", self.screen_socket),
                web.get("/api/config", self.get_config),
                web.get("/api/scenes", self.get_scenes),
                web.put("/api/scenes/{id}", self.put_scene),
                web.delete("/api/scenes/{id}", self.delete_scene),
                web.post("/api/go/{id}", self.go),
                web.post("/api/preview", self.preview),
                web.post("/api/stop", self.stop),
                web.post("/api/say", self.say),
                web.post("/api/arm", self.arm),
                web.static("/media", config.root / "media"),
            ]
        )

    # -- pushing to browsers ----------------------------------------------------

    @staticmethod
    def _put(queue: asyncio.Queue, message: dict) -> None:
        if queue.full():          # a stalled browser must not use up memory; it only misses old frames
            queue.get_nowait()
        queue.put_nowait(message)

    def frame(self, frame: dict, smoke: dict) -> None:
        now = time.monotonic()
        if not self.controls or now - self.last_frame < 1 / PREVIEW_HZ:
            return
        self.last_frame = now
        lights = {n: "#" + "".join(f"{round(255 * v):02x}" for v in c) for n, c in frame.items()}
        for queue in self.controls.values():
            self._put(queue, {"type": "frame", "lights": lights, "smoke": smoke})

    def changed(self) -> None:
        for queue in self.controls.values():
            self._put(queue, {"type": "state", **self.show.state()})
        for name in self.config.screens:
            look = self.show.screen(name)
            if look != self.shown.get(name):
                self.shown[name] = look
                for screen, queue in self.screens.values():
                    if screen == name:
                        self._put(queue, {"type": "show", **look})

    def strike(self) -> None:
        for _, queue in self.screens.values():
            self._put(queue, {"type": "strike"})
        for queue in self.controls.values():
            self._put(queue, {"type": "strike"})

    async def _pump(self, request: web.Request, first: dict, register, unregister) -> web.WebSocketResponse:
        socket = web.WebSocketResponse(heartbeat=20)
        await socket.prepare(request)
        queue: asyncio.Queue = asyncio.Queue(maxsize=50)
        queue.put_nowait(first)
        register(socket, queue)

        async def send() -> None:
            while True:
                await socket.send_json(await queue.get())

        sender = asyncio.create_task(send())
        try:
            async for message in socket:
                if message.type == WSMsgType.ERROR:
                    break
        finally:
            sender.cancel()
            unregister(socket)
        return socket

    async def control_socket(self, request):
        return await self._pump(
            request, {"type": "state", **self.show.state()}, self.controls.__setitem__, self.controls.pop
        )

    async def screen_socket(self, request):
        name = self._screen(request)
        return await self._pump(
            request, {"type": "show", **self.show.screen(name)},
            lambda socket, queue: self.screens.__setitem__(socket, (name, queue)), self.screens.pop,
        )  # fmt: skip

    def _screen(self, request) -> str:
        if request.match_info["name"] not in self.config.screens:
            raise web.HTTPNotFound(text=f"screens: {', '.join(self.config.screens)}")
        return request.match_info["name"]

    # -- pages and API ----------------------------------------------------------

    async def screen_page(self, request):
        self._screen(request)
        return web.FileResponse(WEB / "screen.html")

    async def get_config(self, request):
        return web.json_response(
            {
                "fixtures": [
                    {"id": f.id, "name": f.name or f.id, "output": f.output, "x": f.x, "y": f.y} for f in self.config.fixtures
                ],
                "targets": self.show.targets,
                "smoke": [
                    {"id": m.id, "name": m.name or m.id, "max_on_s": m.max_on_s, "min_off_s": m.min_off_s}
                    for m in self.config.smoke
                ],
                "screens": self.config.screens,
                "effects": list(EFFECTS),
                "overlays": OVERLAYS,
                "twitch_events": TWITCH_EVENTS,
                "sounds": [f"builtin:{name}" for name in BUILTIN],
                "infrared": sorted(load_codes(self.config.root)),
                "media": media_files(self.config.root),
            }
        )

    async def get_scenes(self, request):
        return web.json_response(self.library.scenes)

    async def put_scene(self, request):
        return web.json_response(self.library.save(request.match_info["id"], await request.json()))

    async def delete_scene(self, request):
        self.library.delete(request.match_info["id"])
        return web.json_response({"ok": True})

    async def go(self, request):
        self.show.go(request.match_info["id"], request.query.get("source", ""))
        return web.json_response({"ok": True})

    async def preview(self, request):
        self.show.play(validate(await request.json(), self.config), None, "preview")
        return web.json_response({"ok": True})

    async def stop(self, request):
        self.show.stop()
        return web.json_response({"ok": True})

    async def say(self, request):
        text = (await request.json())["text"]
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 1000:
            raise ValueError("text must be 1 to 1000 characters")
        self.show.say(text.strip())
        return web.json_response({"ok": True})

    async def arm(self, request):
        for trigger, on in (await request.json()).items():
            self.show.arm(trigger, on)
        return web.json_response({"ok": True})
