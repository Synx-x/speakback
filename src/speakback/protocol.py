"""JSON-lines protocol over a Unix socket between hooks and the daemon."""
import json
import os
import socket
import threading
from pathlib import Path
from typing import Callable


class DaemonUnavailable(Exception):
    """No daemon answered on the socket."""


class DaemonAlreadyRunning(Exception):
    """A live daemon already owns the socket."""


def socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(runtime) / "speakback.sock"


def send(command: dict, timeout: float = 1.0) -> dict:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(str(socket_path()))
        client.sendall(json.dumps(command).encode() + b"\n")
        reply = client.makefile("rb").readline()
        return json.loads(reply)
    except (OSError, ValueError) as exc:
        raise DaemonUnavailable(str(exc)) from exc
    finally:
        client.close()


def _remove_stale_socket(path: Path) -> None:
    if not path.exists():
        return
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(str(path))
    except OSError:
        path.unlink()
    else:
        raise DaemonAlreadyRunning(str(path))
    finally:
        probe.close()


def serve_forever(
    path: Path, handler: Callable[[dict], dict], stop: threading.Event
) -> None:
    _remove_stale_socket(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    os.chmod(path, 0o600)
    server.listen(8)
    server.settimeout(0.2)
    try:
        while not stop.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(1.0)
                try:
                    line = conn.makefile("rb").readline()
                    if not line:
                        continue
                    reply = handler(json.loads(line))
                except Exception as exc:
                    reply = {"ok": False, "error": str(exc)}
                try:
                    conn.sendall(json.dumps(reply).encode() + b"\n")
                except OSError:
                    pass
    finally:
        server.close()
        if path.exists():
            path.unlink()
