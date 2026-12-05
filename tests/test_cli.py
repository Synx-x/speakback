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
    monkeypatch.setattr(daemon.Daemon, "__init__", lambda self, engine, player, lifecycle=None, fallback=None, resolve=None, history=None, badges=None: None)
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


def test_status_json_carries_every_setting_the_panel_edits(capsys, tmp_path, monkeypatch):
    import json

    from speakback import cli, config

    config.config_path().parent.mkdir(parents=True, exist_ok=True)
    config.config_path().with_name("voices.toml").write_text("[warm]\naf_heart = 1\n")
    cli.main(["status", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["progress"] is True
    assert data["chars"] == 320
    assert data["profiles"] == ["warm"]
    assert data["progress_sentences"] == 1
    assert data["questions"] is True
    assert isinstance(data["voices"], dict)


def test_say_and_stop_report_a_missing_daemon(capsys, monkeypatch):
    from speakback import cli, protocol

    def down(command, timeout=1.0):
        raise protocol.DaemonUnavailable("no daemon")

    monkeypatch.setattr(protocol, "send", down)
    assert cli.main(["say", "hello"]) == 1
    assert cli.main(["stop"]) == 1
    assert capsys.readouterr().out.count("not running") == 2


def test_status_json_with_a_session_adds_its_clips(capsys, monkeypatch):
    import json

    from speakback import cli, protocol

    sent = []

    def fake(command, timeout=1.0):
        sent.append(command)
        if command["cmd"] == "history":
            return {"ok": True, "clips": [{"id": "c1", "session": command["session"]}]}
        return {"ok": True, "speaking": None, "last": None, "queued": 0, "paused": None}

    monkeypatch.setattr(protocol, "send", fake)
    cli.main(["status", "--json", "--session", "s1"])
    data = json.loads(capsys.readouterr().out)
    assert data["clips"] == [{"id": "c1", "session": "s1"}]
    cli.main(["status", "--json"])
    assert "clips" not in json.loads(capsys.readouterr().out)


def test_playback_commands_reach_the_daemon(capsys, monkeypatch):
    from speakback import cli, protocol

    sent = []

    def fake(command, timeout=1.0):
        sent.append(command)
        return {"ok": command["cmd"] != "resume", "error": "nothing paused"}

    monkeypatch.setattr(protocol, "send", fake)
    assert cli.main(["play", "c1", "--follow", "--at", "2.5"]) == 0
    assert cli.main(["pause"]) == 0
    assert cli.main(["resume"]) == 2
    assert cli.main(["forget", "c1"]) == 0
    assert cli.main(["regen", "c1"]) == 0
    assert sent[0] == {"cmd": "play", "id": "c1", "follow": True, "at": 2.5}
    assert [c["cmd"] for c in sent] == ["play", "pause", "resume", "forget", "regen"]
    assert sent[-1]["engine"] == "kokoro" and "speed" in sent[-1]
    assert "nothing paused" in capsys.readouterr().err
