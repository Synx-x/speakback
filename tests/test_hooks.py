import json
import time
from pathlib import Path

import pytest

from speakback import protocol
from speakback.hooks import run_hook

FIXTURES = Path(__file__).parent / "fixtures"


def load(event):
    return json.loads((FIXTURES / f"{event}.json").read_text())


class Recorder:
    def __init__(self):
        self.calls = []

    def send(self, command, timeout=1.0):
        self.calls.append(command)
        return {"ok": True}

    @property
    def last(self):
        return self.calls[-1]


class RunRecorder:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)


def raises_unavailable(command, timeout=1.0):
    raise protocol.DaemonUnavailable("no daemon")


@pytest.fixture
def sent():
    return Recorder()


def test_stop_hook_sends_cleaned_summary(sent):
    assert run_hook("Stop", load("Stop"), send=sent.send) == 0
    assert sent.last["cmd"] == "speak"
    assert sent.last["text"] == "The capture test worked. See file py."


def test_stop_hook_falls_back_to_the_transcript(sent, tmp_path):
    transcript = tmp_path / "t.jsonl"
    record = {"type": "assistant", "message": {"content": [{"type": "text", "text": "From the transcript."}]}}
    transcript.write_text(json.dumps(record) + "\n")
    payload = {"hook_event_name": "Stop", "transcript_path": str(transcript)}
    run_hook("Stop", payload, send=sent.send)
    assert sent.last["text"] == "From the transcript."


def test_hook_exits_zero_fast_when_daemon_is_dead():
    start = time.monotonic()
    assert run_hook("Stop", load("Stop"), send=raises_unavailable) == 0
    assert time.monotonic() - start < 1.0


def test_code_only_reply_sends_nothing(sent):
    run_hook("Stop", {"last_assistant_message": "```py\nx\n```"}, send=sent.send)
    assert sent.calls == []


def test_prompt_submit_sends_stop(sent):
    run_hook("UserPromptSubmit", load("UserPromptSubmit"), send=sent.send)
    assert sent.last == {"cmd": "stop"}


def test_session_end_sends_session_end(sent):
    run_hook("SessionEnd", load("SessionEnd"), send=sent.send)
    assert sent.last["cmd"] == "session"
    assert sent.last["event"] == "end"
    assert sent.last["id"] == "00000000-0000-0000-0000-000000000001"


def test_session_start_starts_a_stopped_daemon():
    run_cmd = RunRecorder()
    run_hook("SessionStart", load("SessionStart"), send=raises_unavailable, run=run_cmd)
    assert run_cmd.calls[0] == ["systemctl", "--user", "start", "speakback.service"]


def test_session_start_with_live_daemon_registers_session(sent):
    run_cmd = RunRecorder()
    run_hook("SessionStart", load("SessionStart"), send=sent.send, run=run_cmd)
    assert run_cmd.calls == []
    assert sent.last["event"] == "start"


def test_unknown_event_and_garbage_payload_exit_zero(sent):
    assert run_hook("Nonsense", {}, send=sent.send) == 0
    assert run_hook("Stop", {"last_assistant_message": 42}, send=sent.send) == 0


def test_stop_is_silent_when_muted(sent):
    from speakback import config

    config.mute(None)
    run_hook("Stop", load("Stop"), send=sent.send)
    assert sent.calls == []


def test_stop_is_silent_in_a_muted_project(sent, tmp_path):
    from speakback import config

    project = tmp_path / "proj"
    (project / "deep").mkdir(parents=True)
    config.mute(project)
    payload = {**load("Stop"), "cwd": str(project / "deep")}
    run_hook("Stop", payload, send=sent.send)
    assert sent.calls == []
    run_hook("Stop", {**load("Stop"), "cwd": str(tmp_path)}, send=sent.send)
    assert [c["cmd"] for c in sent.calls] == ["keep", "speak"]


def test_stop_files_the_whole_reply_beside_the_short_summary(sent, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    reply = "One. Two. Three. Four. Five. Six. Seven."
    run_hook("Stop", {"last_assistant_message": reply, "session_id": "s1"}, send=sent.send)
    keep, speak = sent.calls
    assert keep["cmd"] == "keep" and keep["kind"] == "reply" and keep["text"] == reply
    assert keep["session"] == "s1" and keep["turn"] == speak["turn"]
    assert speak["cmd"] == "speak" and speak["text"] == "One. Two. Three."


def test_stop_uses_configured_length_voice_and_speed(sent):
    from speakback import config

    config.set_value("sentences", "1")
    config.set_value("voice", "am_adam")
    config.set_value("speed", "1.5")
    config.set_value("engine", "f5")
    run_hook("Stop", {"last_assistant_message": "One. Two. Three."}, send=sent.send)
    turn = sent.last.pop("turn")
    assert sent.last == {
        "cmd": "speak", "text": "One.", "voice": "am_adam", "engine": "f5", "speed": 1.5,
        "session": "", "prompt": "",
    }
    assert len(turn) == 8


def test_invalid_config_still_speaks_with_defaults(sent):
    from speakback import config

    path = config.config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("muted = [broken")
    run_hook("Stop", {"last_assistant_message": "Still here."}, send=sent.send)
    assert sent.last["text"] == "Still here."
    assert sent.last["voice"] is None


def test_a_typed_prompt_starts_a_response_its_speech_is_filed_under(sent):
    payload = {"session_id": "s1", "prompt": "fix   the band\nplease"}
    run_hook("UserPromptSubmit", payload, send=sent.send)
    run_hook("Stop", {"session_id": "s1", "last_assistant_message": "Fixed it."}, send=sent.send)
    first = sent.last
    assert (first["session"], first["prompt"]) == ("s1", "fix the band please")
    run_hook("UserPromptSubmit", {"session_id": "s1", "prompt": "next"}, send=sent.send)
    run_hook("Stop", {"session_id": "s1", "last_assistant_message": "Done next."}, send=sent.send)
    assert sent.last["prompt"] == "next" and sent.last["turn"] != first["turn"]
