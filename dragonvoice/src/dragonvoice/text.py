"""Text handling: [tags], sentence splitting, and cleaning up untrusted chat text."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .config import TextConfig

MOODS = {"neutral", "happy", "angry", "sad", "curious", "sleepy"}
CO_SPEECH = {"nod", "shake", "tilt", "lookleft", "lookright", "lookup", "lookdown", "bow"}
PERFORMATIVE = {"roar", "laugh", "smoke", "sleep", "wake"}
ALL_TAGS = MOODS | CO_SPEECH | PERFORMATIVE

TAG_RE = re.compile(r"\[(\w+)\]")
SENTENCE_END_RE = re.compile(r"(?<=[.!?…])[\"»)]*\s+|\n+")
URL_RE = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)
NEGATIVE_RE = re.compile(r"^(non|no|nope|jamais|never|pas question|hors de question)\b", re.IGNORECASE)
POSITIVE_RE = re.compile(r"^(oui|ouais|yes|yeah|exactement|exactly|d'accord|bien sûr|merci|bravo|thanks)\b", re.IGNORECASE)
MIN_SENTENCE_CHARS = 25


@dataclass
class Speech:
    text: str
    mood: str = "neutral"
    gestures: list[tuple[float, str]] = field(default_factory=list)  # (position 0..1 in the sentence, name)
    excited: bool = False


@dataclass
class Act:
    """A gesture performed on its own (possibly with a sound): [roar], [laugh], a trailing [nod]..."""

    name: str
    mood: str = "neutral"


def split_sentences(text: str) -> list[str]:
    """Split into sentences, gluing very short ones to their neighbour so speech does not get choppy."""
    sentences: list[str] = []
    for part in SENTENCE_END_RE.split(text):
        part = part.strip()
        if not part:
            continue
        if sentences and len(sentences[-1]) < MIN_SENTENCE_CHARS:
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    return sentences


def _flush(buffer: str, marks: list[tuple[int, str]], mood: str, items: list) -> None:
    """Turn accumulated text + gesture marks (character offset, name) into Speech/Act items."""
    offset = 0
    remaining = list(marks)
    for sentence in split_sentences(buffer):
        start = buffer.find(sentence.split(" ")[0], offset)
        start = offset if start < 0 else start
        end = start + len(sentence)
        offset = end
        if not any(ch.isalnum() for ch in sentence):
            continue
        speech = Speech(sentence, mood, excited=sentence.rstrip().endswith("!"))
        while remaining and remaining[0][0] < end:
            position, name = remaining.pop(0)
            speech.gestures.append((max(0.0, (position - start) / max(1, len(sentence))), name))
        if not speech.gestures:
            if sentence.rstrip().endswith("?"):
                speech.gestures.append((0.7, "tilt"))
            elif NEGATIVE_RE.match(sentence):
                speech.gestures.append((0.0, "shake"))
            elif POSITIVE_RE.match(sentence):
                speech.gestures.append((0.0, "nod"))
        items.append(speech)
    # gestures written after the last word are performed once the sentence is over
    items.extend(Act(name, mood) for _, name in remaining)


def parse(text: str, mood: str = "neutral") -> tuple[list[Speech | Act], str]:
    """Split tagged text into things to perform. Returns the items and the mood left active."""
    items: list[Speech | Act] = []
    buffer = ""
    marks: list[tuple[int, str]] = []
    position = 0
    for match in TAG_RE.finditer(text):
        buffer += text[position : match.start()]
        position = match.end()
        tag = match.group(1).lower()
        if tag in CO_SPEECH:
            marks.append((len(buffer), tag))
        elif tag in MOODS or tag in PERFORMATIVE:
            _flush(buffer, marks, mood, items)
            buffer, marks = "", []
            if tag in MOODS:
                mood = tag
            else:
                items.append(Act(tag, mood))
        # unknown tags are silently dropped
    buffer += text[position:]
    _flush(buffer, marks, mood, items)
    return items, mood


def sanitize(text: str, cfg: TextConfig, allow_tags: bool = False) -> str:
    """Make text from strangers safe and pleasant to read aloud."""
    text = URL_RE.sub(cfg.link_word, text)
    if not allow_tags:
        text = text.replace("[", " ").replace("]", " ")
    kept = []
    for ch in text:
        category = unicodedata.category(ch)
        if category[0] in "LNZP" or ch in "+%€$&=":
            kept.append(ch)
        elif category[0] != "M":  # emoji, symbols, control characters
            kept.append(" ")
    text = "".join(kept).replace("@", "").replace("_", " ")
    text = re.sub(r"([!?.,;:])\1+", r"\1", text)       # "!!!!!!" -> "!"
    text = re.sub(r"(.)\1{3,}", r"\1\1\1", text)       # "looooooool" -> "loool"
    for word in cfg.blocked_words:
        text = re.sub(rf"\b{re.escape(word)}\b", cfg.blocked_replacement, text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > cfg.max_chars:
        text = text[: cfg.max_chars].rsplit(" ", 1)[0] + "…"
    return text


class SentenceStream:
    """Feed it streamed text fragments, get back complete sentences as soon as they end."""

    def __init__(self) -> None:
        self.buffer = ""

    def feed(self, fragment: str) -> list[str]:
        self.buffer += fragment
        sentences = []
        while True:
            match = None
            for candidate in SENTENCE_END_RE.finditer(self.buffer):
                if candidate.start() >= MIN_SENTENCE_CHARS:
                    match = candidate
                    break
            if not match:
                return sentences
            sentences.append(self.buffer[: match.start()].strip())
            self.buffer = self.buffer[match.end() :]

    def flush(self) -> list[str]:
        rest, self.buffer = self.buffer.strip(), ""
        return [rest] if rest else []
