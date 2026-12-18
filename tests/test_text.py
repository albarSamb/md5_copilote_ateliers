"""Specification of text normalization used by product search."""

import pytest

from app.domain.text import normalize, search_words


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Fenêtre bois Chêne", "fenetre bois chene"),
        ("VR-SOLAIRE-BUB-08", "vr solaire bub 08"),
        ("  Porte d'entrée  ", "porte d entree"),
        ("Somfy / Bubendorff", "somfy bubendorff"),
    ],
)
def test_normalize_removes_accents_case_and_punctuation(raw, expected):
    assert normalize(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "---"])
def test_normalize_empty_gives_empty_string(raw):
    assert normalize(raw) == ""


def test_search_words_drops_stop_words_and_single_letters():
    assert search_words("Quel prix pour le volet roulant solaire Bubendorff ?") == [
        "volet",
        "roulant",
        "solaire",
        "bubendorff",
    ]


def test_search_words_keeps_reference_parts():
    assert search_words("KL-FEN-ALU-01") == ["kl", "fen", "alu", "01"]


def test_search_words_deduplicates():
    assert search_words("volet Volet VOLET") == ["volet"]


def test_search_words_empty_query():
    assert search_words("  ") == []
