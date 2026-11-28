"""Merge speakback's hooks into Claude Code's settings.json without touching anything else."""
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

EVENTS = ("SessionStart", "Stop", "UserPromptSubmit", "SessionEnd")
COMMAND_PREFIX = "speakback hook "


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


def _is_ours(hook: dict) -> bool:
    return isinstance(hook, dict) and str(hook.get("command", "")).startswith(COMMAND_PREFIX)


def _has_ours(groups: list, event: str) -> bool:
    wanted = COMMAND_PREFIX + event
    return any(
        h.get("command") == wanted
        for group in groups
        if isinstance(group, dict)
        for h in group.get("hooks", [])
        if isinstance(h, dict)
    )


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


def install_hooks(settings_path: Path) -> list[str]:
    data = _load(settings_path)
    hooks = data.setdefault("hooks", {})
    changes = []
    for event in EVENTS:
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise SettingsError(f"{settings_path}: hooks.{event} is not a list")
        if _has_ours(groups, event):
            continue
        groups.append({"hooks": [{"type": "command", "command": COMMAND_PREFIX + event, "timeout": 10}]})
        changes.append(f"added {event} hook")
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
        kept = []
        for group in groups:
            inner = group.get("hooks", []) if isinstance(group, dict) else []
            remaining = [h for h in inner if not _is_ours(h)]
            if len(remaining) != len(inner):
                changes.append(f"removed {event} hook")
            if remaining or not inner:
                kept.append({**group, "hooks": remaining} if inner else group)
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if changes:
        _write(settings_path, data)
    return changes
