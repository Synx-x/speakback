"""Health checks behind doctor, repair, install and uninstall."""
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from speakback import protocol
from speakback.models import MODEL_FILES, default_model_dir, ensure_model, verify
from speakback.settings import EVENTS, SettingsError, default_settings_path, hook_command, install_hooks, remove_hooks
from speakback.unit import UNIT_NAME, install_unit, render_unit, unit_dir

INSTALL_HINT = {
    "mpv": "install mpv with your package manager, for example: sudo pacman -S mpv, sudo apt install mpv, sudo dnf install mpv",
    "speakback": "put the uv tool directory on PATH: uv tool update-shell, then open a new terminal",
    "systemctl": "speakback needs a Linux desktop with systemd user services",
}


@dataclass
class Env:
    settings_path: Path = field(default_factory=default_settings_path)
    model_dir: Path = field(default_factory=default_model_dir)
    voices_dir: Path = field(default_factory=lambda: default_model_dir().parent / "voices")
    exe: Path = field(default_factory=lambda: Path(shutil.which("speakback") or "speakback"))
    model_files: dict = field(default_factory=lambda: dict(MODEL_FILES))
    which: Callable[[str], str | None] = shutil.which
    send: Callable = protocol.send
    run: Callable = subprocess.run
    fetch: Callable = ensure_model


@dataclass
class Check:
    name: str
    run: Callable[[], tuple[bool, str]]
    fix: Callable[[], str] | None = None


def _tool_check(env: Env, tool: str) -> Check:
    def run():
        found = env.which(tool)
        return (True, found) if found else (False, f"{tool} not found. {INSTALL_HINT[tool]}")

    return Check(f"{tool} on PATH", run)


def _models_check(env: Env) -> Check:
    def run():
        bad = [n for n, (_, sha) in env.model_files.items() if not verify(env.model_dir / n, sha)]
        return (False, f"missing or corrupt: {', '.join(bad)}") if bad else (True, str(env.model_dir))

    def fix():
        for name, (url, sha) in env.model_files.items():
            env.fetch(env.model_dir / name, url, sha)
        return f"downloaded and verified models in {env.model_dir}"

    return Check("models verified", run, fix)


def _unit_check(env: Env) -> Check:
    path = unit_dir() / UNIT_NAME

    def run():
        ok = path.is_file() and path.read_text(encoding="utf-8") == render_unit(env.exe)
        return (True, str(path)) if ok else (False, f"{path} missing or out of date")

    def fix():
        install_unit(env.exe)
        env.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=10)
        return f"wrote {path}"

    return Check("systemd unit installed", run, fix)


def _hooks_check(env: Env) -> Check:
    import json

    def run():
        try:
            data = json.loads(env.settings_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False, f"{env.settings_path} has no speakback hooks"
        except ValueError as exc:
            return False, f"{env.settings_path} is not valid JSON: {exc}"
        hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
        if not isinstance(hooks, dict):
            return False, f"{env.settings_path}: 'hooks' is not an object"
        missing = [
            e for e in EVENTS
            if not any(
                h.get("command") == hook_command(e, env.exe)
                for g in (hooks.get(e) if isinstance(hooks.get(e), list) else []) if isinstance(g, dict)
                for h in g.get("hooks", []) if isinstance(h, dict)
            )
        ]
        if missing:
            return False, f"Claude Code hooks missing or not pointing at {env.exe}: {', '.join(missing)}"
        return True, str(env.settings_path)

    def fix():
        try:
            changes = install_hooks(env.settings_path, exe=env.exe)
        except SettingsError as exc:
            return f"left settings untouched: {exc}"
        return "; ".join(changes) or "hooks already present"

    return Check("Claude Code hooks registered", run, fix)


def _daemon_check(env: Env) -> Check:
    def run():
        try:
            reply = env.send({"cmd": "status"})
        except protocol.DaemonUnavailable as exc:
            return False, f"daemon not answering: {exc}"
        return bool(reply.get("ok")), "answering"

    def fix():
        env.run(["systemctl", "--user", "start", UNIT_NAME], check=False, timeout=10)
        for _ in range(50):
            if run()[0]:
                return "started the daemon"
            time.sleep(0.2)
        return "daemon did not answer after start, see: journalctl --user -u speakback"

    return Check("daemon answering", run, fix)


def all_checks(env: Env) -> list[Check]:
    return [
        _tool_check(env, "mpv"),
        _tool_check(env, "speakback"),
        _tool_check(env, "systemctl"),
        _models_check(env),
        _unit_check(env),
        _hooks_check(env),
        _daemon_check(env),
    ]


def _report(check: Check) -> bool:
    ok, detail = check.run()
    print(f"[{'ok' if ok else 'FAIL'}] {check.name}: {detail}")
    return ok


def doctor(checks: list[Check]) -> int:
    results = [_report(c) for c in checks]
    return 0 if all(results) else 1


def repair(checks: list[Check]) -> int:
    failed = 0
    for check in checks:
        ok, detail = check.run()
        if not ok and check.fix is not None:
            try:
                print(f"[fix] {check.name}: {check.fix()}")
            except Exception as exc:
                print(f"[fix] {check.name}: failed: {exc}")
            ok, detail = check.run()
        print(f"[{'ok' if ok else 'FAIL'}] {check.name}: {detail}")
        failed += not ok
    return 0 if failed == 0 else 1


def speak_test(env: Env) -> bool:
    try:
        env.send({"cmd": "speak", "text": "speakback is installed and working.", "voice": None})
    except protocol.DaemonUnavailable:
        return False
    return True


def uninstall(env: Env) -> list[str]:
    changes = []
    env.run(["systemctl", "--user", "disable", "--now", UNIT_NAME], check=False, timeout=10)
    try:
        changes += remove_hooks(env.settings_path)
    except SettingsError as exc:
        changes.append(f"left settings untouched: {exc}")
    path = unit_dir() / UNIT_NAME
    if path.exists():
        path.unlink()
        changes.append(f"removed {path}")
    env.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=10)
    return changes
