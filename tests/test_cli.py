from speakback.cli import main


def test_each_subcommand_parses(monkeypatch):
    import io

    from speakback import cli

    monkeypatch.setattr(cli, "_run_daemon", lambda: 0)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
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
