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
        self.starts = []

    def play(self, wav, start=0.0):
        self.played.append(wav)
        self.starts.append(start)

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


def _write_tone(path, loud_seconds, quiet_seconds):
    import math
    import struct
    import wave

    rate = 8000
    frames = [int(20000 * math.sin(i / 3)) for i in range(int(rate * loud_seconds))]
    frames += [0] * int(rate * quiet_seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(struct.pack(f"<{len(frames)}h", *frames))


def test_levels_give_one_loudness_value_per_50_ms(tmp_path):
    from speakback.daemon import LEVEL_STEP, _levels

    path = tmp_path / "tone.wav"
    _write_tone(path, 0.5, 0.5)
    levels = _levels(path)
    assert LEVEL_STEP == 0.05
    assert len(levels) == 20
    assert max(levels) == 1.0
    assert all(v > 0.9 for v in levels[:10])
    assert all(v == 0.0 for v in levels[10:])


def test_levels_of_silence_or_a_bad_file(tmp_path):
    from speakback.daemon import _levels

    silent = tmp_path / "silent.wav"
    _write_wav(silent, 0.2)
    assert _levels(silent) == [0.0, 0.0, 0.0, 0.0]
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"not a wav")
    assert _levels(broken) is None


def test_status_carries_levels_while_speaking_and_generating_before(tmp_path):
    import threading

    from speakback.daemon import Daemon

    gate = threading.Event()

    class ToneEngine:
        name = "tone"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            gate.wait(3)
            path = tmp_path / "t.wav"
            _write_tone(path, 0.1, 0.1)
            return path

    player = HoldingPlayer()
    instance = Daemon(ToneEngine(), player)
    try:
        instance.handle({"cmd": "speak", "text": "Tone.", "voice": None})
        deadline = time.monotonic() + 3
        while not instance.handle({"cmd": "status"})["generating"] and time.monotonic() < deadline:
            time.sleep(0.02)
        assert instance.handle({"cmd": "status"})["generating"] is True
        gate.set()
        while not instance.handle({"cmd": "status"})["speaking"] and time.monotonic() < deadline:
            time.sleep(0.02)
        status = instance.handle({"cmd": "status"})
        assert status["generating"] is False
        assert status["speaking"]["levels"] == [1.0, 1.0, 0.0, 0.0]
        player.release.set()
    finally:
        gate.set()
        instance.shutdown()


def test_progress_lines_are_capped_and_never_drop_a_summary(daemon, fake_engine):
    fake_engine.gate.clear()
    daemon.handle({"cmd": "speak", "text": "first", "voice": None})
    deadline = time.monotonic() + 2
    while not fake_engine.calls and time.monotonic() < deadline:
        time.sleep(0.01)
    for n in range(4):
        daemon.handle({"cmd": "speak", "text": f"p{n}", "voice": None, "kind": "progress"})
    daemon.handle({"cmd": "speak", "text": "summary", "voice": None})
    queued = [item["text"] for item in list(daemon._queue.queue)]
    assert queued == ["p2", "p3", "summary"]
    fake_engine.gate.set()


class GatedPlayer:
    """Plays until released, so a test can pause mid-clip."""

    def __init__(self):
        import threading

        self.played = []
        self.starts = []
        self._busy = threading.Event()

    def play(self, wav, start=0.0):
        self.played.append(wav)
        self.starts.append(start)
        self._busy.set()

    def stop(self):
        self._busy.clear()

    def busy(self):
        return self._busy.is_set()

    def finish(self):
        self._busy.clear()


def _kept_daemon(tmp_path, player):
    from speakback.daemon import Daemon
    from speakback.history import History

    class WavEngine:
        name = "wav"

        def __init__(self):
            self.n = 0
            self.voices = []

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            self.n += 1
            self.voices.append(voice)
            path = tmp_path / f"out{self.n}.wav"
            _write_wav(path, 2.0)
            return path

    engine = WavEngine()
    return Daemon(engine, player, history=History(tmp_path / "history")), engine


def _wait(check, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not check() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert check()


def test_spoken_clips_are_kept_with_their_session_and_response(tmp_path):
    player = GatedPlayer()
    instance, _engine = _kept_daemon(tmp_path, player)
    try:
        instance.handle({"cmd": "speak", "text": "First.", "session": "s1", "turn": "t1", "prompt": "hi"})
        _wait(lambda: player.played)
        player.finish()
        clips = instance.handle({"cmd": "history", "session": "s1"})["clips"]
        assert [(c["text"], c["turn"], c["prompt"], c["kind"]) for c in clips] == [("First.", "t1", "hi", "summary")]
        assert len(clips[0]["wave"]) == 16
        assert instance.history.path(clips[0]["id"]).exists()
        assert instance.handle({"cmd": "history", "session": "other"})["clips"] == []
    finally:
        instance.shutdown()


def test_play_with_follow_replays_the_clip_and_every_later_one(tmp_path):
    player = GatedPlayer()
    instance, engine = _kept_daemon(tmp_path, player)
    try:
        for i, text in enumerate(["One.", "Two.", "Three."]):
            instance.handle({"cmd": "speak", "text": text, "session": "s1", "turn": f"t{i}"})
            _wait(lambda: len(player.played) == i + 1)
            player.finish()
        ids = [c["id"] for c in instance.handle({"cmd": "history", "session": "s1"})["clips"]]
        reply = instance.handle({"cmd": "play", "id": ids[1], "follow": True})
        assert reply == {"ok": True, "queued": 2}
        _wait(lambda: len(player.played) == 4)
        assert instance.handle({"cmd": "status"})["speaking"]["id"] == ids[1]
        player.finish()
        _wait(lambda: len(player.played) == 5)
        assert player.played[-1] == instance.history.path(ids[2])
        assert engine.n == 3
    finally:
        instance.shutdown()


def test_pause_keeps_the_position_and_resume_plays_from_it(tmp_path):
    player = GatedPlayer()
    instance, _engine = _kept_daemon(tmp_path, player)
    try:
        instance.handle({"cmd": "speak", "text": "Long one.", "session": "s1"})
        _wait(lambda: player.played)
        time.sleep(0.3)
        paused = instance.handle({"cmd": "pause"})
        assert paused["ok"] and paused["at"] >= 0.2
        status = instance.handle({"cmd": "status"})
        assert status["paused"]["at"] == paused["at"] and status["speaking"] is None
        assert instance.handle({"cmd": "resume"})["ok"]
        _wait(lambda: len(player.played) == 2)
        assert player.starts[-1] == paused["at"]
        assert instance.handle({"cmd": "status"})["speaking"]["elapsed"] >= paused["at"]
        assert instance.handle({"cmd": "resume"})["ok"] is False
    finally:
        instance.shutdown()


def test_regen_makes_the_clip_again_in_place_and_forget_removes_it(tmp_path):
    player = GatedPlayer()
    instance, engine = _kept_daemon(tmp_path, player)
    try:
        instance.handle({"cmd": "speak", "text": "Again.", "session": "s1", "voice": "af_heart"})
        _wait(lambda: player.played)
        player.finish()
        clip = instance.handle({"cmd": "history", "session": "s1"})["clips"][0]
        assert instance.handle({"cmd": "regen", "id": clip["id"], "voice": "af_bella"})["ok"]
        _wait(lambda: len(player.played) == 2)
        player.finish()
        clips = instance.handle({"cmd": "history", "session": "s1"})["clips"]
        assert [c["id"] for c in clips] == [clip["id"]]
        assert engine.voices == ["af_heart", "af_bella"] and clips[0]["voice"] == "af_bella"
        assert instance.handle({"cmd": "forget", "id": clip["id"]})["ok"]
        assert instance.handle({"cmd": "history", "session": "s1"})["clips"] == []
        assert instance.handle({"cmd": "play", "id": clip["id"]})["ok"] is False
    finally:
        instance.shutdown()


def test_a_sketch_gives_sixteen_means_of_the_levels():
    from speakback.daemon import _sketch

    assert _sketch(None) == []
    sketch = _sketch([1.0] * 16 + [0.0] * 16)
    assert len(sketch) == 16 and sketch[:8] == [1.0] * 8 and sketch[8:] == [0.0] * 8
    assert len(_sketch([0.5, 1.0])) == 16


def test_a_clip_made_by_the_fallback_engine_is_filed_under_it(tmp_path):
    from speakback.daemon import Daemon
    from speakback.history import History

    class DownF5:
        name = "f5"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            raise RuntimeError("F5 server error: Sizes of tensors must match")

    class Kokoro:
        name = "kokoro"

        def available(self):
            return True, ""

        def synthesize(self, text, voice, speed=1.0):
            path = tmp_path / "k.wav"
            _write_wav(path, 0.5)
            return path

    player = GatedPlayer()
    instance = Daemon(DownF5(), player, fallback=Kokoro(), history=History(tmp_path / "history"))
    try:
        instance.handle({"cmd": "speak", "text": "Hi.", "voice": "maria_clone", "session": "s1"})
        _wait(lambda: player.played)
        clip = instance.handle({"cmd": "history", "session": "s1"})["clips"][0]
        assert (clip["engine"], clip["voice"], clip["fallback"]) == ("kokoro", "default", True)
    finally:
        instance.shutdown()


def test_levels_read_a_float_wav_as_f5_writes_it(tmp_path):
    import numpy as np
    import soundfile

    from speakback.daemon import _levels

    path = tmp_path / "f5.wav"
    audio = np.concatenate([np.full(1200, 0.5, dtype="float32"), np.zeros(1200, dtype="float32")])
    soundfile.write(str(path), audio, 24000, subtype="FLOAT")
    assert _levels(path) == [1.0, 0.0]


def test_keep_files_a_whole_reply_that_is_made_the_first_time_it_plays(tmp_path):
    player = GatedPlayer()
    instance, engine = _kept_daemon(tmp_path, player)
    try:
        kept = instance.handle({"cmd": "keep", "text": "The whole reply. Every sentence.", "session": "s1",
                                "turn": "t1", "kind": "reply", "voice": "maria", "engine": "wav", "speed": 1.0})
        assert kept["ok"] and engine.n == 0
        clip = instance.handle({"cmd": "history", "session": "s1"})["clips"][0]
        assert clip["kind"] == "reply" and clip["pending"] is True
        assert instance.handle({"cmd": "play", "id": kept["id"]})["ok"]
        _wait(lambda: player.played)
        assert engine.n == 1 and engine.voices == ["maria"]
        speaking = instance.handle({"cmd": "status"})["speaking"]
        assert speaking["id"] == kept["id"]
        assert [w for w, _s, _e in speaking["words"]] == ["The", "whole", "reply.", "Every", "sentence."]
        player.finish()
        made = instance.history.get(kept["id"])
        assert "pending" not in made and made["duration"] == 2.0
        # A second play reuses the audio.
        instance.handle({"cmd": "play", "id": kept["id"]})
        _wait(lambda: len(player.played) == 2)
        assert engine.n == 1
    finally:
        instance.shutdown()


def test_keep_refuses_empty_text_and_a_daemon_with_no_history(tmp_path):
    from speakback.daemon import Daemon

    player = GatedPlayer()
    instance, _engine = _kept_daemon(tmp_path, player)
    bare = Daemon(_engine, player)
    try:
        assert instance.handle({"cmd": "keep", "text": "  "}) == {"ok": False, "error": "nothing to keep"}
        assert bare.handle({"cmd": "keep", "text": "hi"}) == {"ok": False, "error": "no history kept"}
    finally:
        instance.shutdown()
        bare.shutdown()


def test_follow_stays_on_the_track_it_starts_on(tmp_path):
    player = GatedPlayer()
    instance, _engine = _kept_daemon(tmp_path, player)
    try:
        instance.handle({"cmd": "speak", "text": "Summary one.", "session": "s1", "turn": "t1"})
        _wait(lambda: player.played)
        player.finish()
        r1 = instance.handle({"cmd": "keep", "text": "Reply one.", "session": "s1", "turn": "t1"})["id"]
        instance.handle({"cmd": "speak", "text": "Summary two.", "session": "s1", "turn": "t2"})
        _wait(lambda: len(player.played) == 2)
        player.finish()
        r2 = instance.handle({"cmd": "keep", "text": "Reply two.", "session": "s1", "turn": "t2"})["id"]
        summaries = [c["id"] for c in instance.handle({"cmd": "history", "session": "s1"})["clips"] if c["kind"] == "summary"]
        assert instance.handle({"cmd": "play", "id": r1, "follow": True})["queued"] == 2
        _wait(lambda: len(player.played) == 3)
        player.finish()
        _wait(lambda: len(player.played) == 4)
        assert player.played[-1] == instance.history.path(r2)
        player.finish()
        assert instance.handle({"cmd": "play", "id": summaries[0], "follow": True})["queued"] == 2
    finally:
        instance.shutdown()
