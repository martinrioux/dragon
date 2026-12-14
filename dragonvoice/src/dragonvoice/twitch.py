"""Read-only Twitch chat over IRC. Anonymous: no account, token or app registration needed."""

from __future__ import annotations

import logging
import random
import socket
import ssl
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

HOST, PORT = "irc.chat.twitch.tv", 6697
# USERNOTICE msg-id -> template name
NOTICES = {"sub": "sub", "resub": "sub", "subgift": "subgift", "raid": "raid"}


def parse_line(line: str) -> tuple[dict[str, str], str, str, str]:
    """IRC line -> (tags, sender login, command, trailing text)."""
    tags: dict[str, str] = {}
    if line.startswith("@"):
        raw, line = line[1:].split(" ", 1)
        for pair in raw.split(";"):
            key, _, value = pair.partition("=")
            tags[key] = value.replace("\\s", " ")
    sender = ""
    if line.startswith(":"):
        prefix, line = line[1:].split(" ", 1)
        sender = prefix.split("!", 1)[0]
    head, _, trailing = line.partition(" :")
    return tags, sender, head.split(" ", 1)[0], trailing


class TwitchChat(threading.Thread):
    def __init__(
        self,
        channel: str,
        on_message: Callable[[str, str], None],
        on_event: Callable[[str, str], None],
    ):
        super().__init__(name="twitch", daemon=True)
        self.channel = channel.lower().lstrip("#")
        self.on_message = on_message
        self.on_event = on_event

    def run(self) -> None:
        while True:
            try:
                self._session()
            except OSError as error:
                log.warning("Twitch connection lost (%s), reconnecting in 5 s", error)
            time.sleep(5)

    def _session(self) -> None:
        raw = socket.create_connection((HOST, PORT), timeout=30)
        with ssl.create_default_context().wrap_socket(raw, server_hostname=HOST) as sock:
            sock.settimeout(400)  # Twitch pings about every 5 minutes
            sock.sendall(
                f"CAP REQ :twitch.tv/tags twitch.tv/commands\r\nNICK justinfan{random.randint(10000, 99999)}\r\n"
                f"JOIN #{self.channel}\r\n".encode()
            )
            log.info("listening to Twitch chat #%s", self.channel)
            buffer = b""
            while True:
                data = sock.recv(4096)
                if not data:
                    raise OSError("closed by server")
                buffer += data
                *lines, buffer = buffer.split(b"\r\n")
                for line in lines:
                    self._handle(sock, line.decode("utf-8", errors="replace"))

    def _handle(self, sock, line: str) -> None:
        if line.startswith("PING"):
            sock.sendall(line.replace("PING", "PONG", 1).encode() + b"\r\n")
            return
        tags, sender, command, text = parse_line(line)
        try:
            if command == "PRIVMSG":
                self.on_message(tags.get("display-name") or sender, text)
            elif command == "USERNOTICE" and tags.get("msg-id") in NOTICES:
                user = tags.get("msg-param-displayName") or tags.get("display-name") or tags.get("login", "")
                self.on_event(NOTICES[tags["msg-id"]], user)
        except Exception:
            log.exception("error while handling chat line")
