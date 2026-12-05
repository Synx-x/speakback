"""Audio playback behind a small interface."""
import subprocess
from pathlib import Path
from typing import Protocol


class Player(Protocol):
    def play(self, wav: Path, start: float = 0.0) -> None: ...

    def stop(self) -> None: ...

    def busy(self) -> bool: ...


class MpvPlayer:
    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None

    def play(self, wav: Path, start: float = 0.0) -> None:
        self.stop()
        seek = [f"--start={start:.2f}"] if start > 0 else []
        self._proc = subprocess.Popen(
            ["mpv", "--no-terminal", "--no-video", "--title=speakback", *seek, str(wav)],
            stdin=subprocess.DEVNULL,
        )

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()

    def busy(self) -> bool:
        return self._proc is not None and self._proc.poll() is None
