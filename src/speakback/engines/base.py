"""Interface every speech engine implements."""
from pathlib import Path
from typing import Protocol


class Engine(Protocol):
    name: str

    def available(self) -> tuple[bool, str]:
        """Return whether the engine can run here, and the reason if not."""

    def synthesize(self, text: str, voice: str | None, speed: float = 1.0) -> Path:
        """Render text to a WAV file and return its path."""
