import threading
import time
from pathlib import Path

import pytest

from speakback.daemon import Daemon


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.calls = []
        self.speeds = []

    def available(self):
        return True, ""

    def synthesize(self, text, voice, speed=1.0):
        self.calls.append((text, voice))
        self.speeds.append(speed)
        self.gate.wait(5)
        return Path(f"/fake/{len(self.calls)}.wav")


class FakePlayer:
    def __init__(self):
        self.played = []
        self.starts = []
        self.stopped = 0

    def play(self, wav, start=0.0):
        self.played.append(wav)
        self.starts.append(start)

    def stop(self):
        self.stopped += 1

    def busy(self):
        return False

    def wait_played(self, count, timeout=3.0):
        deadline = time.monotonic() + timeout
        while len(self.played) < count and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(self.played) >= count


@pytest.fixture(autouse=True)
def isolated_config(tmp_path_factory, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("config-home")))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path_factory.mktemp("runtime")))


@pytest.fixture
def fake_engine():
    return FakeEngine()


@pytest.fixture
def fake_player():
    return FakePlayer()


@pytest.fixture
def daemon(fake_engine, fake_player):
    instance = Daemon(fake_engine, fake_player)
    yield instance
    instance.shutdown()
