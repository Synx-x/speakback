#!/usr/bin/env python3
"""
F5-TTS persistent socket server.

Loads the model once at startup; keeps it hot in VRAM.
Accepts synthesis requests over a Unix socket, returns raw WAV bytes.

Protocol (length-prefixed):
  Request:  4-byte big-endian uint32 (JSON length) + UTF-8 JSON
            {"text": "...", "ref_audio": "...", "ref_text": "..."}
  Response: 4-byte big-endian uint32 (payload length) + payload
            On success: b"\x00" + raw WAV bytes (soundfile float32, 24kHz mono)
            On error:   b"\x01" + UTF-8 error message
"""

import io
import json
import logging
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from omegaconf import OmegaConf
from importlib.resources import files
from cached_path import cached_path

from f5_tts.infer.utils_infer import (
    load_model,
    load_vocoder,
    infer_process,
    preprocess_ref_audio_text,
)
from f5_tts.model import DiT
import f5_tts.infer.utils_infer as _utils_infer
from concurrent.futures import ThreadPoolExecutor as _ThreadPoolExecutor
from functools import partial as _partial

# infer_batch_process runs a long text's chunks on threads that share one model, and the model
# keeps a single text-embedding cache. Parallel chunks overwrite each other's cache, and a crash
# leaves a stale one that breaks every later request. One worker keeps the chunks in turn.
_utils_infer.ThreadPoolExecutor = _partial(_ThreadPoolExecutor, max_workers=1)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    stream=sys.stderr,
)
log = logging.getLogger("f5-server")

SOCK_PATH  = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "f5-tts.sock"
DEVICE     = "cuda"   # GPU; coordinates with Kokoro via lazy load + idle eviction
MODEL_NAME = "F5TTS_v1_Base"
IDLE_UNLOAD_SECS = 60  # unload from VRAM after this many seconds idle

# ---------------------------------------------------------------------------
# Lazy model state — loaded on first request, evicted after idle timeout
# ---------------------------------------------------------------------------

_model    = None
_vocoder  = None
_model_lock  = threading.Lock()
_last_used   = 0.0


def _load_once():
    """Load vocoder + model onto GPU. Caller must hold _model_lock."""
    global _model, _vocoder
    log.info("Loading vocoder on %s…", DEVICE)
    _vocoder = load_vocoder(vocoder_name="vocos", device=DEVICE)

    log.info("Loading F5-TTS model…")
    model_cfg_path = str(files("f5_tts").joinpath(f"configs/{MODEL_NAME}.yaml"))
    cfg = OmegaConf.load(model_cfg_path)
    ckpt_file = str(cached_path(
        f"hf://SWivid/F5-TTS/{MODEL_NAME}/model_1250000.safetensors"
    ))
    _model = load_model(
        DiT, cfg.model.arch, ckpt_file,
        mel_spec_type="vocos", vocab_file="", device=DEVICE,
    )
    log.info("Model ready on %s", DEVICE)


def _get_model():
    """Return (model, vocoder), loading lazily if necessary."""
    global _last_used
    with _model_lock:
        if _model is None:
            _load_once()
        _last_used = time.time()
        return _model, _vocoder


def _idle_unloader():
    """Background thread: evict model from VRAM after IDLE_UNLOAD_SECS of no requests."""
    import gc
    while True:
        time.sleep(10)
        with _model_lock:
            global _model, _vocoder
            if _model is not None and (time.time() - _last_used) > IDLE_UNLOAD_SECS:
                log.info("Idle timeout — unloading F5-TTS from GPU")
                del _model, _vocoder
                _model = None
                _vocoder = None
                gc.collect()
                try:
                    import torch
                    torch.cuda.empty_cache()
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Request handling
# ---------------------------------------------------------------------------

def _recv_msg(conn: socket.socket) -> bytes | None:
    header = b""
    while len(header) < 4:
        chunk = conn.recv(4 - len(header))
        if not chunk:
            return None
        header += chunk
    length = struct.unpack(">I", header)[0]
    data = b""
    while len(data) < length:
        chunk = conn.recv(min(65536, length - len(data)))
        if not chunk:
            return None
        data += chunk
    return data


def _send_msg(conn: socket.socket, payload: bytes) -> None:
    header = struct.pack(">I", len(payload))
    conn.sendall(header + payload)


def _handle(conn: socket.socket, lock: threading.Lock) -> None:
    try:
        raw = _recv_msg(conn)
        if raw is None:
            return
        req = json.loads(raw.decode())
        text      = req["text"]
        ref_audio = req["ref_audio"]
        ref_text  = req["ref_text"]

        # Preprocess reference (normalise audio, strip silence)
        ref_audio_proc, ref_text_proc = preprocess_ref_audio_text(ref_audio, ref_text, show_info=log.debug)

        class _NoProgress:
            """Minimal mock of a gradio/tqdm progress object."""
            def tqdm(self, iterable, *a, **kw):
                return iterable

        with lock:  # one GPU job at a time
            model, vocoder = _get_model()
            # A request that failed part way leaves its text embedding cached: start clean.
            model.transformer.clear_cache()
            audio_np, sr, _ = infer_process(
                ref_audio_proc, ref_text_proc, text,
                model, vocoder,
                show_info=log.debug,
                progress=_NoProgress(),
            )

        if audio_np is None:
            _send_msg(conn, b"\x01" + b"infer_process returned None")
            return

        # Encode as WAV in memory
        buf = io.BytesIO()
        sf.write(buf, audio_np, sr, format="WAV", subtype="FLOAT")
        _send_msg(conn, b"\x00" + buf.getvalue())
        log.info("Synthesised %d chars → %.2fs audio", len(text), len(audio_np) / sr)

    except Exception as exc:
        log.exception("Handler error")
        try:
            _send_msg(conn, b"\x01" + str(exc).encode())
        except Exception:
            pass
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    lock = threading.Lock()

    threading.Thread(target=_idle_unloader, daemon=True).start()

    SOCK_PATH.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(SOCK_PATH))
    srv.listen(8)
    log.info("Listening on %s", SOCK_PATH)

    try:
        while True:
            conn, _ = srv.accept()
            threading.Thread(
                target=_handle, args=(conn, lock),
                daemon=True,
            ).start()
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()
        SOCK_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
