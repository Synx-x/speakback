from speakback.watch import Watch, ago, bars


def _view(clips, status=None):
    view = Watch("s1", follow_herdr=False)
    view.clips = clips
    view.status = status or {"speaking": None, "paused": None}
    return view


def _clip(i, turn):
    return {"id": f"c{i}", "turn": turn, "prompt": f"prompt {turn}", "kind": "summary", "text": f"text {i}",
            "duration": 2.0, "wave": [0.5] * 16, "at": 0, "engine": "kokoro", "fallback": False}


def test_bars_average_and_fall_back_flat():
    assert bars(None, 4) == "▁▁▁▁"
    assert bars([0.0, 0.0, 1.0, 1.0], 2) == "▁█"
    assert ago(0, 125) == "2m ago"


def test_keys_pick_play_pause_and_quit(monkeypatch):
    sent = []
    monkeypatch.setattr("speakback.protocol.send", lambda command, timeout=1.0: sent.append(command) or {"ok": True})
    view = _view([_clip(1, "t1"), _clip(2, "t1"), _clip(3, "t2")])
    assert view.chosen()["id"] == "c3"
    view.key("j")
    view.key("j")
    view.key("j")
    assert view.chosen()["id"] == "c1"
    view.key("\r")
    assert sent[-1] == {"cmd": "play", "id": "c1", "follow": True}
    view.key("a")
    assert sent[-1] == {"cmd": "play", "id": "c1"}
    view.key(" ")
    assert sent[-1] == {"cmd": "pause"}
    view.status = {"paused": {"id": "c1", "at": 1.0}}
    view.key(" ")
    assert sent[-1] == {"cmd": "resume"}
    assert view.key("q") is False


def test_draw_shows_rail_and_window_for_a_long_chat():
    clips = [_clip(i, f"t{i // 3}") for i in range(30)]
    view = _view(clips, {"speaking": {"id": "c29", "elapsed": 1.0, "duration": 2.0, "levels": [0.2, 0.9]}, "paused": None})
    frame = "\n".join(view.draw(70, 16))
    assert "▶ 1.0s / 2.0s" in frame
    assert "◆ " in frame and "╰─" in frame
    assert "earlier · j" in frame
    assert len(view.draw(70, 16)) <= 16


def test_an_empty_or_down_view_says_so():
    assert "nothing spoken" in "\n".join(_view([]).draw(60, 12))
    down = _view([])
    down.status = {"down": True}
    assert "daemon down" in down.draw(60, 12)[0]


def test_a_popup_stays_on_the_pane_it_opened_over(monkeypatch):
    monkeypatch.setattr("speakback.herdr.active_pane_session", lambda: ("w1:p5", "s-popup"))
    monkeypatch.setattr("speakback.watch.herdr_focus", lambda last: ("w1:p9", "s-other"))
    monkeypatch.setattr("speakback.protocol.send", lambda command, timeout=1.0: {"ok": True, "clips": []})
    view = Watch(None, follow_herdr=True)
    view.refresh()
    view.refresh()
    assert view.session == "s-popup"


def test_without_a_popup_pane_it_follows_herdr_focus(monkeypatch):
    monkeypatch.setattr("speakback.herdr.active_pane_session", lambda: None)
    monkeypatch.setattr("speakback.watch.herdr_focus", lambda last: ("w1:p9", "s-other"))
    monkeypatch.setattr("speakback.protocol.send", lambda command, timeout=1.0: {"ok": True, "clips": []})
    view = Watch(None, follow_herdr=True)
    view.refresh()
    assert view.session == "s-other"
