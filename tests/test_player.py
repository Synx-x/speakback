import os
import stat
import time

import pytest

from speakback.player import MpvPlayer


@pytest.fixture
def fake_mpv(tmp_path, monkeypatch):
    script = tmp_path / "mpv"
    script.write_text("#!/bin/sh\nexec sleep 30\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")


def wait_until(check, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.02)
    return check()


def test_play_marks_player_busy_and_stop_silences_it(fake_mpv, tmp_path):
    player = MpvPlayer()
    player.play(tmp_path / "x.wav")
    assert wait_until(player.busy)
    player.stop()
    assert not player.busy()


def test_stop_without_playback_is_harmless():
    player = MpvPlayer()
    player.stop()
    assert not player.busy()
