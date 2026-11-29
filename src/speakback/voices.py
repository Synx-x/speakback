"""Voice blends: mix stock Kokoro voices by weight, inline or as a named profile.

A voice setting is one of three things:

- a stock voice name, such as af_heart
- an inline blend, such as af_bella:0.5,af_heart:0.25,af_nicole:0.25
- the name of a profile in voices.toml, beside config.toml

voices.toml holds one table per profile:

    [crisp_warm_blend]
    af_bella = 0.5
    af_heart = 0.25
    af_nicole = 0.25

Weights are scaled so they sum to 1, so any positive numbers work.
"""
import tomllib
from pathlib import Path

from speakback.config import config_path


class VoiceError(Exception):
    """A voice setting names an unknown voice or holds a bad weight."""


def profiles_path() -> Path:
    return config_path().with_name("voices.toml")


def load_profiles() -> dict[str, dict[str, float]]:
    path = profiles_path()
    if not path.exists():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise VoiceError(f"{path}: {exc}") from exc
    profiles = {}
    for name, table in data.items():
        if not isinstance(table, dict):
            raise VoiceError(f"{path}: profile {name} must be a table of voice = weight")
        profiles[name] = table
    return profiles


def parse_inline(spec: str) -> dict[str, float]:
    weights: dict[str, float] = {}
    for part in spec.split(","):
        name, sep, raw = part.strip().partition(":")
        if not name:
            raise VoiceError(f"empty voice name in blend: {spec}")
        try:
            weight = float(raw) if sep else 1.0
        except ValueError as exc:
            raise VoiceError(f"bad weight for {name}: {raw}") from exc
        weights[name] = weights.get(name, 0.0) + weight
    return weights


def normalise(weights: dict, label: str) -> list[tuple[str, float]]:
    pairs = []
    for name, weight in weights.items():
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight < 0:
            raise VoiceError(f"{label}: weight for {name} must be a number of 0 or more")
        if weight > 0:
            pairs.append((name, float(weight)))
    total = sum(w for _, w in pairs)
    if total <= 0:
        raise VoiceError(f"{label}: weights must add up to more than 0")
    return [(name, w / total) for name, w in pairs]


def resolve(voice: str | None) -> str | list[tuple[str, float]] | None:
    """Return None for the default, a stock name, or (name, weight) pairs summing to 1."""
    if not voice:
        return None
    profiles = load_profiles()
    if voice in profiles:
        return normalise(profiles[voice], f"profile {voice}")
    if ":" in voice or "," in voice:
        return normalise(parse_inline(voice), f"blend {voice}")
    return voice


def check_names(resolved, known: list[str]) -> None:
    names = [resolved] if isinstance(resolved, str) else [n for n, _ in resolved or []]
    unknown = [n for n in names if n not in known]
    if unknown:
        raise VoiceError(f"unknown voice: {', '.join(unknown)}. Stock voices: {', '.join(sorted(known))}")
