"""Find engines and voice packs that other packages register through entry points.

An engine plugin registers a class or factory in the `speakback.engines` group.
A voice pack registers a function returning {engine_name: [voice, ...]} in `speakback.voices`.
"""
import logging
from importlib.metadata import entry_points

from speakback.engines.base import Engine
from speakback.engines.kokoro import KokoroEngine

logger = logging.getLogger("speakback.plugins")


def _load_group(group: str) -> dict:
    loaded = {}
    for point in entry_points(group=group):
        try:
            loaded[point.name] = point.load()
        except Exception as exc:
            logger.warning("skipping plugin %s in %s: %s", point.name, group, exc)
    return loaded


def discover_engines() -> dict[str, Engine]:
    engines: dict[str, Engine] = {"kokoro": KokoroEngine()}
    for name, factory in _load_group("speakback.engines").items():
        try:
            engines[name] = factory()
        except Exception as exc:
            logger.warning("skipping engine %s: %s", name, exc)
    return engines


def discover_voices() -> dict[str, list[str]]:
    voices: dict[str, list[str]] = {}
    for name, provider in _load_group("speakback.voices").items():
        try:
            for engine, names in provider().items():
                voices.setdefault(engine, []).extend(names)
        except Exception as exc:
            logger.warning("skipping voice pack %s: %s", name, exc)
    return voices


def select_engine(name: str | None) -> Engine:
    engines = discover_engines()
    chosen = engines.get(name or "kokoro")
    if chosen is None:
        logger.warning("engine %s not installed, using kokoro", name)
        return engines["kokoro"]
    ok, reason = chosen.available()
    if not ok and chosen is not engines["kokoro"]:
        logger.warning("engine %s unavailable (%s), using kokoro", name, reason)
        return engines["kokoro"]
    return chosen
