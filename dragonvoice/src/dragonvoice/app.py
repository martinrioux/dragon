"""Glue: decides what the dragon says for chat messages, events, questions and HTTP requests."""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import Config
from .director import Director
from .text import sanitize

log = logging.getLogger(__name__)


class App:
    def __init__(self, config: Config, director: Director):
        self.config = config
        self.director = director
        self.brain = None
        self.questions: queue.Queue[tuple[str, str]] = queue.Queue()
        self.last_spoke: dict[str, float] = {}
        threading.Thread(target=self._answer_loop, name="brain", daemon=True).start()

    def _clean(self, text: str) -> str:
        return sanitize(text, self.config.text, self.config.text.allow_tags_from_chat)

    # -- the three kinds of speech ----------------------------------------------

    def say(self, text: str) -> None:
        """Trusted text, tags allowed."""
        self.director.say(text)

    def event(self, template: str, **fields: str) -> None:
        """A fixed sentence with varying words. The words are untrusted, the template is not."""
        if template not in self.config.templates:
            raise ValueError(f"unknown template {template!r}; known: {', '.join(self.config.templates)}")
        values = defaultdict(str, {key: self._clean(str(value)) for key, value in fields.items()})
        self.director.say(self.config.templates[template].format_map(values))

    def ask(self, user: str, question: str) -> None:
        """Answer with the LLM. Returns immediately; the answer is spoken as it is generated."""
        question = self._clean(question)
        if not question:
            return
        if self.config.templates.get("ask"):
            self.event("ask", user=user, message=question)  # read the question while Claude thinks
        self.questions.put((self._clean(user), question))

    def _answer_loop(self) -> None:
        while True:
            user, question = self.questions.get()
            try:
                if self.brain is None:
                    from .llm import Brain

                    self.brain = Brain(self.config.llm)
                mood = None
                for sentence in self.brain.reply(user, question):
                    mood = self.director.say(sentence, mood)
            except Exception:
                log.exception("could not answer %r", question)
            finally:
                self.questions.task_done()

    def wait(self) -> None:
        self.questions.join()
        self.director.wait_idle()

    # -- Twitch -----------------------------------------------------------------

    def on_chat(self, user: str, message: str) -> None:
        cfg = self.config.twitch
        if user.lower() in (name.lower() for name in cfg.ignore_users):
            return
        command, _, rest = message.strip().partition(" ")
        command = command.lower()
        if cfg.ask_command and command == cfg.ask_command.lower():
            action = lambda: self.ask(user, rest)
        elif cfg.say_command and command == cfg.say_command.lower():
            action = lambda: self.event("chat", user=user, message=rest)
        elif cfg.read_all and not message.startswith("!"):
            action = lambda: self.event("chat", user=user, message=message)
        else:
            return
        now = time.monotonic()
        if now - self.last_spoke.get(user.lower(), -1e9) < cfg.user_cooldown_s:
            log.info("%s is on cooldown, ignored", user)
            return
        self.last_spoke[user.lower()] = now
        action()

    def on_twitch_event(self, kind: str, user: str) -> None:
        if kind in self.config.templates:
            self.event(kind, user=user)

    # -- HTTP -------------------------------------------------------------------

    def serve_http(self) -> None:
        app = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                try:
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                    if self.path == "/say":
                        app.say(body["text"])
                    elif self.path == "/event":
                        app.event(body.pop("template"), **body)
                    elif self.path == "/ask":
                        app.ask(body.get("user", "quelqu'un"), body["text"])
                    elif self.path == "/act":
                        app.director.act(body["name"])
                    elif self.path == "/skip":
                        app.director.skip()
                    else:
                        raise ValueError("unknown path; use /say /event /ask /act /skip")
                    status, reply = 200, {"ok": True}
                except (KeyError, ValueError, TypeError) as error:
                    status, reply = 400, {"ok": False, "error": f"{type(error).__name__}: {error}"}
                payload = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args) -> None:
                log.debug("http: " + format, *args)

        server = ThreadingHTTPServer((self.config.http.host, self.config.http.port), Handler)
        threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
        log.info("HTTP control on http://%s:%d", self.config.http.host, self.config.http.port)
