"""The clips the daemon has spoken, kept on disk so a session can replay them.

Each clip is one WAV file with an entry in `index.json`: the session and the
response (turn) it belongs to, the prompt that started that response, its kind,
its text and its length. A pending entry holds text alone, such as a whole reply,
and gets its WAV the first time it plays. The oldest clips go once the history
holds `LIMIT`.
"""
import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path

LIMIT = 300
PROMPT_LIMIT = 60


def default_dir() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "speakback" / "history"


def preview(text: str, limit: int = PROMPT_LIMIT) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class History:
    def __init__(self, folder: Path | None = None, limit: int = LIMIT) -> None:
        self.folder = folder or default_dir()
        self.limit = limit
        self._lock = threading.Lock()
        self._clips: list[dict] = self._load()

    def _index(self) -> Path:
        return self.folder / "index.json"

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self._index().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        clips = data.get("clips", []) if isinstance(data, dict) else []
        return [
            c for c in clips
            if isinstance(c, dict) and (c.get("pending") or (self.folder / f"{c.get('id')}.wav").exists())
        ]

    def _save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self._index().with_suffix(".tmp")
        tmp.write_text(json.dumps({"clips": self._clips}), encoding="utf-8")
        tmp.replace(self._index())

    def path(self, clip_id: str) -> Path:
        return self.folder / f"{clip_id}.wav"

    def _keep(self, wav: Path, clip_id: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        target = self.path(clip_id)
        shutil.move(str(wav), target)
        return target

    def _entry(self, meta: dict) -> dict:
        return {
            "id": uuid.uuid4().hex[:12],
            "session": str(meta.get("session") or ""),
            "turn": str(meta.get("turn") or ""),
            "prompt": preview(meta.get("prompt") or ""),
            "kind": meta.get("kind") or "summary",
            "text": " ".join(str(meta.get("text") or "").split()),
            "voice": meta.get("voice") or "",
            "engine": meta.get("engine") or "",
            "fallback": bool(meta.get("fallback")),
            "duration": meta.get("duration"),
            "wave": list(meta.get("wave") or []),
            "at": time.time(),
        }

    def _append(self, entry: dict) -> dict:
        with self._lock:
            self._clips.append(entry)
            dropped = self._clips[: max(0, len(self._clips) - self.limit)]
            self._clips = self._clips[len(dropped):]
            self._save()
        for old in dropped:
            self.path(old["id"]).unlink(missing_ok=True)
        return dict(entry)

    def add(self, wav: Path, meta: dict) -> dict:
        """Move `wav` into the history and record it. Returns the new entry."""
        entry = self._entry(meta)
        self._keep(wav, entry["id"])
        return self._append(entry)

    def add_text(self, meta: dict) -> dict:
        """Record a pending entry: text with no WAV yet, made when it first plays.

        `want` keeps the voice, engine and speed the audio is made with.
        """
        entry = {**self._entry(meta), "pending": True, "voice": "", "engine": ""}
        entry["want"] = {
            "voice": meta.get("voice") or None,
            "engine": meta.get("engine") or None,
            "speed": float(meta.get("speed") or 1.0),
        }
        return self._append(entry)

    def replace(self, clip_id: str, wav: Path, changes: dict) -> dict | None:
        """Swap a clip's audio in place, as a redo with other settings does."""
        with self._lock:
            entry = next((c for c in self._clips if c["id"] == clip_id), None)
            if entry is None:
                return None
            self._keep(wav, clip_id)
            entry.update({k: v for k, v in changes.items() if k in ("voice", "engine", "fallback", "duration", "wave")})
            entry.pop("pending", None)
            entry["at"] = time.time()
            self._save()
            return dict(entry)

    def missing_wave(self) -> list[str]:
        """Ids of clips kept before the mini-wave sketch existed, or whose audio gave none."""
        with self._lock:
            return [c["id"] for c in self._clips if not c.get("wave") and not c.get("pending")]

    def set_wave(self, clip_id: str, wave: list[float]) -> None:
        with self._lock:
            for clip in self._clips:
                if clip["id"] == clip_id:
                    clip["wave"] = list(wave)
            self._save()

    def get(self, clip_id: str) -> dict | None:
        with self._lock:
            entry = next((c for c in self._clips if c["id"] == clip_id), None)
            return dict(entry) if entry else None

    def remove(self, clip_id: str) -> bool:
        with self._lock:
            kept = [c for c in self._clips if c["id"] != clip_id]
            if len(kept) == len(self._clips):
                return False
            self._clips = kept
            self._save()
        self.path(clip_id).unlink(missing_ok=True)
        return True

    def clips(self, session: str | None = None, limit: int | None = None) -> list[dict]:
        """Clips oldest first, of one session when `session` is given."""
        with self._lock:
            found = [dict(c) for c in self._clips if session is None or c["session"] == session]
        return found[-limit:] if limit else found

    def after(self, clip_id: str) -> list[dict]:
        """The clips of the same session that were spoken after `clip_id`, in order."""
        with self._lock:
            ids = [c["id"] for c in self._clips]
            if clip_id not in ids:
                return []
            start = ids.index(clip_id)
            session = self._clips[start]["session"]
            return [dict(c) for c in self._clips[start + 1:] if c["session"] == session]
