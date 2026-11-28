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
