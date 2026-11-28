import json
from pathlib import Path

import pytest

from speakback.settings import EVENTS, SettingsError, install_hooks, remove_hooks

OTHER_HOOK = {"hooks": [{"type": "command", "command": "python3 my_own_hook.py"}]}


def commands(settings, event):
    return [
        h["command"]
        for group in settings.get("hooks", {}).get(event, [])
        for h in group.get("hooks", [])
    ]


def test_install_adds_all_four_hooks(tmp_path):
    path = tmp_path / "settings.json"
    install_hooks(path)
    settings = json.loads(path.read_text())
    for event in EVENTS:
        assert f"speakback hook {event}" in commands(settings, event)


def test_install_keeps_existing_hooks_and_keys_and_backs_up(tmp_path):
    path = tmp_path / "settings.json"
    original = {"model": "opus", "hooks": {"Stop": [OTHER_HOOK]}}
    path.write_text(json.dumps(original))
    install_hooks(path)
    settings = json.loads(path.read_text())
    assert settings["model"] == "opus"
    assert "python3 my_own_hook.py" in commands(settings, "Stop")
    backups = list(tmp_path.glob("settings.json.speakback-bak-*"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text()) == original


def test_install_is_idempotent(tmp_path):
    path = tmp_path / "settings.json"
    install_hooks(path)
    assert install_hooks(path) == []
    settings = json.loads(path.read_text())
    assert commands(settings, "Stop").count("speakback hook Stop") == 1


def test_invalid_json_is_refused_and_file_untouched(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    with pytest.raises(SettingsError):
        install_hooks(path)
    assert path.read_text() == "{not json"
    assert list(tmp_path.glob("*.speakback-bak-*")) == []


def test_non_object_hooks_section_is_refused(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hooks": []}))
    with pytest.raises(SettingsError):
        install_hooks(path)


def test_uninstall_removes_only_speakback_entries(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hooks": {"Stop": [OTHER_HOOK]}}))
    install_hooks(path)
    remove_hooks(path)
    settings = json.loads(path.read_text())
    assert commands(settings, "Stop") == ["python3 my_own_hook.py"]
    assert "SessionStart" not in settings["hooks"]


def test_uninstall_on_missing_file_changes_nothing(tmp_path):
    assert remove_hooks(tmp_path / "settings.json") == []
    assert not (tmp_path / "settings.json").exists()


def test_install_through_a_symlink_keeps_the_symlink(tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text(json.dumps({"model": "opus"}))
    link = tmp_path / "settings.json"
    link.symlink_to(real)
    install_hooks(link)
    assert link.is_symlink()
    assert "Stop" in json.loads(real.read_text())["hooks"]


def test_install_keeps_the_file_mode(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{}")
    path.chmod(0o640)
    install_hooks(path)
    assert path.stat().st_mode & 0o777 == 0o640


def test_install_writes_the_absolute_executable_path(tmp_path):
    path = tmp_path / "settings.json"
    install_hooks(path, exe=Path("/opt/my tools/speakback"))
    assert "'/opt/my tools/speakback' hook Stop" in commands(json.loads(path.read_text()), "Stop")


def test_reinstall_with_a_moved_executable_replaces_the_old_entry(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"hooks": {"Stop": [OTHER_HOOK]}}))
    install_hooks(path, exe=Path("/old/bin/speakback"))
    install_hooks(path, exe=Path("/new/bin/speakback"))
    stop = commands(json.loads(path.read_text()), "Stop")
    assert stop == ["python3 my_own_hook.py", "/new/bin/speakback hook Stop"]
    remove_hooks(path)
    assert commands(json.loads(path.read_text()), "Stop") == ["python3 my_own_hook.py"]
