"""Turn a markdown reply into a short text a speech engine can read."""
import re

_PREPOSITIONS = ("in", "of", "to", "at", "on", "with", "for", "by", "from")
_SPEAKABLE_SPAN = re.compile(r"[A-Za-z0-9_./-]{1,24}")
_DROPPED = "\x00"
_DANGLING = re.compile(
    r"\s+(?:%s)\s+%s" % ("|".join(_PREPOSITIONS), _DROPPED), re.IGNORECASE
)


def _speak_code_span(match: re.Match) -> str:
    span = match.group(1)
    if _SPEAKABLE_SPAN.fullmatch(span):
        return " " + re.sub(r"[_./-]", " ", span) + " "
    return f" {_DROPPED} "


def _strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", _speak_code_span, text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^\s*\|.*\|\s*$", " ", text, flags=re.M)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*([-*+]|\d+[.)])\s+", "", text, flags=re.M)
    text = re.sub(r"[*~>]+", "", text)
    text = _DANGLING.sub("", text)
    text = text.replace(_DROPPED, " ")
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([.!?,])", r"\1", text)


def clean_for_speech(
    text: str, max_sentences: int = 3, max_chars: int = 320
) -> str:
    return fit(sentences(text), max_sentences, max_chars)


def sentences(text: str) -> list[str]:
    """Split a markdown reply into the spoken sentences it holds."""
    clean = _strip_markdown(text)
    return [s for s in re.split(r"(?<=[.!?])\s+", clean) if s.strip()]


def fit(parts: list[str], max_sentences: int, max_chars: int) -> str:
    """Join whole sentences while they fit; cut only a lone first sentence, at a word."""
    kept: list[str] = []
    for sentence in parts[:max_sentences]:
        if len(" ".join(kept + [sentence])) > max_chars:
            break
        kept.append(sentence)
    if kept or not parts:
        return " ".join(kept).strip()
    return parts[0][:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def key(sentence: str) -> str:
    """The form two sentences are compared in to tell whether one was already spoken."""
    return re.sub(r"[^a-z0-9]+", " ", sentence.lower()).strip()
