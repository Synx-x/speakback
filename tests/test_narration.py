import json

import pytest

from speakback.cleaner import clean_for_speech
from speakback.hooks import run_hook


class Recorder:
    def __init__(self):
        self.calls = []

    def send(self, command, timeout=1.0):
        self.calls.append(command)
        return {"ok": True}


@pytest.fixture
def sent():
    return Recorder()


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def tool_result():
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}}


def said(uuid, text):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}}


def tool_use(uuid):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}


def write(path, records):
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def payload(path, **extra):
    return {"session_id": "s1", "cwd": "/tmp", "transcript_path": str(path), **extra}


def test_task_notifications_and_hook_feedback_do_not_stop_speech(sent):
    for prompt in (
        "<task-notification>\n<task-id>b1</task-id>",
        "Stop hook feedback:\nVERIFY GATE",
        "[SYSTEM NOTIFICATION - NOT USER INPUT]",
        "",
        None,
    ):
        run_hook("UserPromptSubmit", {"session_id": "s1", "prompt": prompt}, send=sent.send)
    assert sent.calls == []
    run_hook("UserPromptSubmit", {"session_id": "s1", "prompt": "check the band"}, send=sent.send)
    assert sent.calls == [{"cmd": "stop"}]


def test_progress_speaks_the_first_sentence_of_new_interim_text(sent, tmp_path):
    t = tmp_path / "t.jsonl"
    write(t, [said("old", "Earlier turn text."), user("go"), said("a", "Read the config first. Then more detail."), tool_use("b")])
    run_hook("PostToolUse", payload(t), send=sent.send)
    assert [c["text"] for c in sent.calls] == ["Read the config first."]
    assert sent.calls[0]["kind"] == "progress"
    run_hook("PostToolUse", payload(t), send=sent.send)
    assert len(sent.calls) == 1


def test_progress_ignores_text_before_the_last_real_prompt(sent, tmp_path):
    t = tmp_path / "t.jsonl"
    write(t, [user("go"), said("a", "Old narration."), user("<task-notification>x"), tool_result(), tool_use("b")])
    run_hook("PostToolUse", payload(t), send=sent.send)
    assert [c["text"] for c in sent.calls] == ["Old narration."]


def test_progress_skips_api_error_records(sent, tmp_path):
    t = tmp_path / "t.jsonl"
    record = {**said("e", "You've hit your limit."), "isApiErrorMessage": True}
    write(t, [user("go"), record])
    run_hook("PostToolUse", payload(t), send=sent.send)
    assert sent.calls == []


def test_progress_off_in_config_speaks_nothing(sent, tmp_path):
    from speakback import config

    config.set_value("progress", "false")
    t = tmp_path / "t.jsonl"
    write(t, [user("go"), said("a", "Narration.")])
    run_hook("PostToolUse", payload(t), send=sent.send)
    assert sent.calls == []


def test_final_summary_skips_sentences_already_spoken(sent, tmp_path):
    t = tmp_path / "t.jsonl"
    write(t, [user("go"), said("a", "Gates pass. Commit next.")])
    run_hook("PostToolUse", payload(t), send=sent.send)
    final = "Gates pass. The PR is open. Review it."
    run_hook("Stop", payload(t, last_assistant_message=final), send=sent.send)
    assert sent.calls[-1]["text"] == "The PR is open. Review it."
    run_hook("Stop", payload(t, last_assistant_message=final + " Extra."), send=sent.send)
    assert sent.calls[-1]["text"] == "Extra."


def test_a_real_prompt_starts_a_fresh_turn(sent, tmp_path):
    t = tmp_path / "t.jsonl"
    run_hook("Stop", payload(t, last_assistant_message="Done."), send=sent.send)
    run_hook("UserPromptSubmit", {"session_id": "s1", "prompt": "again"}, send=sent.send)
    run_hook("Stop", payload(t, last_assistant_message="Done."), send=sent.send)
    assert [c["text"] for c in sent.calls if c["cmd"] == "speak"] == ["Done.", "Done."]


def test_summary_keeps_whole_sentences_under_the_char_limit():
    text = "Short one. " + "This second sentence is far too long to fit " * 3 + "end."
    assert clean_for_speech(text, max_sentences=3, max_chars=60) == "Short one."


def test_a_single_overlong_sentence_is_cut_at_a_word_with_an_ellipsis():
    text = "word " * 40
    spoken = clean_for_speech(text, max_sentences=3, max_chars=30)
    assert spoken.endswith("…") and len(spoken) <= 31
