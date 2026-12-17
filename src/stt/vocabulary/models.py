"""Immutable catalog records. All match fields are literal text."""

import re
import unicodedata
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from uuid import uuid4

from stt.cleanup.models import PROFILES

PERSONAL = "personal"
MODES = ("Suggest", "Auto", "Context", "Disabled")


def uid():
    return uuid4().hex


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def key(text):
    return unicodedata.normalize("NFC", text).casefold()


def check(ok):
    if not ok:
        raise ValueError("Invalid vocabulary data")


def string(x, size=160):
    check(type(x) is str and len(x) <= size and x.isprintable())


@dataclass(frozen=True, slots=True)
class Book:
    name: str = "Personal"
    id: str = field(default_factory=uid)
    priority: int = 0
    enabled: bool = True

    def validate(self):
        string(self.name, 80)
        string(self.id, 64)
        check(
            self.id
            and self.name.strip()
            and type(self.enabled) is bool
            and type(self.priority) is int
            and abs(self.priority) <= 1000
        )


@dataclass(frozen=True, slots=True)
class Term:
    preferred: str
    forms: tuple[str, ...] = ()
    book: str = PERSONAL
    id: str = field(default_factory=uid)
    mode: str = "Suggest"
    category: str = "General"
    notes: str = ""
    sensitive: bool = False
    whole: bool = True
    spacing: bool = True
    punctuation: bool = False
    before: str = ""
    after: str = ""
    nearby: str = ""
    exclude: str = ""
    radius: int = 5
    profile: str = ""
    origin: str = "Manual"
    created: str = field(default_factory=now)
    modified: str = field(default_factory=now)
    uses: int = 0
    accepted: int = 0
    rejected: int = 0
    last: str = ""

    @property
    def alternatives(self):
        return self.forms or (self.preferred,)

    @property
    def qualified(self):
        return bool(self.before or self.after or self.nearby or self.exclude or self.profile)

    def validate(self):
        for name in TEXT_FIELDS:
            string(getattr(self, name), 1024 if name == "notes" else 160)
        check(
            self.id
            and self.book
            and self.preferred.strip()
            and self.preferred == self.preferred.strip()
        )
        check(self.mode in MODES and self.profile in ("", *PROFILES))
        check(self.mode != "Context" or self.qualified)
        check(type(self.radius) is int and 1 <= self.radius <= 32)
        check(
            all(
                type(b) is bool
                for b in (self.whole, self.spacing, self.sensitive, self.punctuation)
            )
        )
        check(type(self.forms) is tuple and len(self.forms) <= 32)
        seen = set()
        for f in self.alternatives:
            string(f)
            k = unicodedata.normalize("NFC", f) if self.sensitive else key(f)
            if self.punctuation:
                check(any(c.isalnum() for c in f))
                k = re.sub(r"[,;:–— -]+", " ", k)
            elif self.spacing:
                k = re.sub(" +", " ", k)
            check(f.strip() and f == f.strip() and k not in seen)
            seen.add(k)
        for n in (self.uses, self.accepted, self.rejected):
            check(type(n) is int and 0 <= n < 2**62)
        for stamp in (self.created, self.modified, self.last or self.created):
            datetime.fromisoformat(stamp)

    def record(self):
        return {name: getattr(self, name) for name in NAMES}

    @classmethod
    def load(cls, row):
        check(
            type(row) is dict
            and type(row.get("forms")) in (tuple, list)
            and row.keys() == NAMES.keys()
        )
        t = cls(**{**row, "forms": tuple(row["forms"])})
        t.validate()
        return t


NAMES = {f.name: f.type for f in fields(Term)}
TEXT_FIELDS = [k for k, v in NAMES.items() if v is str]
