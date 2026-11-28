import wave
from pathlib import Path

import pytest

from speakback.engines.kokoro import KokoroEngine

EXISTING_MODELS = Path.home() / ".local/share/voice-clone/models"


def test_engine_is_unavailable_when_model_files_are_missing(tmp_path):
    ok, reason = KokoroEngine(model_dir=tmp_path).available()
    assert ok is False
    assert "kokoro-v0_19.onnx" in reason


@pytest.mark.slow
def test_kokoro_synthesizes_wav_on_cpu(tmp_path):
    engine = KokoroEngine(model_dir=EXISTING_MODELS, out_dir=tmp_path)
    assert engine.available()[0] is True
    wav_path = engine.synthesize("This is a short speech test.", None)
    with wave.open(str(wav_path)) as wav:
        assert wav.getnframes() / wav.getframerate() > 0.5
