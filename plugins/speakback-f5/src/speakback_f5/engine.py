"""F5-TTS voice cloning engine. It talks to a running F5 server over a Unix socket."""
import json
import os
import socket
import struct
import subprocess
import tempfile
import uuid
from pathlib import Path

MIN_GPU_MIB = 4096
AUDIO_SUFFIXES = (".wav", ".mp3", ".flac", ".ogg")


def _default_voices_dir() -> Path:
    data = os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
    return Path(os.environ.get("SPEAKBACK_VOICES", Path(data) / "speakback" / "voices"))


def _default_sock() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return Path(runtime) / "f5-tts.sock"


def _recv_exact(conn: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = conn.recv(min(65536, size - len(data)))
        if not chunk:
            raise ConnectionError("F5 server closed the connection early")
        data += chunk
    return data


class F5Engine:
    name = "f5"

    def __init__(self, voices_dir=None, sock_path=None, out_dir=None, run=subprocess.run):
        self.voices_dir = Path(voices_dir) if voices_dir else _default_voices_dir()
        self.sock_path = Path(sock_path) if sock_path else _default_sock()
        runtime = os.environ.get("XDG_RUNTIME_DIR", tempfile.gettempdir())
        self.out_dir = Path(out_dir) if out_dir else Path(runtime) / "speakback-audio"
        self._run = run

    def _gpu_mib(self) -> int | None:
        try:
            result = self._run(
                ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5, check=False,
            )
            return max(int(line) for line in result.stdout.split() if line.strip().isdigit())
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def voices(self) -> list[str]:
        if not self.voices_dir.is_dir():
            return []
        return sorted(
            clip.stem
            for clip in self.voices_dir.iterdir()
            if clip.suffix in AUDIO_SUFFIXES and clip.with_suffix(".txt").is_file()
        )

    def available(self, require_server: bool = True) -> tuple[bool, str]:
        if require_server and not self.sock_path.exists():
            return False, f"F5 server not running: no socket at {self.sock_path}. Start speakback-f5-server"
        mib = self._gpu_mib()
        if mib is None:
            return False, "no NVIDIA GPU found (nvidia-smi missing or failed)"
        if mib < MIN_GPU_MIB:
            return False, f"NVIDIA GPU has {mib} MiB, F5 needs at least {MIN_GPU_MIB} MiB"
        if not self.voices():
            return False, f"no voice clip with a transcript in {self.voices_dir}"
        return True, ""

    def _reference(self, voice: str | None) -> tuple[Path, str]:
        names = self.voices()
        if not names:
            raise RuntimeError(f"no voice clip with a transcript in {self.voices_dir}")
        name = voice if voice in names else names[0]
        clip = next(self.voices_dir / f"{name}{s}" for s in AUDIO_SUFFIXES if (self.voices_dir / f"{name}{s}").is_file())
        return clip, clip.with_suffix(".txt").read_text(encoding="utf-8").strip()

    def synthesize(self, text: str, voice: str | None, speed: float = 1.0) -> Path:
        clip, transcript = self._reference(voice)
        request = json.dumps({"text": text, "ref_audio": str(clip), "ref_text": transcript}).encode()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(180)
            conn.connect(str(self.sock_path))
            conn.sendall(struct.pack(">I", len(request)) + request)
            size = struct.unpack(">I", _recv_exact(conn, 4))[0]
            payload = _recv_exact(conn, size)
        if payload[:1] != b"\x00":
            raise RuntimeError(f"F5 server error: {payload[1:].decode(errors='replace')}")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{uuid.uuid4().hex}.wav"
        path.write_bytes(payload[1:])
        return path
