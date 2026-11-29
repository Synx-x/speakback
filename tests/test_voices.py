import numpy as np
import pytest

from speakback import voices
from speakback.engines.kokoro import KokoroEngine


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "speakback").mkdir()
    return tmp_path / "speakback"


class FakeModel:
    styles = {"af_bella": 1.0, "af_heart": 2.0, "af_nicole": 4.0}

    def get_voices(self):
        return list(self.styles)

    def get_voice_style(self, name):
        return np.full((2, 1, 3), self.styles[name], dtype=np.float32)


def engine_with_fake(tmp_path):
    engine = KokoroEngine(model_dir=tmp_path, out_dir=tmp_path)
    engine._model = FakeModel()
    return engine


def test_empty_voice_resolves_to_default(config_home):
    assert voices.resolve("") is None
    assert voices.resolve(None) is None


def test_stock_name_passes_through(config_home):
    assert voices.resolve("af_bella") == "af_bella"


def test_inline_blend_is_scaled_to_sum_one(config_home):
    assert voices.resolve("af_bella:2,af_heart:1,af_nicole:1") == [
        ("af_bella", 0.5), ("af_heart", 0.25), ("af_nicole", 0.25),
    ]


def test_inline_name_without_weight_counts_as_one(config_home):
    assert voices.resolve("af_bella,af_heart") == [("af_bella", 0.5), ("af_heart", 0.5)]


def test_named_profile_from_voices_toml(config_home):
    (config_home / "voices.toml").write_text(
        "[crisp]\naf_bella = 50\naf_heart = 25\naf_nicole = 25\n", encoding="utf-8"
    )
    assert voices.resolve("crisp") == [("af_bella", 0.5), ("af_heart", 0.25), ("af_nicole", 0.25)]


@pytest.mark.parametrize("spec", ["af_bella:x", "af_bella:-1", "af_bella:0", ":0.5"])
def test_bad_inline_blend_is_refused(config_home, spec):
    with pytest.raises(voices.VoiceError):
        voices.resolve(spec)


def test_unknown_voice_is_refused(config_home, tmp_path):
    with pytest.raises(voices.VoiceError, match="af_nope"):
        engine_with_fake(tmp_path).style("af_bella:1,af_nope:1")


def test_engine_mixes_styles_by_weight(config_home, tmp_path):
    style = engine_with_fake(tmp_path).style("af_bella:0.5,af_heart:0.25,af_nicole:0.25")
    assert style.shape == (2, 1, 3)
    assert np.allclose(style, 0.5 * 1 + 0.25 * 2 + 0.25 * 4)


def test_engine_keeps_stock_name_and_default(config_home, tmp_path):
    engine = engine_with_fake(tmp_path)
    assert engine.style("af_heart") == "af_heart"
    assert engine.style(None) == "af_heart"
