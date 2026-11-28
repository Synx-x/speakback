from speakback.lifecycle import Lifecycle


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_daemon_stays_alive_while_another_session_runs():
    lc = Lifecycle(lambda: [], grace=0, clock=FakeClock())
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
