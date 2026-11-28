#!/usr/bin/env bash
# Install the built wheel into a throwaway HOME with no GPU and check that it works.
# It uses the real Kokoro download and a null audio sink. It never touches the real HOME.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d /tmp/speakback-clean-room.XXXX)"
trap 'rm -r "$work"' EXIT

export HOME="$work/home"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_DATA_HOME="$HOME/.local/share"
export XDG_RUNTIME_DIR="$work/run"
export UV_TOOL_DIR="$work/tools"
export UV_TOOL_BIN_DIR="$HOME/.local/bin"
export CUDA_VISIBLE_DEVICES=""
export PATH="$UV_TOOL_BIN_DIR:$PATH"
export MPV_HOME="$work/mpv"
mkdir -p "$HOME/.claude" "$XDG_RUNTIME_DIR" "$MPV_HOME"
chmod 700 "$XDG_RUNTIME_DIR"
echo "ao=null" > "$MPV_HOME/mpv.conf"

if [[ -n "${SPEAKBACK_MODEL_CACHE:-}" ]]; then
    mkdir -p "$XDG_DATA_HOME/speakback"
    cp -r "$SPEAKBACK_MODEL_CACHE" "$XDG_DATA_HOME/speakback/models"
fi

(cd "$repo" && uv build --wheel --out-dir "$work/dist" >/dev/null)
uv tool install "$work"/dist/speakback-*.whl >/dev/null

echo '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo other"}]}]}}' > "$HOME/.claude/settings.json"

# The clean room has no systemd user session of its own, so run the daemon directly.
speakback run > "$work/daemon.log" 2>&1 &
daemon=$!
trap 'kill $daemon 2>/dev/null || true; rm -r "$work"' EXIT

speakback install || true
speakback doctor | tee "$work/doctor.txt"

python3 - "$HOME/.claude/settings.json" <<'EOF'
import json, sys
hooks = json.load(open(sys.argv[1]))["hooks"]
cmds = [h["command"] for g in hooks["Stop"] for h in g["hooks"]]
assert "echo other" in cmds and any(c.endswith("speakback hook Stop") for c in cmds), cmds
print("settings merge kept the existing hook")
EOF

for check in "mpv on PATH" "speakback on PATH" "models verified" "Claude Code hooks registered" "daemon answering"; do
    grep -q "^\[ok\] $check" "$work/doctor.txt" || { echo "clean room: $check failed"; exit 1; }
done

echo '{"last_assistant_message": "The clean room test passed."}' | speakback hook Stop
sleep 1
speakback status
echo "clean room: ok"
