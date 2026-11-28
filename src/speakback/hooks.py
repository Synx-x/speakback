"""Claude Code hook handlers. Every handler exits 0 so Claude never waits on speech."""
import json
import subprocess

from speakback import protocol
from speakback.cleaner import clean_for_speech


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
            for block in record.get("message", {}).get("content", []):
                if isinstance(block, dict) and block.get("type") == "text":
                    text = block.get("text", "").strip()
                    if text:
                        last = text
    return last


def _session_start(payload: dict, send, run) -> None:
    command = {"cmd": "session", "event": "start", "id": str(payload.get("session_id", ""))}
    try:
        send(command)
    except protocol.DaemonUnavailable:
        run(["systemctl", "--user", "start", "speakback.service"], check=False, timeout=5)


def _speak(payload: dict, send) -> None:
    from speakback import config

    values, _error = config.load()
    if config.is_muted(values, str(payload.get("cwd") or "")):
        return
    text = clean_for_speech(
        _last_assistant_text(payload),
        max_sentences=values["sentences"],
        max_chars=values["chars"],
    )
    if not text:
        return
    send({
        "cmd": "speak",
        "text": text,
        "voice": values["voice"] or None,
        "engine": values["engine"],
        "speed": values["speed"],
    })


def run_hook(event: str, payload: dict, send=protocol.send, run=subprocess.run) -> int:
    try:
        if event == "Stop":
            _speak(payload, send)
        elif event == "UserPromptSubmit":
            send({"cmd": "stop"})
        elif event == "SessionStart":
            _session_start(payload, send, run)
        elif event == "SessionEnd":
            send({"cmd": "session", "event": "end", "id": str(payload.get("session_id", ""))})
    except Exception:
        pass
    return 0
