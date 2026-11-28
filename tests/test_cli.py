from speakback.cli import main


def test_each_subcommand_parses():
    for name in ["install", "repair", "doctor", "run", "status", "uninstall"]:
        assert main([name]) == 0
    assert main(["hook", "Stop"]) == 0
