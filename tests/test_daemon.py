import time


def test_speak_plays_synthesized_audio(daemon, fake_player):
    daemon.handle({"cmd": "speak", "text": "Hello.", "voice": None})
    fake_player.wait_played(1)


def test_stop_silences_and_clears_queue(daemon, fake_engine, fake_player):
    fake_engine.gate.clear()
    for _ in range(3):
        daemon.handle({"cmd": "speak", "text": "One. Two.", "voice": None})
    daemon.handle({"cmd": "stop"})
    assert fake_player.stopped == 1
    assert daemon.handle({"cmd": "status"})["queued"] == 0


def test_stop_discards_audio_that_was_still_being_synthesized(
    daemon, fake_engine, fake_player
):
    fake_engine.gate.clear()
    daemon.handle({"cmd": "speak", "text": "Late.", "voice": None})
    daemon.handle({"cmd": "stop"})
    fake_engine.gate.set()
    time.sleep(0.3)
    assert fake_player.played == []


def test_empty_text_is_ignored(daemon, fake_player):
    reply = daemon.handle({"cmd": "speak", "text": "", "voice": None})
    assert reply["ok"] is True
    time.sleep(0.1)
    assert fake_player.played == []


def test_unknown_command_is_an_error_reply(daemon):
    reply = daemon.handle({"cmd": "dance"})
    assert reply["ok"] is False


def test_session_commands_reach_the_lifecycle(fake_engine, fake_player):
    from speakback.daemon import Daemon
    from speakback.lifecycle import Lifecycle

    pids = [1]
    lifecycle = Lifecycle(lambda: pids, grace=0)
    instance = Daemon(fake_engine, fake_player, lifecycle=lifecycle)
    try:
        instance.handle({"cmd": "session", "event": "start", "id": "a"})
        assert lifecycle.should_exit() is False
        instance.handle({"cmd": "session", "event": "end", "id": "a"})
        pids.clear()
        assert lifecycle.should_exit() is True
    finally:
        instance.shutdown()


def test_serve_daemon_exits_when_lifecycle_allows(fake_engine, fake_player, tmp_path, monkeypatch):
    import threading

    from speakback.daemon import Daemon, serve_daemon
    from speakback.lifecycle import Lifecycle

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    instance = Daemon(fake_engine, fake_player, lifecycle=Lifecycle(lambda: [], grace=0))
    thread = threading.Thread(target=serve_daemon, args=(instance,), kwargs={"poll": 0.05})
    thread.start()
    thread.join(3)
    assert not thread.is_alive()
    assert not (tmp_path / "speakback.sock").exists()


def test_worker_survives_an_engine_failure(daemon, fake_engine, fake_player):
    real = fake_engine.synthesize
    calls = {"n": 0}

    def flaky(text, voice, speed=1.0):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("engine blew up")
        return real(text, voice, speed)

    fake_engine.synthesize = flaky
    daemon.handle({"cmd": "speak", "text": "First.", "voice": None})
    daemon.handle({"cmd": "speak", "text": "Second.", "voice": None})
    fake_player.wait_played(1)


def test_played_audio_file_is_deleted(fake_player, tmp_path):
    from speakback.daemon import Daemon

    class FileEngine:
        name = "file"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            path = tmp_path / f"{len(list(tmp_path.iterdir()))}.wav"
            path.write_bytes(b"RIFF")
            return path

    instance = Daemon(FileEngine(), fake_player)
    try:
        instance.handle({"cmd": "speak", "text": "Hi.", "voice": None})
        fake_player.wait_played(1)
        deadline = time.monotonic() + 2
        while list(tmp_path.iterdir()) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert list(tmp_path.iterdir()) == []
    finally:
        instance.shutdown()


def test_failing_engine_falls_back_per_request(fake_engine, fake_player):
    from speakback.daemon import Daemon

    class DownEngine:
        name = "f5"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            raise ConnectionRefusedError("f5 server down")

    instance = Daemon(DownEngine(), fake_player, fallback=fake_engine)
    try:
        instance.handle({"cmd": "speak", "text": "Hi.", "voice": None})
        fake_player.wait_played(1)
        assert fake_engine.calls == [("Hi.", None)]
    finally:
        instance.shutdown()


def test_daemon_resolves_engine_per_request(fake_player):
    from conftest import FakeEngine
    from speakback.daemon import Daemon

    default, other = FakeEngine(), FakeEngine()
    instance = Daemon(default, fake_player, resolve=lambda name: {"other": other}.get(name, default))
    try:
        instance.handle({"cmd": "speak", "text": "Hi.", "voice": "v1", "engine": "other", "speed": 1.5})
        fake_player.wait_played(1)
        assert other.calls == [("Hi.", "v1")]
        assert other.speeds == [1.5]
        assert default.calls == []
    finally:
        instance.shutdown()


def _write_wav(path, seconds):
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))


class HoldingPlayer:
    def __init__(self):
        import threading

        self.release = threading.Event()
        self.played = []

    def play(self, wav):
        self.played.append(wav)

    def stop(self):
        self.release.set()

    def busy(self):
        return bool(self.played) and not self.release.is_set()


def test_status_reports_current_speech_progress_and_last(tmp_path):
    from speakback.daemon import Daemon

    class WavEngine:
        name = "wav"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            path = tmp_path / "a.wav"
            _write_wav(path, 2.0)
            return path

    player = HoldingPlayer()
    instance = Daemon(WavEngine(), player)
    long_text = "This reply is quite long and keeps going well past the band limit."
    try:
        instance.handle({"cmd": "speak", "text": long_text, "voice": None})
        deadline = time.monotonic() + 3
        while not instance.handle({"cmd": "status"})["speaking"] and time.monotonic() < deadline:
            time.sleep(0.02)
        speaking = instance.handle({"cmd": "status"})["speaking"]
        assert speaking["text"] == long_text[:47] + "…"
        assert speaking["duration"] == 2.0
        assert 0 <= speaking["elapsed"] < 2.0
        player.release.set()
        deadline = time.monotonic() + 3
        while instance.handle({"cmd": "status"})["speaking"] and time.monotonic() < deadline:
            time.sleep(0.02)
        status = instance.handle({"cmd": "status"})
        assert status["speaking"] is None
        assert status["last"]["text"] == long_text[:47] + "…"
        assert status["last"]["at"] > 0
    finally:
        instance.shutdown()
