from speakback.cleaner import clean_for_speech


def test_short_inline_code_is_spoken_without_symbols():
    text = "I found two issues in `kokoro_tts.py`."
    assert clean_for_speech(text) == "I found two issues in kokoro tts py."


def test_long_code_span_is_dropped_with_its_dangling_preposition():
    text = "The bug is in `rm -rf /tmp/some/very/long/path`."
    assert clean_for_speech(text) == "The bug is."


def test_fences_tables_urls_and_marks_are_removed():
    text = (
        "## Result\n\nSee https://x.io now.\n\n```bash\nrm -rf /\n```\n\n"
        "| a | b |\n|---|---|\n\n- **Done** here."
    )
    assert clean_for_speech(text) == "Result See now. Done here."


def test_caps_sentences_and_characters():
    assert clean_for_speech("One. Two. Three. Four.") == "One. Two. Three."
    assert len(clean_for_speech("word " * 200 + ".")) <= 320


def test_code_only_reply_returns_empty_string():
    text = "```py\nprint(1)\n```\n\n| a | b |\n|---|---|"
    assert clean_for_speech(text) == ""


def test_final_preposition_without_code_is_kept():
    assert clean_for_speech("Turn it on.") == "Turn it on."
