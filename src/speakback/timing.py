"""When each word of a clip is spoken, estimated from the text and the clip's loudness.

The engines give no word timestamps. Each word gets a share of the speech span in
proportion to its syllables, and punctuation after a word adds a pause. The speech
span is the clip less the quiet at its start and end, read from its loudness levels.
"""
import re

# Seconds each loudness level covers, as the daemon measures them.
LEVEL_STEP = 0.05
# A level at or under this counts as quiet when the speech span is trimmed.
QUIET = 0.08
# Pause weight, in syllables, that punctuation after a word adds.
PAUSES = {",": 0.6, ";": 0.8, ":": 0.8, ".": 1.4, "!": 1.4, "?": 1.4, "…": 1.4}

_VOWELS = re.compile(r"[aeiouy]+")


def syllables(word: str) -> float:
    """A word's weight in syllables: vowel groups for letters, about one per digit."""
    letters = re.sub(r"[^a-z]", "", word.lower())
    digits = sum(ch.isdigit() for ch in word)
    groups = len(_VOWELS.findall(letters))
    if letters.endswith("e") and groups > 1 and not letters.endswith(("le", "ee")):
        groups -= 1
    # A short all-caps token such as "CLI", or one with no vowels such as "npm", is said letter by letter.
    bare = re.sub(r"[^A-Za-z]", "", word)
    if letters and (not groups or (bare.isupper() and len(bare) <= 5)):
        groups = len(letters)
    return float(max(1, groups + digits))


def _pause(word: str) -> float:
    tail = word.rstrip("\"')]}»”’")
    return PAUSES.get(tail[-1:], 0.0) if tail else 0.0


def speech_span(duration: float, levels: list[float] | None) -> tuple[float, float]:
    """Start and end, in seconds, of the part of a clip that holds speech."""
    if not levels:
        return 0.0, duration
    loud = [i for i, v in enumerate(levels) if v > QUIET]
    if not loud:
        return 0.0, duration
    start = loud[0] * LEVEL_STEP
    end = min(duration, (loud[-1] + 1) * LEVEL_STEP)
    return (start, end) if end > start else (0.0, duration)


def word_times(text: str, duration: float | None, levels: list[float] | None = None) -> list[list]:
    """Each word of `text` as `[word, start, end]`, in seconds from the clip's start."""
    words = text.split()
    if not words or not duration or duration <= 0:
        return []
    start, end = speech_span(duration, levels)
    weights = [syllables(w) for w in words]
    pauses = [_pause(w) for w in words[:-1]] + [0.0]
    total = sum(weights) + sum(pauses)
    per = (end - start) / total
    out, at = [], start
    for word, weight, pause in zip(words, weights, pauses):
        stop = at + weight * per
        out.append([word, round(at, 2), round(stop, 2)])
        at = stop + pause * per
    return out


def word_at(times: list[list], elapsed: float) -> int:
    """Index of the word spoken at `elapsed` seconds: the last one started, or -1 before the first."""
    found = -1
    for i, (_word, start, _end) in enumerate(times):
        if start > elapsed:
            break
        found = i
    return found
