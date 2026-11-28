"""The speakback daemon: a queue between commands, an engine and a player."""
import logging
import queue
import threading
import time
from typing import Callable

from speakback.engines.base import Engine
from speakback.lifecycle import Lifecycle
from speakback.player import Player

logger = logging.getLogger("speakback.daemon")


BAND_TEXT_LIMIT = 48


def _band_text(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= BAND_TEXT_LIMIT else text[: BAND_TEXT_LIMIT - 1] + "…"


def _duration(wav) -> float | None:
    import wave

    try:
        with wave.open(str(wav)) as handle:
            return round(handle.getnframes() / handle.getframerate(), 1)
    except Exception:
        pass
    try:
        import soundfile

        return round(soundfile.info(str(wav)).duration, 1)
    except Exception:
        return None


class Daemon:
    def __init__(
        self,
        engine: Engine,
        player: Player,
        lifecycle: Lifecycle | None = None,
        fallback: Engine | None = None,
        resolve: Callable[[str], Engine] | None = None,
    ) -> None:
        self.engine = engine
        self.fallback = fallback
        self.resolve = resolve
        self.player = player
        self.lifecycle = lifecycle or Lifecycle()
        self._queue: queue.Queue = queue.Queue()
        self._generation = 0
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._speaking: dict | None = None
        self._last: dict | None = None
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def handle(self, command: dict) -> dict:
        kind = command.get("cmd")
        if kind == "speak":
            return self._speak(command)
        if kind == "stop":
            return self._stop()
        if kind == "session":
            session_id = str(command.get("id", ""))
            if command.get("event") == "start":
                self.lifecycle.session_start(session_id)
            else:
                self.lifecycle.session_end(session_id)
            return {"ok": True}
        if kind == "status":
            with self._lock:
                speaking = dict(self._speaking) if self._speaking else None
                last = dict(self._last) if self._last else None
            if speaking:
                speaking["elapsed"] = round(time.monotonic() - speaking.pop("started"), 1)
            return {
                "ok": True,
                "queued": self._queue.qsize(),
                "busy": self.player.busy(),
                "engine": self.engine.name,
                "speaking": speaking,
                "last": last,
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
                self._queue.put((
                    self._generation,
                    text,
                    command.get("voice"),
                    command.get("engine"),
                    float(command.get("speed") or 1.0),
                ))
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
                generation, text, voice, engine_name, speed = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            wav = self._synthesize(text, voice, engine_name, speed)
            if wav is None:
                continue
            shown = _band_text(text)
            try:
                if not self._current(generation):
                    continue
                with self._lock:
                    self._speaking = {"text": shown, "started": time.monotonic(), "duration": _duration(wav)}
                self.player.play(wav)
                while self.player.busy() and self._current(generation):
                    time.sleep(0.02)
            except Exception:
                logger.exception("playback failed for one request")
            finally:
                with self._lock:
                    if self._speaking is not None:
                        self._last = {"text": shown, "at": time.time()}
                    self._speaking = None
                wav.unlink(missing_ok=True)

    def _engine_for(self, name: str | None) -> Engine:
        if name and self.resolve is not None:
            try:
                return self.resolve(name)
            except Exception:
                logger.exception("could not resolve engine %s", name)
        return self.engine

    def _synthesize(self, text: str, voice: str | None, engine_name: str | None, speed: float):
        chosen = self._engine_for(engine_name)
        engines = [chosen]
        for extra in (self.fallback, self.engine):
            if extra is not None and extra not in engines:
                engines.append(extra)
        for engine in engines:
            try:
                return engine.synthesize(text, voice if engine is chosen else None, speed=speed)
            except Exception:
                logger.exception("engine %s failed for one request", engine.name)
        return None


def serve_daemon(daemon: Daemon, poll: float = 30.0) -> None:
    """Serve the socket until the lifecycle says no agent session remains."""
    from speakback import protocol

    stop = threading.Event()
    server = threading.Thread(
        target=protocol.serve_forever,
        args=(protocol.socket_path(), daemon.handle, stop),
        daemon=True,
    )
    server.start()
    try:
        while server.is_alive() and not stop.wait(poll):
            if daemon.lifecycle.should_exit():
                stop.set()
    finally:
        stop.set()
        server.join(timeout=2)
        daemon.shutdown()
