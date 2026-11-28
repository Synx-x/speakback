from speakback.lifecycle import Lifecycle


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_daemon_stays_alive_while_another_session_runs():
    lc = Lifecycle(lambda: [42], grace=0, clock=FakeClock())
    lc.session_start("a")
    lc.session_start("b")
    lc.session_end("a")
    assert lc.should_exit() is False


def test_daemon_exits_when_no_session_and_no_claude_process():
    lc = Lifecycle(lambda: [], grace=0, clock=FakeClock())
    lc.session_start("a")
    lc.session_end("a")
    assert lc.should_exit() is True


def test_running_claude_process_keeps_daemon_alive():
    lc = Lifecycle(lambda: [1234], grace=0, clock=FakeClock())
    assert lc.should_exit() is False


def test_grace_period_delays_exit():
    clock = FakeClock()
    lc = Lifecycle(lambda: [], grace=60, clock=clock)
    lc.session_start("a")
    lc.session_end("a")
    assert lc.should_exit() is False
    clock.now = 61
    assert lc.should_exit() is True


def test_ending_an_unknown_session_is_harmless():
    lc = Lifecycle(lambda: [], grace=0, clock=FakeClock())
    lc.session_end("never-started")
    assert lc.should_exit() is True


def fake_proc(tmp_path, procs):
    for pid, (comm, argv) in procs.items():
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "comm").write_text(comm + "\n")
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (tmp_path / "self").mkdir()
    return tmp_path


def test_list_agent_pids_finds_native_and_npm_claude(tmp_path):
    from speakback.lifecycle import list_agent_pids

    root = fake_proc(tmp_path, {
        100: ("2.1.330", ["claude", "--resume", "abc"]),
        200: ("node", ["node", "/usr/lib/node_modules/@anthropic-ai/claude-code/cli.js"]),
        300: ("python", ["python3", "claude_notes.py"]),
        400: ("bash", ["bash"]),
    })
    assert sorted(list_agent_pids(proc_root=root)) == [100, 200]


def test_crashed_session_without_session_end_still_lets_daemon_exit():
    clock = FakeClock()
    lc = Lifecycle(lambda: [], grace=60, clock=clock)
    lc.session_start("crashed")
    assert lc.should_exit() is False
    clock.now = 61
    assert lc.should_exit() is True
