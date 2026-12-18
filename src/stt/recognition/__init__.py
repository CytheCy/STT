"""Worker-only API. Times are seconds from session start."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .models import Model


@dataclass(frozen=True)
class Result:
    text: str
    start: float
    end: float
    final: bool
    session: str = ""
    segment: int = 0
    words: tuple[tuple[str, float], ...] = ()
    segments: tuple[tuple[str, float, float], ...] = ()


class RecognitionError(Exception):
    """Provider initialization or inference failed."""


class Provider(Protocol):
    key: str
    model: "Model"

    @property
    def runtime_version(self) -> str: ...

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
