"""Worker-only API. Times are seconds from session start."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Result:
    text: str
    start: float
    end: float
    final: bool
    session: str = ""
    segment: int = 0
    words: tuple[tuple[str, float], ...] = ()


class RecognitionError(Exception):
    """Provider initialization or inference failed."""


class Provider(Protocol):
    def capabilities(self) -> frozenset[str]: ...
    async def load(self, model: Path) -> None: ...
    async def unload(self) -> None: ...
    def submit(
        self, audio: bytes, start_frame: int, session: str = "", segment: int = 0
    ) -> AsyncIterator[Result]:
        """Owned immutable 16 kHz mono little-endian normalized float32."""
        ...

    async def cancel(self) -> None: ...


class TextProcessor(Protocol):
    def process(self, result: Result) -> str: ...
