"""Kokoro speech engine on CPU."""
import os
import tempfile
import threading
import uuid
from pathlib import Path

from speakback import voices
from speakback.models import MODEL_FILES, default_model_dir

DEFAULT_VOICE = "af_heart"


class KokoroEngine:
    name = "kokoro"

    def __init__(self, model_dir: Path | None = None, out_dir: Path | None = None):
        self.model_dir = Path(model_dir) if model_dir else default_model_dir()
        runtime = os.environ.get("XDG_RUNTIME_DIR", tempfile.gettempdir())
        self.out_dir = Path(out_dir) if out_dir else Path(runtime) / "speakback-audio"
        self._model = None
        self._lock = threading.Lock()

    def available(self) -> tuple[bool, str]:
        missing = [n for n in MODEL_FILES if not (self.model_dir / n).is_file()]
        if missing:
            return False, f"missing model files in {self.model_dir}: {', '.join(missing)}"
        return True, ""

    def _load(self):
        with self._lock:
            if self._model is None:
                import onnxruntime
                from kokoro_onnx import Kokoro

                session = onnxruntime.InferenceSession(
                    str(self.model_dir / "kokoro-v0_19.onnx"),
                    providers=["CPUExecutionProvider"],
                )
                self._model = Kokoro.from_session(
                    session, str(self.model_dir / "voices.bin")
                )
            return self._model

    def style(self, voice: str | None):
        """Turn a voice setting into a stock name or a weighted mix of voice styles."""
        resolved = voices.resolve(voice) or DEFAULT_VOICE
        model = self._load()
        voices.check_names(resolved, model.get_voices())
        if isinstance(resolved, str):
            return resolved
        return sum(weight * model.get_voice_style(name) for name, weight in resolved)

    def synthesize(self, text: str, voice: str | None, speed: float = 1.0) -> Path:
        import soundfile

        model = self._load()
        audio, rate = model.create(text, voice=self.style(voice), speed=speed, lang="en-us")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{uuid.uuid4().hex}.wav"
        soundfile.write(str(path), audio, rate)
        return path
