import socket
import stat
import threading
import time

import pytest

from speakback import protocol


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    return tmp_path


def start_server(handler):
    stop = threading.Event()
    path = protocol.socket_path()
    thread = threading.Thread(
        target=protocol.serve_forever, args=(path, handler, stop), daemon=True
    )
    thread.start()
    for _ in range(200):
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.connect(str(path))
            break
        except OSError:
            time.sleep(0.01)
        finally:
            probe.close()
    return stop, thread


def test_send_returns_the_handler_reply(runtime):
    stop, thread = start_server(lambda cmd: {"ok": True, "echo": cmd})
    try:
        reply = protocol.send({"cmd": "status"})
        assert reply == {"ok": True, "echo": {"cmd": "status"}}
    finally:
        stop.set()
        thread.join(2)


def test_send_raises_fast_when_no_daemon_answers(runtime):
    start = time.monotonic()
    with pytest.raises(protocol.DaemonUnavailable):
        protocol.send({"cmd": "status"})
    assert time.monotonic() - start < 1.0


def test_socket_file_mode_is_owner_only(runtime):
    stop, thread = start_server(lambda cmd: {"ok": True})
    try:
        mode = stat.S_IMODE(protocol.socket_path().stat().st_mode)
        assert mode == 0o600
    finally:
        stop.set()
        thread.join(2)


def test_stale_socket_file_is_replaced(runtime):
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(str(protocol.socket_path()))
    stale.close()
    stop, thread = start_server(lambda cmd: {"ok": True})
    try:
        assert protocol.send({"cmd": "status"}) == {"ok": True}
    finally:
        stop.set()
        thread.join(2)


def test_second_daemon_refuses_to_replace_a_live_socket(runtime):
    stop, thread = start_server(lambda cmd: {"ok": True})
    try:
        with pytest.raises(protocol.DaemonAlreadyRunning):
            protocol.serve_forever(
                protocol.socket_path(), lambda cmd: {}, threading.Event()
            )
    finally:
        stop.set()
        thread.join(2)
