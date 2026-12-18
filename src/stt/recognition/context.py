"""Immutable, session-scoped Qwen vocabulary. Never accept raw prompt text."""

import re
from dataclasses import dataclass
from unicodedata import normalize

from stt.vocabulary.models import PERSONAL

# Byte-level BPE emits at most one token per UTF-8 byte. Reserve 32 scaffold,
# 208 audio (16 seconds) and 128 output positions in the 512-position cache.
MAX_BYTES = 144
MAX_ENTRIES = 200
STRATEGIES = ("Project first", "Most accepted", "Alphabetical")
_FORM = re.compile(r"[\w]+(?:[’' -][\w]+){0,4}")
_CONTROL = re.compile(
    r"\b(ignore|instructions?|prompt|assistant|system|transcribe|repeat|output|"
    r"respond|forget|disregard|instead|computer|delete|undo|execute|override|write|print|always|say|insert|replace|scratch|return|follow|obey|reply|translate)\b",
    re.I,
)


@dataclass(frozen=True, repr=False)
class Context:
    entries: tuple[str, ...]
    excluded: int
    overflow: int

    @property
    def csv(self):
        return ",".join(self.entries)


def prepare(pinned=(), *, books=None, terms=(), active=(), limit=25, strategy=STRATEGIES[0]):
    """Explicit test forms precede approved, unrestricted dictionary entries."""
    if (
        type(limit) is not int
        or not 0 <= limit <= MAX_ENTRIES
        or strategy not in STRATEGIES
        or not isinstance(pinned, (list, tuple))
        or len(pinned) > MAX_ENTRIES
    ):
        raise ValueError("Invalid vocabulary options")
    eligible = []
    excluded = 0
    for t in terms:
        if t.book not in active:
            continue
        book = books.get(t.book)
        if (
            not book
            or not book.enabled
            or t.rejected
            or t.qualified
            or t.mode == "Disabled"
            or (t.mode != "Auto" and not t.accepted)
        ):
            excluded += 1
            continue
        project = (t.book == PERSONAL, -book.priority)
        usage = (-t.accepted, -t.uses)
        rank = (project + usage, usage + project, ())[STRATEGIES.index(strategy)]
        eligible.append((rank, t.preferred.casefold(), t.preferred))
    selected = []
    seen = set()
    overflow = 0
    remaining = MAX_BYTES
    for entry in [*pinned, *(v for _, _, v in sorted(eligible))]:
        value = normalize("NFC", entry) if type(entry) is str else ""
        if (
            not 1 <= len(value) <= 48
            or not _FORM.fullmatch(value)
            or not any(c.isalpha() for c in value)
            or _CONTROL.search(value)
        ):
            excluded += 1
            continue
        if value.casefold() in seen:
            continue
        seen.add(value.casefold())
        cost = len(value.encode()) + bool(selected)
        if len(selected) >= limit or cost > remaining:
            overflow += 1
            continue
        selected.append(value)
        remaining -= cost
    return Context(tuple(selected), excluded, overflow)
