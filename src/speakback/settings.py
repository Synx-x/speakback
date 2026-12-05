"""Merge speakback's hooks into Claude Code's settings.json without touching anything else."""
import json
import os
import shlex
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

EVENTS = ("SessionStart", "Stop", "UserPromptSubmit", "PreToolUse", "PostToolUse", "SessionEnd")
# Events that fire for every tool call run only for the tools named here.
MATCHERS = {"PreToolUse": "AskUserQuestion"}


class SettingsError(Exception):
    """settings.json cannot be read or has an unexpected shape."""


def default_settings_path() -> Path:
    return Path.home() / ".claude" / "settings.json"


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SettingsError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SettingsError(f"{path} does not hold a JSON object")
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise SettingsError(f"{path}: 'hooks' is not an object")
    return data


def hook_command(event: str, exe: Path | None = None) -> str:
    program = shlex.quote(str(exe)) if exe else "speakback"
    return f"{program} hook {event}"


def _is_ours(hook: dict, event: str | None = None) -> bool:
    if not isinstance(hook, dict):
        return False
    try:
        argv = shlex.split(str(hook.get("command", "")))
    except ValueError:
        return False
    if len(argv) != 3 or Path(argv[0]).name != "speakback" or argv[1] != "hook":
        return False
    return event is None or argv[2] == event


def _without_ours(groups: list, event: str) -> list:
    kept = []
    for group in groups:
        inner = group.get("hooks", []) if isinstance(group, dict) else []
        remaining = [h for h in inner if not _is_ours(h, event)]
        if remaining or not inner:
            kept.append({**group, "hooks": remaining} if inner else group)
    return kept


def _write(path: Path, data: dict) -> None:
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o600
    if target.exists():
        mode = target.stat().st_mode & 0o777
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        shutil.copy2(target, path.with_name(f"{path.name}.speakback-bak-{stamp}"))
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".speakback-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.chmod(tmp, mode)
    os.replace(tmp, target)


def install_hooks(settings_path: Path, exe: Path | None = None) -> list[str]:
    data = _load(settings_path)
    hooks = data.setdefault("hooks", {})
    changes = []
    for event in EVENTS:
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise SettingsError(f"{settings_path}: hooks.{event} is not a list")
        wanted = hook_command(event, exe)
        current = [
            h.get("command")
            for g in groups if isinstance(g, dict)
            for h in g.get("hooks", []) if _is_ours(h, event)
        ]
        if current == [wanted]:
            continue
        groups[:] = _without_ours(groups, event)
        group = {"hooks": [{"type": "command", "command": wanted, "timeout": 10}]}
        if event in MATCHERS:
            group = {"matcher": MATCHERS[event], **group}
        groups.append(group)
        changes.append(f"{'updated' if current else 'added'} {event} hook")
    if changes:
        _write(settings_path, data)
    return changes


def remove_hooks(settings_path: Path) -> list[str]:
    if not settings_path.exists():
        return []
    data = _load(settings_path)
    hooks = data.get("hooks", {})
    changes = []
    for event in list(hooks):
        groups = hooks[event]
        if not isinstance(groups, list):
            continue
        kept = _without_ours(groups, event)
        if kept != groups:
            changes.append(f"removed {event} hook")
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if changes:
        _write(settings_path, data)
    return changes
