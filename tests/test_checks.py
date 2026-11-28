import hashlib
import json
from pathlib import Path

import pytest

from speakback import checks
from speakback.models import verify
from speakback.protocol import DaemonUnavailable
from speakback.settings import EVENTS

GOOD = b"model" * 50
GOOD_SHA = hashlib.sha256(GOOD).hexdigest()


class FakeDaemon:
    def __init__(self, up=True):
        self.up = up
        self.started = 0

    def send(self, command, timeout=1.0):
        if not self.up:
            raise DaemonUnavailable("down")
        return {"ok": True, "queued": 0}

    def run(self, argv, **kwargs):
        if argv[:3] == ["systemctl", "--user", "start"]:
            self.started += 1
            self.up = True


def fake_fetch(dest, url, sha256):
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(GOOD)
    return dest


@pytest.fixture
def make_env(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    def build(tools=("mpv", "speakback", "systemctl"), daemon_up=True, models_ok=True, hooks=True, unit=True):
        daemon = FakeDaemon(up=daemon_up)
        env = checks.Env(
            settings_path=tmp_path / "claude" / "settings.json",
            model_dir=tmp_path / "models",
            voices_dir=tmp_path / "voices",
            exe=Path("/x/speakback"),
            model_files={"m.bin": ("http://example.invalid/m.bin", GOOD_SHA)},
            which=lambda name: f"/usr/bin/{name}" if name in tools else None,
            send=daemon.send,
            run=daemon.run,
            fetch=fake_fetch,
        )
        if models_ok:
            fake_fetch(env.model_dir / "m.bin", "", GOOD_SHA)
        if hooks:
            from speakback.settings import install_hooks
            install_hooks(env.settings_path, exe=env.exe)
        if unit:
            from speakback.unit import install_unit
            install_unit(env.exe)
        env.daemon = daemon
        return env

    return build


def test_doctor_passes_on_a_healthy_install(make_env, capsys):
    assert checks.doctor(checks.all_checks(make_env())) == 0
    assert "FAIL" not in capsys.readouterr().out


def test_doctor_is_read_only_and_reports_each_failure(make_env, capsys):
    env = make_env(tools=("speakback", "systemctl"), daemon_up=False, hooks=False)
    assert checks.doctor(checks.all_checks(env)) == 1
    out = capsys.readouterr().out
    assert "mpv" in out
    assert "hooks" in out
    assert not env.settings_path.exists()
    assert env.daemon.started == 0


def test_repair_refetches_corrupt_model(make_env):
    env = make_env()
    (env.model_dir / "m.bin").write_bytes(b"broken")
    assert checks.repair(checks.all_checks(env)) == 0
    assert verify(env.model_dir / "m.bin", GOOD_SHA)


def test_repair_registers_hooks_and_starts_daemon(make_env):
    env = make_env(hooks=False, daemon_up=False)
    assert checks.repair(checks.all_checks(env)) == 0
    settings = json.loads(env.settings_path.read_text())
    assert set(EVENTS) <= set(settings["hooks"])
    assert env.daemon.started == 1


def test_repair_reports_missing_mpv_with_no_fix(make_env, capsys):
    env = make_env(tools=("speakback", "systemctl"))
    assert checks.repair(checks.all_checks(env)) == 1
    assert "install mpv" in capsys.readouterr().out


def test_repair_never_removes_user_voices(make_env):
    env = make_env(models_ok=False)
    env.voices_dir.mkdir(parents=True)
    (env.voices_dir / "me.wav").write_bytes(b"voice")
    checks.repair(checks.all_checks(env))
    assert (env.voices_dir / "me.wav").read_bytes() == b"voice"


def test_repair_refuses_broken_settings_and_leaves_them(make_env, capsys):
    env = make_env(hooks=False)
    env.settings_path.parent.mkdir(parents=True, exist_ok=True)
    env.settings_path.write_text("{broken")
    assert checks.repair(checks.all_checks(env)) == 1
    assert env.settings_path.read_text() == "{broken"
    assert "not valid JSON" in capsys.readouterr().out


def test_uninstall_removes_hooks_and_unit_but_keeps_models(make_env):
    env = make_env()
    checks.uninstall(env)
    settings = json.loads(env.settings_path.read_text())
    assert "Stop" not in settings.get("hooks", {})
    from speakback.unit import unit_dir
    assert not (unit_dir() / "speakback.service").exists()
    assert (env.model_dir / "m.bin").exists()


def test_doctor_fails_when_hooks_point_at_another_executable(make_env, capsys):
    env = make_env(hooks=False)
    from speakback.settings import install_hooks
    install_hooks(env.settings_path, exe=Path("/somewhere/else/speakback"))
    assert checks.doctor(checks.all_checks(env)) == 1
    assert "FAIL] Claude Code hooks" in capsys.readouterr().out
