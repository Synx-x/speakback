import time

from speakback.history import History


def _wav(folder, name="x.wav"):
    path = folder / name
    path.write_bytes(b"RIFF")
    return path


def test_add_keeps_the_file_and_survives_a_restart(tmp_path):
    store = tmp_path / "history"
    history = History(store)
    entry = history.add(_wav(tmp_path), {"session": "s1", "turn": "t1", "prompt": "fix   the  bug", "text": "Done."})
    assert history.path(entry["id"]).exists()
    assert entry["prompt"] == "fix the bug"
    again = History(store)
    assert [c["id"] for c in again.clips("s1")] == [entry["id"]]


def test_the_oldest_clip_goes_past_the_limit(tmp_path):
    history = History(tmp_path / "h", limit=2)
    first = history.add(_wav(tmp_path, "a.wav"), {"text": "one"})
    history.add(_wav(tmp_path, "b.wav"), {"text": "two"})
    history.add(_wav(tmp_path, "c.wav"), {"text": "three"})
    assert [c["text"] for c in history.clips()] == ["two", "three"]
    assert not history.path(first["id"]).exists()


def test_after_lists_later_clips_of_the_same_session_only(tmp_path):
    history = History(tmp_path / "h")
    a = history.add(_wav(tmp_path, "a.wav"), {"session": "s1", "text": "a"})
    history.add(_wav(tmp_path, "b.wav"), {"session": "s2", "text": "b"})
    c = history.add(_wav(tmp_path, "c.wav"), {"session": "s1", "text": "c"})
    assert [x["id"] for x in history.after(a["id"])] == [c["id"]]
    assert history.after("missing") == []


def test_remove_and_replace(tmp_path):
    history = History(tmp_path / "h")
    a = history.add(_wav(tmp_path, "a.wav"), {"session": "s1", "text": "a", "voice": "af_heart"})
    before = history.get(a["id"])["at"]
    time.sleep(0.01)
    swapped = history.replace(a["id"], _wav(tmp_path, "new.wav"), {"voice": "af_bella", "duration": 1.5})
    assert swapped["voice"] == "af_bella" and swapped["duration"] == 1.5 and swapped["at"] > before
    assert history.remove(a["id"]) is True
    assert history.remove(a["id"]) is False
    assert not history.path(a["id"]).exists()


def test_clips_without_a_wave_are_listed_and_can_be_given_one(tmp_path):
    history = History(tmp_path / "h")
    a = history.add(_wav(tmp_path, "a.wav"), {"text": "old"})
    history.add(_wav(tmp_path, "b.wav"), {"text": "new", "wave": [0.5] * 16})
    assert history.missing_wave() == [a["id"]]
    history.set_wave(a["id"], [0.1] * 16)
    assert history.missing_wave() == []
    assert History(tmp_path / "h").get(a["id"])["wave"] == [0.1] * 16


def test_a_pending_entry_keeps_its_text_until_audio_replaces_it(tmp_path):
    history = History(tmp_path / "h")
    entry = history.add_text({"session": "s1", "turn": "t1", "kind": "reply", "text": "The whole reply.", "voice": "maria", "engine": "f5", "speed": 1.2})
    assert entry["pending"] is True and entry["duration"] is None
    assert entry["want"] == {"voice": "maria", "engine": "f5", "speed": 1.2}
    assert not history.path(entry["id"]).exists()
    assert history.missing_wave() == []
    # A pending entry survives a restart though it has no WAV.
    assert [c["id"] for c in History(tmp_path / "h").clips("s1")] == [entry["id"]]
    made = history.replace(entry["id"], _wav(tmp_path, "r.wav"), {"duration": 9.5, "engine": "f5"})
    assert "pending" not in made and made["duration"] == 9.5
    assert history.path(entry["id"]).exists()
