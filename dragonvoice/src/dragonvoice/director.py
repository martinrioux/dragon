"""The show runner: a queue of things to say/do, rendered ahead of time and performed in sync."""

from __future__ import annotations

import logging
import queue
import subprocess
import threading
import time
from dataclasses import dataclass

from .config import Config
from .motion import GESTURES, MOODS, Performer
from .text import Act, Speech, parse
from .tts import Clip, Voice

log = logging.getLogger(__name__)

MAX_QUEUED = 40          # beyond this, new requests are dropped (chat floods)
PAUSE_BETWEEN_S = 0.12   # breathing room between sentences


@dataclass
class _Ready:
    item: Speech | Act
    clip: Clip | None
    generation: int = 0   # items from before the last skip() are thrown away


class Director:
    def __init__(self, config: Config, rig, voice: Voice):
        self.config = config
        self.rig = rig
        self.voice = voice
        self.performer = Performer(config.motion, config.voice.jaw_lead_ms / 1000)
        self.performer.on_smoke = rig.smoke
        self.pending: queue.Queue[tuple[int, Speech | Act]] = queue.Queue()
        self.ready: queue.Queue[_Ready] = queue.Queue(maxsize=4)
        self.outstanding = 0
        self.idle = threading.Condition()
        self.running = True
        self.base_mood = "neutral"     # mood for text without a mood tag (set from the controller)
        self.skip_requested = False
        self.generation = 0
        self.last_activity = time.monotonic()
        self.threads = [
            threading.Thread(target=self._render_loop, name="render", daemon=True),
            threading.Thread(target=self._show_loop, name="show", daemon=True),
        ]
        for thread in self.threads:
            thread.start()

    # -- public API ------------------------------------------------------------

    def say(self, text: str, mood: str | None = None) -> str:
        """Queue tagged text. Returns the mood active at the end (to chain streamed sentences)."""
        items, mood = parse(text, mood or self.base_mood)
        for item in items:
            self._enqueue(item)
        return mood

    def act(self, name: str, mood: str | None = None) -> None:
        if name not in GESTURES:
            raise ValueError(f"unknown gesture {name!r}; known: {', '.join(sorted(GESTURES))}")
        self._enqueue(Act(name, mood or self.base_mood))

    def set_mood(self, mood: str) -> None:
        """Change the mood now, and for everything said from now on without a mood tag."""
        if mood not in MOODS:
            raise ValueError(f"unknown mood {mood!r}; known: {', '.join(MOODS)}")
        self.base_mood = mood
        self.performer.mood = mood
        self.rig.set_mood(mood)

    def skip(self) -> None:
        """Stop talking now and forget everything queued."""
        self.generation += 1   # anything still being rendered is dropped when it comes out
        for source in (self.pending, self.ready):
            while True:
                try:
                    item = source.get_nowait()
                except queue.Empty:
                    break
                if isinstance(item, _Ready) and item.clip:
                    item.clip.cleanup()
                self._done()
        self.skip_requested = True

    def wait_idle(self) -> None:
        with self.idle:
            self.idle.wait_for(lambda: self.outstanding == 0)

    def stop(self) -> None:
        self.running = False
        self.threads[1].join(timeout=2)
        # No final frame on purpose: once the stream stops, the firmware eases to its rest pose by itself.

    # -- internals -------------------------------------------------------------

    def _enqueue(self, item: Speech | Act) -> None:
        with self.idle:
            if self.outstanding >= MAX_QUEUED:
                log.warning("queue full, dropping: %s", item)
                return
            self.outstanding += 1
        self.pending.put((self.generation, item))

    def _done(self) -> None:
        with self.idle:
            self.outstanding -= 1
            self.idle.notify_all()

    def _render_loop(self) -> None:
        """Synthesize audio ahead of the performance so sentences follow each other without gaps."""
        while self.running:
            try:
                generation, item = self.pending.get(timeout=0.2)
            except queue.Empty:
                continue
            if generation != self.generation:
                self._done()
                continue
            try:
                if isinstance(item, Speech):
                    clip = self.voice.synth(item.text)
                else:
                    sound = self.config.sounds.get(item.name, "")
                    if sound.startswith("say:"):
                        clip = self.voice.synth(sound[4:])
                    else:
                        clip = self.voice.sound(sound) if sound else None
            except Exception:
                log.exception("could not render %s", item)
                self._done()
                continue
            if generation != self.generation:  # skipped while rendering
                if clip:
                    clip.cleanup()
                self._done()
                continue
            self.ready.put(_Ready(item, clip, generation))

    def _begin(self, ready: _Ready, now: float) -> tuple[float, subprocess.Popen | None]:
        item = ready.item
        if isinstance(item, Speech):
            log.info("say [%s] %s", item.mood, item.text)
            duration = self.performer.begin(ready.clip, item.mood, item.gestures, item.excited)
        else:
            log.info("act [%s]", item.name)
            duration = self.performer.begin(ready.clip, item.mood, [(0.0, item.name)])
        self.rig.set_mood(item.mood)
        player = None
        if ready.clip:
            try:
                player = subprocess.Popen([*self.config.voice.player, str(ready.clip.path)])
            except OSError as error:
                log.error("cannot start audio player %s: %s", self.config.voice.player, error)
        return duration, player

    def _show_loop(self) -> None:
        period = 1.0 / self.config.rig.fps
        latency = self.config.voice.audio_latency_ms / 1000
        current: _Ready | None = None
        held: _Ready | None = None      # item waiting for the dragon to wake up
        player: subprocess.Popen | None = None
        started = duration = 0.0
        next_tick = previous = time.monotonic()

        while self.running:
            now = time.monotonic()
            if current is None:
                upcoming = held
                held = None
                if upcoming is None:
                    try:
                        upcoming = self.ready.get_nowait()
                    except queue.Empty:
                        pass
                    if upcoming is not None and upcoming.generation != self.generation:
                        if upcoming.clip:
                            upcoming.clip.cleanup()
                        self._done()
                        upcoming = None
                if upcoming is not None:
                    is_wake_or_sleep = isinstance(upcoming.item, Act) and upcoming.item.name in ("wake", "sleep")
                    if self.performer.asleep and not is_wake_or_sleep:
                        held = upcoming
                        upcoming = _Ready(Act("wake", upcoming.item.mood), None, upcoming.generation)
                        with self.idle:
                            self.outstanding += 1
                    current = upcoming
                    duration, player = self._begin(current, now)
                    started = now
                elif (
                    self.config.motion.sleep_after_s
                    and not self.performer.asleep
                    and now - self.last_activity > self.config.motion.sleep_after_s
                ):
                    log.info("nothing to say for a while, going to sleep")
                    self.performer.asleep = True

            t = None
            if current is not None:
                elapsed = now - started
                # the performance clock runs `latency` behind, to match when the sound is actually heard
                t = elapsed - (latency if current.clip else 0.0)
                finished = t >= duration + PAUSE_BETWEEN_S and (player is None or player.poll() is not None)
                if finished or elapsed > duration + 5.0 or self.skip_requested:
                    if player and player.poll() is None:
                        player.kill()
                    self.performer.end()
                    if current.clip:
                        current.clip.cleanup()
                    current, player, t = None, None, None
                    self.last_activity = now
                    self._done()
            if self.skip_requested:
                if held is not None:  # the sentence that was waiting for the dragon to wake up
                    if held.clip:
                        held.clip.cleanup()
                    held = None
                    self._done()
                self.skip_requested = False

            try:
                self.rig.send(self.performer.tick(now, now - previous, t))
            except Exception:
                log.exception("failed to send a frame")
            previous = now
            next_tick += period
            delay = next_tick - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.monotonic()  # we fell behind; do not try to catch up

        if player and player.poll() is None:
            player.kill()
