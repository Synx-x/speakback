from pathlib import Path

from speakback.unit import install_unit, render_unit


def test_unit_text_runs_speakback_run():
    text = render_unit(Path("/x/speakback"))
    assert "ExecStart=/x/speakback run" in text
    assert "Restart=on-failure" in text


def test_install_unit_writes_to_the_user_unit_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = install_unit(Path("/x/speakback"))
    assert path == tmp_path / "systemd/user/speakback.service"
    assert "ExecStart=/x/speakback run" in path.read_text()
