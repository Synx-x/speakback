"""Checksum-verified model downloads."""
import hashlib
import os
import urllib.request
from pathlib import Path

RELEASES = "https://github.com/thewh1teagle/kokoro-onnx/releases/download"

MODEL_FILES = {
    "kokoro-v0_19.onnx": (
        f"{RELEASES}/model-files/kokoro-v0_19.onnx",
        "dece567789190ebe987bd245d95c09d5ac86de28ff0c325c2e3faaf3de04442c",
    ),
    "voices.bin": (
        f"{RELEASES}/model-files-v1.0/voices-v1.0.bin",
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
}


class ModelError(Exception):
    """A model file could not be fetched or failed its checksum."""


def default_model_dir() -> Path:
    data = os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
    return Path(data) / "speakback" / "models"


def verify(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def ensure_model(dest: Path, url: str, sha256: str) -> Path:
    if verify(dest, sha256):
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, open(part, "wb") as out:
            for chunk in iter(lambda: resp.read(1 << 20), b""):
                out.write(chunk)
    except Exception as exc:
        part.unlink(missing_ok=True)
        raise ModelError(f"download failed for {dest.name}: {exc}") from exc
    if not verify(part, sha256):
        part.unlink(missing_ok=True)
        raise ModelError(f"checksum mismatch for {dest.name} from {url}")
    os.replace(part, dest)
    return dest
