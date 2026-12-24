"""Twitch channel points, subs, cheers, raids and follows, through EventSub.

Chat itself (!dragon, !ask, thanking subs and raids out loud) is handled by dragonvoice.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import aiohttp

from ..config import TwitchConfig
from ..show import Show

log = logging.getLogger(__name__)

AUTH = "https://id.twitch.tv/oauth2"
API = "https://api.twitch.tv/helix"
SOCKET = "wss://eventsub.wss.twitch.tv/ws"
TOKEN_FILE = Path.home() / ".config/dragonstage/twitch.json"
SCOPES = "channel:read:redemptions channel:read:subscriptions bits:read moderator:read:followers"

SUBSCRIPTIONS = [
    ("channel.channel_points_custom_reward_redemption.add", "1", ("broadcaster_user_id",)),
    ("channel.subscribe", "1", ("broadcaster_user_id",)),
    ("channel.subscription.message", "1", ("broadcaster_user_id",)),
    ("channel.subscription.gift", "1", ("broadcaster_user_id",)),
    ("channel.cheer", "1", ("broadcaster_user_id",)),
    ("channel.raid", "1", ("to_broadcaster_user_id",)),
    ("channel.follow", "2", ("broadcaster_user_id", "moderator_user_id")),
]


def interpret(kind: str, event: dict) -> dict | None:
    """EventSub notification -> arguments for Show.on_twitch, or None to ignore it."""
    user = event.get("user_name") or event.get("from_broadcaster_user_name") or "quelqu'un"
    if kind == "channel.channel_points_custom_reward_redemption.add":
        return {"kind": "reward", "user": user, "reward": event["reward"]["title"], "text": event.get("user_input", "")}
    if kind == "channel.subscribe":    # people who receive a gift are covered by the gift event
        return None if event.get("is_gift") else {"kind": "sub", "user": user}
    short = {
        "channel.subscription.message": "sub",
        "channel.subscription.gift": "gift",
        "channel.cheer": "cheer",
        "channel.raid": "raid",
        "channel.follow": "follow",
    }.get(kind)
    return {"kind": short, "user": user} if short else None


def save_token(token: dict) -> None:
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = TOKEN_FILE.with_suffix(".tmp")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        json.dump({"access_token": token["access_token"], "refresh_token": token["refresh_token"]}, handle)
    temporary.replace(TOKEN_FILE)


async def login(client_id: str) -> None:
    """Device code login: the user approves on twitch.tv; no secret and no web server needed."""
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{AUTH}/device", data={"client_id": client_id, "scopes": SCOPES}) as reply:
            device = await reply.json()
            if reply.status != 200:
                raise ValueError(f"Twitch refused the client id: {device.get('message')}")
        print(f"Open {device['verification_uri']}\nand approve with your streamer account (code {device['user_code']}).")
        deadline = time.monotonic() + device["expires_in"]
        while time.monotonic() < deadline:
            await asyncio.sleep(device["interval"])
            form = {
                "client_id": client_id, "scopes": SCOPES, "device_code": device["device_code"],
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            }  # fmt: skip
            async with session.post(f"{AUTH}/token", data=form) as reply:
                token = await reply.json()
            if reply.status == 200:
                save_token(token)
                print(f"Connected. Token saved in {TOKEN_FILE}")
                return
            if token.get("message") != "authorization_pending":
                raise ValueError(f"Twitch: {token.get('message')}")
        raise ValueError("the code expired; try again")


class Unauthorised(Exception):
    pass


class Twitch:
    def __init__(self, config: TwitchConfig, show: Show, on_status: Callable[[str], None]):
        self.config, self.show, self.on_status = config, show, on_status
        self.seen: deque[str] = deque(maxlen=200)
        self.session: aiohttp.ClientSession | None = None
        self.token: dict = {}

    async def run(self) -> None:
        if not TOKEN_FILE.exists():
            self.on_status("not connected: run `stage twitch-login`")
            return
        self.token = json.loads(TOKEN_FILE.read_text())
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, connect=10)) as self.session:
            while True:
                try:
                    await self._connection(SOCKET)
                except Unauthorised as error:
                    self.on_status(f"{error}: run `stage twitch-login` again")
                    return
                except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError) as error:
                    self.on_status(f"reconnecting ({type(error).__name__}: {error})")
                await asyncio.sleep(5)

    async def _refresh(self) -> None:
        form = {"client_id": self.config.client_id, "grant_type": "refresh_token", "refresh_token": self.token["refresh_token"]}
        async with self.session.post(f"{AUTH}/token", data=form) as reply:
            if reply.status in (400, 401):
                raise Unauthorised("Twitch login expired")
            reply.raise_for_status()
            self.token = await reply.json()
        save_token(self.token)

    async def _api(self, method: str, path: str, **options) -> tuple[int, dict]:
        for attempt in (0, 1):
            headers = {"Authorization": f"Bearer {self.token['access_token']}", "Client-Id": self.config.client_id}
            async with self.session.request(method, API + path, headers=headers, **options) as reply:
                if reply.status == 401 and attempt == 0:
                    await self._refresh()
                    continue
                return reply.status, await reply.json()
        raise Unauthorised("Twitch refused the login")

    async def _subscribe(self, session_id: str) -> None:
        status, answer = await self._api("GET", "/users")
        if status != 200:
            raise ValueError(f"cannot read the account: {answer.get('message')}")
        user_id = answer["data"][0]["id"]
        failed = []
        for kind, version, keys in SUBSCRIPTIONS:
            body = {
                "type": kind, "version": version, "condition": dict.fromkeys(keys, user_id),
                "transport": {"method": "websocket", "session_id": session_id},
            }  # fmt: skip
            status, answer = await self._api("POST", "/eventsub/subscriptions", json=body)
            if status not in (202, 409):
                log.warning("Twitch refused %s: %s", kind, answer.get("message"))
                failed.append(kind)
        self.on_status(f"not available on this channel: {', '.join(failed)}" if failed else "ok")

    async def _connection(self, url: str) -> None:
        """Listen until the connection drops. Twitch may ask us to move to another address: that keeps subscriptions."""
        socket = await self.session.ws_connect(url)
        subscribed = False
        silence = 30.0
        try:
            while True:
                message = await socket.receive(timeout=silence)
                if message.type != aiohttp.WSMsgType.TEXT:
                    raise OSError(f"closed by Twitch ({socket.close_code})")
                data = json.loads(message.data)
                kind = data["metadata"]["message_type"]
                if kind == "session_welcome":
                    silence = (data["payload"]["session"].get("keepalive_timeout_seconds") or 10) + 10
                    if not subscribed:
                        await self._subscribe(data["payload"]["session"]["id"])
                        subscribed = True
                elif kind == "session_reconnect":
                    replacement = await self.session.ws_connect(data["payload"]["session"]["reconnect_url"])
                    await socket.close()
                    socket = replacement
                elif kind == "revocation":
                    self.on_status(f"{data['payload']['subscription']['type']} was revoked: run `stage twitch-login`")
                elif kind == "notification" and data["metadata"]["message_id"] not in self.seen:
                    self.seen.append(data["metadata"]["message_id"])
                    if arguments := interpret(data["metadata"]["subscription_type"], data["payload"]["event"]):
                        self.show.on_twitch(**arguments)
        finally:
            await socket.close()
