"""The systemd user unit that runs the speakback daemon."""
import os
from pathlib import Path

UNIT_NAME = "speakback.service"


def unit_dir() -> Path:
    config = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(config) / "systemd" / "user"


def render_unit(exe: Path) -> str:
    return (
        "[Unit]\n"
        "Description=speakback: speak Claude Code replies aloud\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={exe} run\n"
        "Restart=on-failure\n"
        "RestartSec=3\n"
        "Environment=PYTHONUNBUFFERED=1\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def install_unit(exe: Path) -> Path:
    path = unit_dir() / UNIT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_unit(exe), encoding="utf-8")
    return path
