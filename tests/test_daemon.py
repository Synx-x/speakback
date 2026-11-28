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

    lifecycle = Lifecycle(lambda: [], grace=0)
    instance = Daemon(fake_engine, fake_player, lifecycle=lifecycle)
    try:
        instance.handle({"cmd": "session", "event": "start", "id": "a"})
        assert lifecycle.should_exit() is False
        instance.handle({"cmd": "session", "event": "end", "id": "a"})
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

    def flaky(text, voice):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("engine blew up")
        return real(text, voice)

    fake_engine.synthesize = flaky
    daemon.handle({"cmd": "speak", "text": "First.", "voice": None})
    daemon.handle({"cmd": "speak", "text": "Second.", "voice": None})
    fake_player.wait_played(1)
