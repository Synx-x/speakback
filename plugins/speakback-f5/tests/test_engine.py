import json
import socket
import struct
import subprocess
import threading
from importlib.metadata import entry_points

import pytest

from speakback_f5.engine import F5Engine


def smi(total_mib):
    def run(argv, **kwargs):
        if total_mib is None:
            raise FileNotFoundError("nvidia-smi")
        return subprocess.CompletedProcess(argv, 0, stdout=f"{total_mib}\n", stderr="")

    return run


@pytest.fixture
def voices(tmp_path):
    folder = tmp_path / "voices"
    folder.mkdir()
    (folder / "maria.wav").write_bytes(b"RIFF")
    (folder / "maria.txt").write_text("Hello there, this is Maria.")
    (folder / "orphan.wav").write_bytes(b"RIFF")
    return folder


def engine(tmp_path, voices, total_mib=4096, server=True):
    eng = F5Engine(
        voices_dir=voices,
        sock_path=tmp_path / "f5.sock",
        out_dir=tmp_path / "out",
        run=smi(total_mib),
    )
    if server:
        eng.sock_path.touch()
    return eng


def test_unavailable_without_nvidia_smi(tmp_path, voices):
    ok, reason = engine(tmp_path, voices, total_mib=None).available()
    assert ok is False
    assert "NVIDIA" in reason


def test_unavailable_with_3_gb(tmp_path, voices):
    assert engine(tmp_path, voices, total_mib=3072).available()[0] is False


def test_available_with_4_gb_and_a_voice(tmp_path, voices):
    assert engine(tmp_path, voices, total_mib=4096).available() == (True, "")


def test_unavailable_without_any_complete_voice(tmp_path):
    empty = tmp_path / "none"
    empty.mkdir()
    ok, reason = engine(tmp_path, empty).available()
    assert ok is False
    assert "voice" in reason


def test_voices_lists_only_clips_with_transcripts(tmp_path, voices):
    assert engine(tmp_path, voices).voices() == ["maria"]


def fake_server(path, reply_status=b"\x00", body=b"WAVDATA"):
    seen = {}
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def serve():
        conn, _ = server.accept()
        with conn:
            size = struct.unpack(">I", conn.recv(4))[0]
            data = b""
            while len(data) < size:
                data += conn.recv(size - len(data))
            seen.update(json.loads(data))
            payload = reply_status + body
            conn.sendall(struct.pack(">I", len(payload)) + payload)
        server.close()

    threading.Thread(target=serve, daemon=True).start()
    return seen


def test_synthesize_sends_reference_and_writes_wav(tmp_path, voices):
    eng = engine(tmp_path, voices, server=False)
    seen = fake_server(eng.sock_path)
    wav = eng.synthesize("Speak this.", "maria")
    assert wav.read_bytes() == b"WAVDATA"
    assert seen == {
        "text": "Speak this.",
        "ref_audio": str(voices / "maria.wav"),
        "ref_text": "Hello there, this is Maria.",
    }


def test_synthesize_raises_on_server_error(tmp_path, voices):
    eng = engine(tmp_path, voices, server=False)
    fake_server(eng.sock_path, reply_status=b"\x01", body=b"out of memory")
    with pytest.raises(RuntimeError, match="out of memory"):
        eng.synthesize("Speak this.", None)


def test_synthesize_never_touches_reference_clips(tmp_path, voices):
    eng = engine(tmp_path, voices, server=False)
    fake_server(eng.sock_path)
    eng.synthesize("Speak this.", "maria")
    assert (voices / "maria.wav").read_bytes() == b"RIFF"


def test_plugin_is_registered_as_f5():
    names = [p.name for p in entry_points(group="speakback.engines")]
    assert "f5" in names


def test_unavailable_when_the_f5_server_socket_is_missing(tmp_path, voices):
    eng = engine(tmp_path, voices, server=False)
    ok, reason = eng.available(require_server=True)
    assert ok is False
    assert "speakback-f5-server" in reason
