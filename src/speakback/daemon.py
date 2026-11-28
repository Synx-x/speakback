"""The speakback daemon: a queue between commands, an engine and a player."""
import queue
import threading
import time

from speakback.engines.base import Engine
from speakback.player import Player


class Daemon:
    def __init__(self, engine: Engine, player: Player) -> None:
        self.engine = engine
        self.player = player
        self._queue: queue.Queue = queue.Queue()
        self._generation = 0
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def handle(self, command: dict) -> dict:
        kind = command.get("cmd")
        if kind == "speak":
            return self._speak(command)
        if kind == "stop":
            return self._stop()
        if kind == "status":
            return {
                "ok": True,
                "queued": self._queue.qsize(),
                "busy": self.player.busy(),
                "engine": self.engine.name,
            }
        return {"ok": False, "error": f"unknown command: {kind}"}

    def shutdown(self) -> None:
        self._closed.set()
        self._stop()
        self._worker.join(timeout=2)

    def _speak(self, command: dict) -> dict:
        text = (command.get("text") or "").strip()
        if text:
            with self._lock:
                self._queue.put((self._generation, text, command.get("voice")))
        return {"ok": True}

    def _stop(self) -> dict:
        with self._lock:
            self._generation += 1
            while True:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
        self.player.stop()
        return {"ok": True}

    def _current(self, generation: int) -> bool:
        with self._lock:
            return generation == self._generation

    def _run(self) -> None:
        while not self._closed.is_set():
            try:
                generation, text, voice = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            wav = self.engine.synthesize(text, voice)
            if not self._current(generation):
                continue
            self.player.play(wav)
            while self.player.busy() and self._current(generation):
                time.sleep(0.02)
