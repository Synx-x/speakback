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
    clean = _strip_markdown(text)
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    spoken = " ".join(sentences[:max_sentences]).strip()
    if len(spoken) > max_chars:
        spoken = spoken[:max_chars].rsplit(" ", 1)[0].strip()
    return spoken
