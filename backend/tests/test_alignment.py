"""Word alignment service (backend/services/alignment.py): the parts that need no model.

The model path itself (MMS_FA) is measured on real takes, not here: LEARNINGS L-2026-11-63.
"""

from __future__ import annotations

from backend.services import alignment as al


def test_german_and_english_words_become_what_the_aligner_can_read():
    assert al.romanise("Flüsse") == "flusse"
    assert al.romanise("Straßenbahnen,") == "strassenbahnen"
    assert al.romanise("Don" + chr(0x2019) + "t") == "don't"
    assert al.romanise("„Hör") == "hor"
    assert al.romanise("3") == ""
    assert al.romanise("—") == ""


def test_words_keep_their_written_form_and_place_in_the_text():
    text = "Es ist  3 Uhr. «Gut.»"
    words = al.split_words(text)
    assert [w["text"] for w in words] == ["Es", "ist", "3", "Uhr.", "«Gut.»"]
    assert all(text[a:b] == w["text"] for w in words for a, b in [w["span"]])


def test_words_without_letters_come_back_without_times():
    result = al.align([0.0] * 1600, 16000, "3 —")  # too short and nothing alignable: no model is loaded
    assert [w["start"] for w in result["words"]] == [None, None]
    assert not any(w["reliable"] for w in result["words"])
    assert not al.is_loaded()
