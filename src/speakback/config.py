"""User settings in config.toml, read fresh on every use so changes apply at once."""
import json
import os
import tempfile
import tomllib
from pathlib import Path

DEFAULTS = {
    "muted": False,
    "muted_projects": [],
    "engine": "kokoro",
    "voice": "",
    "sentences": 3,
    "chars": 320,
    "speed": 1.0,
    "band": "auto",
    "progress": True,
    "progress_sentences": 1,
    "questions": True,
    "follow": True,
}

BAND_MODES = ("auto", "on", "off")


class ConfigError(Exception):
    """A setting is unknown or out of range."""


def config_path() -> Path:
    home = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(home) / "speakback" / "config.toml"


def load() -> tuple[dict, str | None]:
    values = {**DEFAULTS, "muted_projects": []}
    path = config_path()
    if not path.exists():
        return values, None
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return values, f"{path}: {exc}"
    for key, default in DEFAULTS.items():
        if key in data and _same_kind(data[key], default):
            values[key] = data[key]
    values["speed"] = float(values["speed"])
    return values, None


def _same_kind(value, default) -> bool:
    if isinstance(default, bool) or isinstance(value, bool):
        return isinstance(value, bool) and isinstance(default, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float))
    return isinstance(value, type(default))


def _validate(key: str, raw: str):
    if key not in DEFAULTS or key == "muted_projects":
        raise ConfigError(f"unknown setting: {key}. Settings: {', '.join(k for k in DEFAULTS if k != 'muted_projects')}")
    default = DEFAULTS[key]
    try:
        if isinstance(default, bool):
            if raw.lower() not in ("true", "false", "on", "off", "yes", "no"):
                raise ValueError(raw)
            return raw.lower() in ("true", "on", "yes")
        if isinstance(default, int):
            value = int(raw)
            limits = {"sentences": (1, 20), "chars": (40, 2000), "progress_sentences": (0, 20)}[key]
        elif isinstance(default, float):
            value = float(raw)
            limits = (0.5, 2.0)
        else:
            if key == "band" and raw not in BAND_MODES:
                raise ConfigError(f"band must be one of: {', '.join(BAND_MODES)}")
            return raw
    except ValueError as exc:
        raise ConfigError(f"{key}: not a valid value: {raw}") from exc
    if not limits[0] <= value <= limits[1]:
        raise ConfigError(f"{key} must be between {limits[0]} and {limits[1]}")
    return value


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def _save(values: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(f"{key} = {_toml_value(values[key])}\n" for key in DEFAULTS)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".toml")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def _editable() -> dict:
    values, error = load()
    if error:
        raise ConfigError(f"fix or remove the config file first: {error}")
    return values


def set_value(key: str, raw: str) -> dict:
    value = _validate(key, raw)
    values = _editable()
    values[key] = value
    _save(values)
    return values


def _resolved(project: Path) -> str:
    return str(Path(project).expanduser().resolve())


def mute(project: Path | None) -> dict:
    values = _editable()
    if project is None:
        values["muted"] = True
    elif _resolved(project) not in values["muted_projects"]:
        values["muted_projects"].append(_resolved(project))
    _save(values)
    return values


def unmute(project: Path | None) -> dict:
    values = _editable()
    if project is None:
        values["muted"] = False
    else:
        values["muted_projects"] = [p for p in values["muted_projects"] if p != _resolved(project)]
    _save(values)
    return values


def is_muted(values: dict, cwd: str) -> bool:
    if values.get("muted"):
        return True
    if not cwd:
        return False
    here = Path(cwd).expanduser().resolve()
    return any(here.is_relative_to(Path(p)) for p in values.get("muted_projects", []))
