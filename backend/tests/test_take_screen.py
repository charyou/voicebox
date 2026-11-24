"""Take screening (backend/benchmarks/take_screen.py): the checks an automatic take selection needs.

Each case is a defect or a false alarm that occurred in the North-Star showcase production (LEARNINGS L-2026-11-47).
Synthetic signals only; no model, no GPU.
"""

from __future__ import annotations

import numpy as np

from backend.benchmarks import take_screen

SR = 24000


def _tone(seconds: float, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return (level * np.sin(2 * np.pi * 160 * t)).astype(np.float32)


def _noise(seconds: float, level: float) -> np.ndarray:
    return (level * np.random.default_rng(1).standard_normal(int(seconds * SR))).astype(np.float32)


def _event(frames: int) -> np.ndarray:
    """A burst-gap pattern like a laugh or sob prefix (80 ms frames)."""
    hop = int(SR / take_screen.FRAME_HZ)
    return np.concatenate([_tone(hop / SR, 0.3) if k % 3 else np.zeros(hop, np.float32) for k in range(frames)])


def test_speech_right_after_a_forced_event_passes():
    wav = np.concatenate([_event(13), _tone(4.0)])
    measures = take_screen.defects(wav, SR, prefix_frames=13)
    assert measures["speech_delay_s"] <= 0.2
    assert take_screen.passes(measures, forced_event=True)


def test_noise_between_the_event_and_the_sentence_fails():
    # the take heard as "technically broken": seconds of low-level noise after the sob, then the sentence
    wav = np.concatenate([_event(13), _noise(4.5, 0.003), _tone(4.0)])
    measures = take_screen.defects(wav, SR, prefix_frames=13)
    assert measures["speech_delay_s"] > 4.0
    assert not take_screen.passes(measures, forced_event=True)


def test_a_late_start_without_a_forced_event_is_not_a_defect():
    # "Moment. ... Moment, Moment. Wo bin ich hier?" - a line may open with a word and a pause
    wav = np.concatenate([_tone(0.3), np.zeros(int(1.2 * SR), np.float32), _tone(3.0)])
    measures = take_screen.defects(wav, SR)
    assert measures["speech_delay_s"] > take_screen.MAX_SPEECH_DELAY_S
    assert take_screen.passes(measures, forced_event=False)


def test_a_pause_passes_and_a_long_hole_fails():
    pause = np.concatenate([_tone(2.0), np.zeros(int(1.5 * SR), np.float32), _tone(2.0)])
    hole = np.concatenate([_tone(2.0), np.zeros(int(3.0 * SR), np.float32), _tone(2.0)])
    assert 1.3 <= take_screen.defects(pause, SR)["max_gap_s"] <= 1.7
    assert take_screen.passes(take_screen.defects(pause, SR), forced_event=False)
    assert not take_screen.passes(take_screen.defects(hole, SR), forced_event=False)


def test_very_short_audio_has_no_defects():
    assert take_screen.defects(_tone(0.3), SR) == {"speech_delay_s": 0.0, "max_gap_s": 0.0}


def test_numerals_are_not_word_errors():
    assert take_screen.numbers_as_words("9 Sekunden und er lacht", "Neun Sekunden! Und er lacht.") == "neun Sekunden und er lacht"
    assert take_screen.numbers_as_words("ungefähr 1 Minute alt", "Du bist ungefähr eine Minute alt.") == "ungefähr eine Minute alt"
    assert take_screen.numbers_as_words("1 Uhr", "Es ist ein Uhr.") == "ein Uhr"
    assert take_screen.spoken_wer("Ich hab nur neun!", "Ich hab nur 9.") == 0.0


def test_a_transcribed_or_spelled_laugh_is_not_a_word_error():
    assert take_screen.without_interjections("Haha, ich hab nur neun", "Ich hab nur neun!") == "ich hab nur neun"
    assert take_screen.spoken_wer("Ich hab nur neun!", "Hihihi, ich hab nur neun!") == 0.0
    # the stock text spells its laugh; the script does not
    assert take_screen.spoken_wer("Hihihi! Ich hab nur neun!", "Ich hab nur neun.", script="Ich hab nur neun!") == 0.0


def test_an_interjection_that_belongs_to_the_line_is_kept():
    assert take_screen.without_interjections("Äh, das stand nicht im Skript", "Äh. Das stand nicht im Skript.") == "Äh, das stand nicht im Skript"
    assert take_screen.spoken_wer("Äh. Das stand jetzt aber nicht im Skript.", "Das stand jetzt aber nicht im Skript.") > 0.0


def test_real_word_errors_still_count():
    assert take_screen.spoken_wer("Holen Sie mich sofort hier raus!", "Hören Sie mich sofort hier raus.") > 0.1
