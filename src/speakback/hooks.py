"""Claude Code hook handlers. Every handler exits 0 so Claude never waits on speech.

A turn is spoken in two parts. After each tool call, PostToolUse speaks the first
sentence of any new text Claude wrote between tools. At the end, Stop speaks the
reply less the sentences already spoken. A small state file per session holds
what this turn has said, and only a prompt the person typed starts a new turn.
"""
import json
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

from speakback import protocol
from speakback.cleaner import clean_for_speech, fit, key, sentences
from speakback.history import preview

# Prompts Claude Code raises on its own: background task notices and hook feedback.
_NOT_TYPED = re.compile(r"\s*(<task-notification>|Stop hook feedback:|\[SYSTEM NOTIFICATION)")
# "Whole text" progress: more sentences and characters than any one reply holds.
_WHOLE = 99
_WHOLE_CHARS = 2000
# Read at most this much of a transcript's tail, so the hook stays fast.
_TAIL_BYTES = 512 * 1024


def _is_typed(prompt) -> bool:
    return isinstance(prompt, str) and bool(prompt.strip()) and not _NOT_TYPED.match(prompt)


def _state_path(session_id: str) -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", tempfile.gettempdir())
    name = re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "unknown")
    return Path(runtime) / "speakback" / "turns" / f"{name}.json"


def _new_turn(prompt: str = "") -> dict:
    """A fresh response: nothing said yet, an id the timeline groups its clips by, and its prompt."""
    return {"uuids": [], "said": [], "id": uuid.uuid4().hex[:8], "prompt": preview(prompt)}


def _load_turn(session_id: str) -> dict:
    try:
        data = json.loads(_state_path(session_id).read_text(encoding="utf-8"))
        return {
            "uuids": list(data.get("uuids", [])),
            "said": list(data.get("said", [])),
            "id": str(data.get("id") or uuid.uuid4().hex[:8]),
            "prompt": str(data.get("prompt") or ""),
        }
    except (OSError, ValueError, AttributeError):
        return _new_turn()


def _save_turn(session_id: str, turn: dict) -> None:
    path = _state_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(turn), encoding="utf-8")
    tmp.replace(path)


def _tail_records(path: str) -> list[dict]:
    records = []
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        fh.seek(max(0, size - _TAIL_BYTES))
        data = fh.read().decode("utf-8", errors="replace")
    lines = data.splitlines()
    if size > _TAIL_BYTES:
        lines = lines[1:]
    for line in lines:
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    return records


def _texts(record: dict) -> list[str]:
    content = record.get("message", {}).get("content", [])
    if not isinstance(content, list):
        return []
    return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]


def _turn_texts(path: str) -> list[tuple[str, str]]:
    """(uuid, text) for each assistant text block after the last typed prompt."""
    found: list[tuple[str, str]] = []
    for record in _tail_records(path):
        if record.get("type") == "user":
            content = record.get("message", {}).get("content")
            if isinstance(content, str) and _is_typed(content):
                found = []
            continue
        if record.get("type") != "assistant" or record.get("isApiErrorMessage"):
            continue
        for i, text in enumerate(_texts(record)):
            if text.strip():
                found.append((f"{record.get('uuid', '')}:{i}", text))
    return found


def _last_assistant_text(payload: dict) -> str:
    message = payload.get("last_assistant_message")
    if isinstance(message, str) and message.strip():
        return message
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path:
        return ""
    last = ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("type") != "assistant":
                continue
            for text in _texts(record):
                if text.strip():
                    last = text.strip()
    return last


def _session_start(payload: dict, send, run) -> None:
    command = {"cmd": "session", "event": "start", "id": str(payload.get("session_id", ""))}
    try:
        send(command)
    except protocol.DaemonUnavailable:
        run(["systemctl", "--user", "start", "speakback.service"], check=False, timeout=5)


def _command(values: dict, text: str, session: str = "", turn: dict | None = None) -> dict:
    """A speak command, tagged with the session and response the timeline files it under."""
    return {
        "cmd": "speak",
        "text": text,
        "voice": values["voice"] or None,
        "engine": values["engine"],
        "speed": values["speed"],
        "session": session,
        "turn": (turn or {}).get("id", ""),
        "prompt": (turn or {}).get("prompt", ""),
    }


def _settings(payload: dict) -> dict | None:
    from speakback import config

    values, _error = config.load()
    if config.is_muted(values, str(payload.get("cwd") or "")):
        return None
    return values


def _progress(payload: dict, send) -> None:
    values = _settings(payload)
    path = payload.get("transcript_path")
    if values is None or not values["progress"] or not isinstance(path, str) or not path:
        return
    session = str(payload.get("session_id", ""))
    turn = _load_turn(session)
    fresh = [(uid, text) for uid, text in _turn_texts(path) if uid not in turn["uuids"]]
    if not fresh:
        return
    # 0 means the whole text; the character cap then widens so nothing is cut short.
    count = values["progress_sentences"] or _WHOLE
    chars = values["chars"] if values["progress_sentences"] else _WHOLE_CHARS
    for uid, text in fresh:
        turn["uuids"].append(uid)
        parts = [p for p in sentences(text) if key(p) not in turn["said"]]
        line = fit(parts, count, chars)
        if line:
            turn["said"].extend(key(p) for p in sentences(line))
            send({**_command(values, line, session, turn), "kind": "progress"})
    _save_turn(session, turn)


def _plain(label: str) -> str:
    """An option label as it is read aloud, less the "(Recommended)" tag."""
    return re.sub(r"\s*\((recommended)\)", r", recommended", str(label), flags=re.I).strip()


def question_text(questions) -> str:
    """The text read when a question opens: each question, then its options in order."""
    spoken = []
    for q in questions if isinstance(questions, list) else []:
        if not isinstance(q, dict) or not str(q.get("question", "")).strip():
            continue
        options = [o for o in q.get("options", []) if isinstance(o, dict) and o.get("label")]
        line = str(q["question"]).strip()
        if options:
            hint = "Pick any that apply." if q.get("multiSelect") else ""
            labels = ". ".join(f"Option {i}: {_plain(o['label'])}" for i, o in enumerate(options, 1))
            line = f"{line} {hint} {labels}."
        spoken.append(" ".join(line.split()))
    return " ".join(spoken)


def answer_text(response) -> str:
    """The text read once a question is answered, or empty when no answer came back."""
    answers = response.get("answers") if isinstance(response, dict) else None
    if not isinstance(answers, dict) or not answers:
        return ""
    return "You chose " + ". ".join(_plain(a) for a in answers.values() if str(a).strip()) + "."


def _ask(payload: dict, send, answered: bool) -> bool:
    """Speak an AskUserQuestion call before it is shown, or the answer after. True when handled."""
    if payload.get("tool_name") != "AskUserQuestion":
        return False
    values = _settings(payload)
    if values is None or not values["questions"]:
        return True
    text = answer_text(payload.get("tool_response")) if answered else question_text(
        (payload.get("tool_input") or {}).get("questions")
    )
    if text:
        # The person is about to decide: drop any waiting speech so the question comes first.
        session = str(payload.get("session_id", ""))
        send({"cmd": "stop"})
        send({**_command(values, text, session, _load_turn(session)), "kind": "question"})
    return True


def _speak(payload: dict, send) -> None:
    values = _settings(payload)
    if values is None:
        return
    reply = _last_assistant_text(payload)
    session = str(payload.get("session_id", ""))
    turn = _load_turn(session)
    every = sentences(reply)
    # The whole reply goes on the timeline as well, made into audio only when it is played.
    if every:
        send({**_command(values, " ".join(every), session, turn), "cmd": "keep", "kind": "reply"})
    parts = [s for s in every if key(s) not in turn["said"]]
    text = fit(parts, values["sentences"], values["chars"])
    if not text:
        return
    turn["said"].extend(key(s) for s in sentences(text))
    _save_turn(session, turn)
    send(_command(values, text, session, turn))


def _prompt(payload: dict, send) -> None:
    prompt = payload.get("prompt", "")
    if not _is_typed(prompt):
        return
    _save_turn(str(payload.get("session_id", "")), _new_turn(prompt))
    send({"cmd": "stop"})


def run_hook(event: str, payload: dict, send=protocol.send, run=subprocess.run) -> int:
    try:
        if event == "Stop":
            _speak(payload, send)
        elif event == "PreToolUse":
            _ask(payload, send, answered=False)
        elif event == "PostToolUse":
            if not _ask(payload, send, answered=True):
                _progress(payload, send)
        elif event == "UserPromptSubmit":
            _prompt(payload, send)
        elif event == "SessionStart":
            _session_start(payload, send, run)
        elif event == "SessionEnd":
            _state_path(str(payload.get("session_id", ""))).unlink(missing_ok=True)
            send({"cmd": "session", "event": "end", "id": str(payload.get("session_id", ""))})
    except Exception:
        pass
    return 0


__all__ = ["run_hook", "clean_for_speech"]
