from speakback.timing import speech_span, syllables, word_at, word_times


def test_syllables_count_vowel_groups_and_spell_out_bare_letters():
    assert syllables("hello") == 2
    assert syllables("make") == 1
    assert syllables("CLI") == 3
    assert syllables("175") == 3


def test_speech_span_trims_quiet_at_both_ends():
    levels = [0.0, 0.0, 0.5, 0.9, 0.4, 0.0]
    assert speech_span(0.3, levels) == (0.1, 0.25)
    assert speech_span(2.0, [0.0, 0.0]) == (0.0, 2.0)
    assert speech_span(2.0, None) == (0.0, 2.0)


def test_word_times_cover_the_span_in_order_with_a_pause_after_a_full_stop():
    times = word_times("Done. Tests pass", 3.0)
    assert [w for w, _s, _e in times] == ["Done.", "Tests", "pass"]
    assert times[0][1] == 0.0 and times[-1][2] == 3.0
    starts = [s for _w, s, _e in times]
    assert starts == sorted(starts)
    # The full stop after "Done." leaves a gap before "Tests".
    assert times[1][1] > times[0][2]


def test_word_times_are_empty_without_text_or_length():
    assert word_times("", 2.0) == []
    assert word_times("hi", None) == []
    assert word_times("hi", 0) == []


def test_word_at_finds_the_last_started_word():
    times = [["a", 0.0, 0.5], ["b", 0.6, 1.0], ["c", 1.2, 2.0]]
    assert word_at(times, -0.1) == -1
    assert word_at(times, 0.0) == 0
    assert word_at(times, 0.55) == 0
    assert word_at(times, 1.1) == 1
    assert word_at(times, 9.0) == 2
