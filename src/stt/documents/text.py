"""Keep Markdown literal, including trailing spaces, BOM and line endings."""

import re
from dataclasses import dataclass
from pathlib import Path

from .storage import atomic


@dataclass
class Text:
    content: str = ""
    bom: bool = False
    endings: tuple = ()

    @classmethod
    def read(cls, path):
        raw = Path(path).read_bytes().decode("utf-8")
        return cls.parse(raw)

    @classmethod
    def parse(cls, raw):
        endings = tuple(re.findall(r"\r\n?|[\n\u2029]", raw))
        return cls(
            raw.removeprefix("\ufeff")
            .replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\u2029", "\n"),
            raw.startswith("\ufeff"),
            endings,
        )

    def render(self, content):
        endings = iter(self.endings)
        default = self.endings[0] if self.endings else "\n"
        return ("\ufeff" if self.bom else "") + re.sub(
            "\n", lambda m: next(endings, default), content
        )

    def save(self, path, content):
        with atomic(path) as f:
            f.write(self.render(content).encode("utf-8"))
