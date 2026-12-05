import json
import subprocess

from speakback.herdr import HerdrBadges, badge_text, pane_sessions

PANES = {"result": {"panes": [
    {"pane_id": "w1:p1", "agent": "claude", "agent_session": {"value": "s1"}, "focused": True},
    {"pane_id": "w1:p2", "agent": "codex", "agent_session": {"value": "s2"}},
    {"pane_id": "w1:p3", "agent": None},
]}}


class FakeHerdr:
    def __init__(self, panes=PANES):
        self.calls = []
        self.panes = panes

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        out = json.dumps(self.panes) if argv[1:3] == ["pane", "list"] else ""
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")


def test_only_claude_panes_map_by_session():
    assert pane_sessions("herdr", FakeHerdr()) == {"s1": "w1:p1"}
    assert pane_sessions("herdr", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="not json")) == {}


def test_badge_text_for_playing_paused_and_idle():
    assert badge_text({"session": "s1", "elapsed": 3.14, "duration": 6.0}, None) == ("s1", "▶ 3.1s/6.0s")
    assert badge_text(None, {"session": "s1", "at": 2.4}) == ("s1", "⏸ 2.4s")
    assert badge_text(None, None) is None
    assert badge_text({"session": "", "elapsed": 1, "duration": 2}, None) is None


def test_report_sends_a_short_lived_token_to_the_speaking_chats_pane_only():
    herdr = FakeHerdr()
    badges = HerdrBadges("herdr", run=herdr, clock=lambda: 0.0)
    badges.report({"session": "s1", "elapsed": 1.0, "duration": 4.0}, None)
    badges.report({"session": "s1", "elapsed": 1.5, "duration": 4.0}, None)
    badges.report({"session": "unknown", "elapsed": 1.0, "duration": 2.0}, None)
    badges.report(None, None)
    reports = [c for c in herdr.calls if c[1:3] == ["pane", "report-metadata"]]
    assert reports == [
        ["herdr", "pane", "report-metadata", "w1:p1", "--source", "speakback", "--token", "speakback=▶ 1.0s/4.0s", "--ttl-ms", "1500"],
        ["herdr", "pane", "report-metadata", "w1:p1", "--source", "speakback", "--token", "speakback=▶ 1.5s/4.0s", "--ttl-ms", "1500"],
    ]
    # The map is cached: one list for s1, one more for the unknown session.
    assert sum(1 for c in herdr.calls if c[1:3] == ["pane", "list"]) == 2


def test_the_daemon_reports_a_badge_while_a_clip_plays(tmp_path):
    import time

    from test_daemon import GatedPlayer, _kept_daemon, _wait

    seen = []

    class Recorder:
        def report(self, speaking, paused):
            seen.append((speaking or {}).get("session") or (paused or {}).get("session"))

    player = GatedPlayer()
    instance, _engine = _kept_daemon(tmp_path, player)
    instance.badges = Recorder()
    import threading
    threading.Thread(target=instance._report_badges, daemon=True).start()
    try:
        instance.handle({"cmd": "speak", "text": "Badge me.", "session": "s9"})
        _wait(lambda: "s9" in seen, timeout=4)
        instance.handle({"cmd": "pause"})
        n = len(seen)
        _wait(lambda: len(seen) > n + 1, timeout=4)
        assert seen[-1] == "s9"
    finally:
        instance.shutdown()
