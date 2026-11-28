from speakback.cli import main


def test_each_subcommand_parses(monkeypatch):
    import io

    from speakback import cli

    monkeypatch.setattr(cli, "_run_daemon", lambda: 0)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    from speakback import checks

    monkeypatch.setattr(checks, "repair", lambda c: 0)
    monkeypatch.setattr(checks, "doctor", lambda c: 0)
    monkeypatch.setattr(checks, "speak_test", lambda env: True)
    monkeypatch.setattr(checks, "uninstall", lambda env: [])
    monkeypatch.setattr(cli, "_status", lambda: 0)
    monkeypatch.setattr(cli, "_status_json", lambda: 0)
    for name in ["install", "repair", "doctor", "run", "status", "uninstall"]:
        assert main([name]) == 0
    assert main(["hook", "Stop"]) == 0


def test_hook_subcommand_reads_payload_from_stdin(monkeypatch):
    import io

    from speakback import cli

    seen = {}
    monkeypatch.setattr(cli, "run_hook", lambda event, payload: seen.update(event=event, payload=payload) or 0)
    monkeypatch.setattr("sys.stdin", io.StringIO('{"last_assistant_message": "Hi."}'))
    assert cli.main(["hook", "Stop"]) == 0
    assert seen == {"event": "Stop", "payload": {"last_assistant_message": "Hi."}}


def test_hook_subcommand_survives_bad_stdin(monkeypatch):
    import io

    from speakback import cli

    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert cli.main(["hook", "Stop"]) == 0


def test_install_runs_repair_then_speak_test(monkeypatch):
    from speakback import checks, cli

    order = []
    monkeypatch.setattr(checks, "repair", lambda c: order.append("repair") or 0)
    monkeypatch.setattr(checks, "speak_test", lambda env: order.append("speak") or True)
    assert cli.main(["install"]) == 0
    assert order == ["repair", "speak"]


def test_install_skips_speak_test_and_fails_when_repair_fails(monkeypatch):
    from speakback import checks, cli

    order = []
    monkeypatch.setattr(checks, "repair", lambda c: order.append("repair") or 1)
    monkeypatch.setattr(checks, "speak_test", lambda env: order.append("speak") or True)
    assert cli.main(["install"]) == 1
    assert order == ["repair"]


def test_doctor_exit_code_comes_from_checks(monkeypatch):
    from speakback import checks, cli

    monkeypatch.setattr(checks, "doctor", lambda c: 1)
    assert cli.main(["doctor"]) == 1


def test_run_uses_the_engine_named_in_speakback_engine(monkeypatch):
    from speakback import cli, daemon, plugins

    chosen = {}
    monkeypatch.setenv("SPEAKBACK_ENGINE", "f5")
    monkeypatch.setattr(plugins, "select_engine", lambda name: chosen.setdefault("name", name) and __import__("types").SimpleNamespace(name=name))
    monkeypatch.setattr(daemon, "serve_daemon", lambda d: chosen.setdefault("served", True))
    monkeypatch.setattr(daemon.Daemon, "__init__", lambda self, engine, player, lifecycle=None, fallback=None, resolve=None: None)
    assert cli._run_daemon() == 0
    assert chosen == {"name": "f5", "served": True}


def test_config_set_and_get(monkeypatch, tmp_path, capsys):
    from speakback import cli

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert cli.main(["config", "set", "speed", "1.5"]) == 0
    assert cli.main(["config", "get", "speed"]) == 0
    assert capsys.readouterr().out.strip().endswith("1.5")


def test_config_set_rejects_bad_value_with_exit_2(monkeypatch, tmp_path, capsys):
    from speakback import cli

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert cli.main(["config", "set", "speed", "9"]) == 2
    assert "between" in capsys.readouterr().err


def test_mute_here_mutes_the_current_directory(monkeypatch, tmp_path):
    from speakback import cli, config

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.chdir(tmp_path)
    assert cli.main(["mute", "--here"]) == 0
    assert config.is_muted(config.load()[0], str(tmp_path))
    assert cli.main(["unmute", "--here"]) == 0
    assert not config.is_muted(config.load()[0], str(tmp_path))


def test_status_json_when_daemon_down(monkeypatch, tmp_path, capsys):
    import json

    from speakback import cli, config

    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    config.mute(tmp_path)
    assert cli.main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert data["down"] is True
    assert data["muted_here"] is True
    assert data["config_error"] is None
    assert data["band"] == "auto"
