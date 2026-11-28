#!/usr/bin/env python3
"""Make F5-TTS read the reference clip with soundfile instead of torchaudio.

torchaudio 2.11 loads audio through torchcodec, which needs libnppicc.so.13.
Arch Linux does not package that library, so the stock call fails. The patch
changes only the reference-clip load in infer_process. Run it again after
any f5-tts upgrade. It exits 0 when the file is already patched.

Usage: patch_f5_torchcodec.py <f5 venv dir>
"""
from __future__ import annotations

import sys
from pathlib import Path

STOCK = "    audio, sr = torchaudio.load(ref_audio)\n"
PATCHED = (
    "    import soundfile as _sf, torch as _torch\n"
    "    _audio_np, sr = _sf.read(ref_audio, always_2d=True)\n"
    "    audio = _torch.from_numpy(_audio_np.T).float()\n"
)


def main() -> int:
    venv = Path(sys.argv[1]).expanduser()
    matches = sorted(venv.glob("lib/python3*/site-packages/f5_tts/infer/utils_infer.py"))
    if len(matches) != 1:
        print(f"expected one utils_infer.py under {venv}, found {len(matches)}", file=sys.stderr)
        return 1
    target = matches[0]
    text = target.read_text()
    if PATCHED in text:
        print(f"already patched: {target}")
        return 0
    if text.count(STOCK) != 1:
        print(f"stock line not found once in {target}. Patch it by hand.", file=sys.stderr)
        return 1
    target.write_text(text.replace(STOCK, PATCHED))
    print(f"patched: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
