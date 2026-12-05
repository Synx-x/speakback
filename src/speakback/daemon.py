"""The speakback daemon: a queue between commands, an engine and a player."""
import logging
import queue
import threading
import time
from typing import Callable

from speakback.engines.base import Engine
from speakback.history import History
from speakback.lifecycle import Lifecycle
from speakback.player import Player
from speakback.timing import word_times

logger = logging.getLogger("speakback.daemon")


BAND_TEXT_LIMIT = 48
# Progress lines waiting at once; an older one drops so speech never falls far behind.
PROGRESS_LIMIT = 2
# How often the herdr badge is refreshed while a clip plays or sits paused.
BADGE_SECONDS = 0.5
# The most clips one history reply carries, newest kept.
HISTORY_REPLY = 200


def _band_text(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= BAND_TEXT_LIMIT else text[: BAND_TEXT_LIMIT - 1] + "…"


LEVEL_STEP = 0.05


def _levels(wav) -> list[float] | None:
    """Return the loudness of each 50 ms slice of a 16-bit WAV, scaled so the loudest is 1."""
    import array
    import math
    import sys
    import wave

    try:
        with wave.open(str(wav)) as handle:
            if handle.getsampwidth() != 2:
                raise wave.Error("not 16-bit PCM")
            channels = handle.getnchannels()
            step = max(1, int(handle.getframerate() * LEVEL_STEP)) * channels
            samples = array.array("h", handle.readframes(handle.getnframes()))
        if sys.byteorder == "big":
            samples.byteswap()
    except Exception:
        # F5 writes 32-bit float WAVs, which the wave module cannot open: read those with soundfile.
        try:
            import soundfile

            data, rate = soundfile.read(str(wav), dtype="float32", always_2d=True)
        except Exception:
            return None
        channels = data.shape[1]
        step = max(1, int(rate * LEVEL_STEP)) * channels
        samples = data.reshape(-1).tolist()
    rms = []
    for start in range(0, len(samples), step):
        chunk = samples[start:start + step]
        rms.append(math.sqrt(sum(s * s for s in chunk) / len(chunk)) if chunk else 0.0)
    peak = max(rms, default=0.0)
    return [round(v / peak, 2) if peak else 0.0 for v in rms]


WAVE_POINTS = 16


def _sketch(levels: list[float] | None, points: int = WAVE_POINTS) -> list[float]:
    """A clip's loudness in `points` values, each the mean of its share, for the timeline's mini wave."""
    if not levels:
        return []
    out = []
    for i in range(points):
        part = levels[i * len(levels) // points:max(i * len(levels) // points + 1, (i + 1) * len(levels) // points)]
        out.append(round(sum(part) / len(part), 2) if part else 0.0)
    return out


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
        history: History | None = None,
        badges=None,
    ) -> None:
        self.engine = engine
        self.fallback = fallback
        self.resolve = resolve
        self.player = player
        # With a history, each clip is kept for replay; without one, it is deleted once played.
        self.history = history
        self.lifecycle = lifecycle or Lifecycle()
        self._queue: queue.Queue = queue.Queue()
        self._generation = 0
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._speaking: dict | None = None
        self._generating = False
        self._last: dict | None = None
        # A paused clip, and what was waiting behind it, until resume plays them again.
        self._paused: dict | None = None
        # The engine and voice that made the last audio; read by the worker thread alone.
        self._made_by: dict | None = None
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()
        if history is not None:
            threading.Thread(target=self._backfill_waves, daemon=True).start()
        # herdr badges: which pane's chat is speaking, reported twice a second while it plays.
        self.badges = badges
        if badges is not None:
            threading.Thread(target=self._report_badges, daemon=True).start()

    def _report_badges(self) -> None:
        while not self._closed.wait(BADGE_SECONDS):
            with self._lock:
                speaking = dict(self._speaking) if self._speaking else None
                paused = dict(self._paused) if self._paused else None
            if speaking:
                speaking["elapsed"] = round(speaking["start"] + time.monotonic() - speaking["started"], 1)
            try:
                self.badges.report(speaking, paused)
            except Exception:
                logger.exception("herdr badge failed")

    def _backfill_waves(self) -> None:
        """Sketch the clips kept without a mini wave, so older timeline rows draw one too."""
        for clip_id in self.history.missing_wave():
            wave = _sketch(_levels(self.history.path(clip_id)))
            if wave:
                self.history.set_wave(clip_id, wave)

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
        if kind == "play":
            return self._play(str(command.get("id", "")), bool(command.get("follow")), float(command.get("at") or 0))
        if kind == "pause":
            return self._pause()
        if kind == "resume":
            return self._resume()
        if kind == "history":
            if self.history is None:
                return {"ok": True, "clips": []}
            session = command.get("session")
            return {"ok": True, "clips": self.history.clips(str(session) if session else None, HISTORY_REPLY)}
        if kind == "forget":
            removed = self.history.remove(str(command.get("id", ""))) if self.history else False
            return {"ok": removed} if removed else {"ok": False, "error": "no such clip"}
        if kind == "regen":
            return self._regen(command)
        if kind == "keep":
            return self._keep(command)
        if kind == "status":
            with self._lock:
                speaking = dict(self._speaking) if self._speaking else None
                last = dict(self._last) if self._last else None
                paused = {k: v for k, v in self._paused.items() if k != "rest"} if self._paused else None
                generating = self._generating
            if speaking:
                speaking["elapsed"] = round(speaking.pop("start") + time.monotonic() - speaking.pop("started"), 1)
            return {
                "ok": True,
                "queued": self._queue.qsize(),
                "busy": self.player.busy(),
                "generating": generating,
                "engine": self.engine.name,
                "speaking": speaking,
                "last": last,
                "paused": paused,
            }
        return {"ok": False, "error": f"unknown command: {kind}"}

    def shutdown(self) -> None:
        self._closed.set()
        self._stop()
        self._worker.join(timeout=2)

    def _speak(self, command: dict) -> dict:
        text = (command.get("text") or "").strip()
        if text:
            kind = command.get("kind") if command.get("kind") in ("progress", "question") else "summary"
            with self._lock:
                if kind == "progress":
                    self._drop_old_progress()
                self._queue.put({
                    "gen": self._generation,
                    "text": text,
                    "voice": command.get("voice"),
                    "engine": command.get("engine"),
                    "speed": float(command.get("speed") or 1.0),
                    "kind": kind,
                    "session": command.get("session") or "",
                    "turn": command.get("turn") or "",
                    "prompt": command.get("prompt") or "",
                })
        return {"ok": True}

    def _keep(self, command: dict) -> dict:
        """File text in the history without speaking it, as a pending entry made when it first plays."""
        text = (command.get("text") or "").strip()
        if self.history is None:
            return {"ok": False, "error": "no history kept"}
        if not text:
            return {"ok": False, "error": "nothing to keep"}
        entry = self.history.add_text({**command, "kind": command.get("kind") or "reply", "text": text})
        return {"ok": True, "id": entry["id"]}

    def _replay_item(self, clip_id: str, start: float = 0.0) -> dict:
        return {"gen": self._generation, "clip": clip_id, "start": max(0.0, start), "kind": "replay"}

    def _play(self, clip_id: str, follow: bool, at: float) -> dict:
        """Play one kept clip from `at` seconds, and with `follow` every later clip of its session.

        Whole replies and the clips spoken live are two tracks: follow stays on the track it starts on.
        """
        first = self.history.get(clip_id) if self.history else None
        if first is None:
            return {"ok": False, "error": "no such clip"}
        self._stop()
        whole = first["kind"] == "reply"
        later = self.history.after(clip_id) if follow else []
        rest = [c["id"] for c in later if (c["kind"] == "reply") == whole]
        with self._lock:
            self._queue.put(self._replay_item(clip_id, at))
            for later in rest:
                self._queue.put(self._replay_item(later))
        return {"ok": True, "queued": 1 + len(rest)}

    def _pause(self) -> dict:
        """Stop where the current clip is and keep the queue behind it for resume."""
        with self._lock:
            speaking = dict(self._speaking) if self._speaking else None
            with self._queue.mutex:
                rest = list(self._queue.queue)
        if speaking is None or not speaking.get("id"):
            return {"ok": False, "error": "nothing to pause"}
        at = round(speaking["start"] + time.monotonic() - speaking["started"], 1)
        self._stop()
        with self._lock:
            self._paused = {"id": speaking["id"], "at": at, "text": speaking["text"], "session": speaking.get("session", ""), "rest": rest}
        return {"ok": True, "at": at}

    def _resume(self) -> dict:
        with self._lock:
            paused, self._paused = self._paused, None
            if paused is None:
                return {"ok": False, "error": "nothing paused"}
            self._queue.put(self._replay_item(paused["id"], paused["at"]))
            for item in paused["rest"]:
                self._queue.put({**item, "gen": self._generation})
        return {"ok": True}

    def _regen(self, command: dict) -> dict:
        """Make a kept clip again with the voice, engine and speed given, then play it."""
        clip_id = str(command.get("id", ""))
        entry = self.history.get(clip_id) if self.history else None
        if entry is None:
            return {"ok": False, "error": "no such clip"}
        self._stop()
        with self._lock:
            self._queue.put({
                "gen": self._generation,
                "text": entry["text"],
                "voice": command.get("voice"),
                "engine": command.get("engine"),
                "speed": float(command.get("speed") or 1.0),
                "kind": entry["kind"],
                "replace": clip_id,
            })
        return {"ok": True}

    def _drop_old_progress(self) -> None:
        """Keep room for one more progress line by dropping the oldest waiting one."""
        with self._queue.mutex:
            items = self._queue.queue
            progress = [item for item in items if item.get("kind") == "progress"]
            for item in progress[: max(0, len(progress) - PROGRESS_LIMIT + 1)]:
                items.remove(item)
                self._queue.unfinished_tasks -= 1

    def _stop(self) -> dict:
        with self._lock:
            self._generation += 1
            self._paused = None
            # Status stops showing the clip at once, not when the worker next looks.
            if self._speaking is not None:
                self._last = {"text": self._speaking["text"], "at": time.time()}
                self._speaking = None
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
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                self._play_item(item)
            except Exception:
                logger.exception("one request failed")

    def _clip_for(self, item: dict):
        """The WAV an item plays and its history id: a kept clip, or new audio from the engine."""
        if "clip" in item:
            entry = self.history.get(item["clip"]) if self.history else None
            if entry is None:
                return None, None
            if not entry.get("pending"):
                return self.history.path(entry["id"]), entry
            # A pending entry gets its audio now, with the settings it was filed with.
            want = entry.get("want") or {}
            item = {**item, "text": entry["text"], "voice": want.get("voice"), "engine": want.get("engine"),
                    "speed": float(want.get("speed") or 1.0), "replace": entry["id"]}
        with self._lock:
            self._generating = True
        try:
            wav = self._synthesize(item["text"], item["voice"], item["engine"], item["speed"])
        finally:
            with self._lock:
                self._generating = False
        # A pending entry keeps its audio even when a stop came during synthesis: it is made once.
        stale = not self._current(item["gen"]) and not ("clip" in item and item.get("replace"))
        if wav is None or self.history is None or stale:
            return wav, None
        meta = {**item, **(self._made_by or {}), "duration": _duration(wav), "wave": _sketch(_levels(wav))}
        if item.get("replace"):
            entry = self.history.replace(item["replace"], wav, meta)
            if entry is None:
                wav.unlink(missing_ok=True)
                return None, None
            return self.history.path(entry["id"]), entry
        entry = self.history.add(wav, meta)
        return self.history.path(entry["id"]), entry

    def _play_item(self, item: dict) -> None:
        generation = item["gen"]
        wav, entry = self._clip_for(item)
        if wav is None:
            return
        if entry is not None:
            wav = self.history.path(entry["id"])
        text = entry["text"] if entry else item.get("text", "")
        shown = _band_text(text)
        full = " ".join(text.split())
        start = float(item.get("start") or 0.0)
        try:
            if not self._current(generation):
                return
            duration, levels = _duration(wav), _levels(wav)
            if duration and start >= duration:
                start = 0.0
            with self._lock:
                self._speaking = {
                    "text": shown,
                    "started": time.monotonic(),
                    "start": start,
                    "duration": duration,
                    "levels": levels,
                    "id": entry["id"] if entry else None,
                    "kind": entry["kind"] if entry else item.get("kind", "summary"),
                    "session": entry["session"] if entry else item.get("session", ""),
                    # Each word with its estimated start and end, for the pane's live follow.
                    "words": word_times(full, duration, levels),
                }
            self.player.play(wav, start=start)
            while self.player.busy() and self._current(generation):
                time.sleep(0.02)
        except Exception:
            logger.exception("playback failed for one request")
        finally:
            with self._lock:
                if self._speaking is not None:
                    self._last = {"text": shown, "at": time.time()}
                self._speaking = None
            if entry is None:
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
        self._made_by = None
        for engine in engines:
            used = voice if engine is chosen else None
            try:
                wav = engine.synthesize(text, used, speed=speed)
            except Exception:
                logger.exception("engine %s failed for one request", engine.name)
                continue
            # What made the audio, which differs from the request when an engine fell back.
            self._made_by = {"engine": engine.name, "voice": used or "default", "fallback": engine is not chosen}
            return wav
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
