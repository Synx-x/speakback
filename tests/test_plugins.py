import logging

import pytest

from speakback import plugins
from speakback.engines.kokoro import KokoroEngine


class DummyEngine:
    name = "dummy"

    def __init__(self, ok=True):
        self.ok = ok

    def available(self):
        return (True, "") if self.ok else (False, "no gpu")

    def synthesize(self, text, voice):
        raise NotImplementedError


class FakeEntryPoint:
    def __init__(self, name, loader):
        self.name = name
        self._loader = loader

    def load(self):
        return self._loader()


def patch_entry_points(monkeypatch, groups):
    def fake(group):
        return groups.get(group, [])

    monkeypatch.setattr(plugins, "entry_points", fake)


def test_discover_engines_includes_kokoro_and_plugins(monkeypatch):
    patch_entry_points(monkeypatch, {
        "speakback.engines": [FakeEntryPoint("dummy", lambda: DummyEngine)],
    })
    engines = plugins.discover_engines()
    assert isinstance(engines["kokoro"], KokoroEngine)
    assert isinstance(engines["dummy"], DummyEngine)


def test_broken_plugin_is_skipped_with_a_warning(monkeypatch, caplog):
    def boom():
        raise ImportError("missing torch")

    patch_entry_points(monkeypatch, {
        "speakback.engines": [FakeEntryPoint("broken", boom)],
    })
    with caplog.at_level(logging.WARNING):
        engines = plugins.discover_engines()
    assert "broken" not in engines
    assert "kokoro" in engines
    assert "missing torch" in caplog.text


def test_select_engine_falls_back_to_kokoro_when_unavailable(monkeypatch):
    patch_entry_points(monkeypatch, {
        "speakback.engines": [FakeEntryPoint("dummy", lambda: lambda: DummyEngine(ok=False))],
    })
    assert isinstance(plugins.select_engine("dummy"), KokoroEngine)


def test_select_engine_uses_available_plugin(monkeypatch):
    patch_entry_points(monkeypatch, {
        "speakback.engines": [FakeEntryPoint("dummy", lambda: DummyEngine)],
    })
    assert isinstance(plugins.select_engine("dummy"), DummyEngine)


def test_select_engine_with_unknown_name_falls_back(monkeypatch):
    patch_entry_points(monkeypatch, {})
    assert isinstance(plugins.select_engine("nope"), KokoroEngine)


def test_discover_voices_merges_packs(monkeypatch):
    patch_entry_points(monkeypatch, {
        "speakback.voices": [FakeEntryPoint("pack", lambda: lambda: {"kokoro": ["am_adam"]})],
    })
    assert plugins.discover_voices() == {"kokoro": ["am_adam"]}
