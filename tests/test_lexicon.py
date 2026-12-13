"""Тестове за лексикона (P1) — фонетично пренаписване преди TTS.

Не пипат мрежата; използват временни lexicon.tsv / glossary.json.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from src import config, lexicon


@pytest.fixture()
def temp_lexicon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    tsv = tmp_path / "lexicon.tsv"
    tsv.write_text(
        "# коментар\n"
        "четат\tчетът\n"
        "мъжа\tмъжъ\n"
        "\n",
        encoding="utf-8",
    )
    gl = tmp_path / "glossary.json"
    gl.write_text('{"Amor Fati": "Амор Фати"}', encoding="utf-8")
    monkeypatch.setattr(config, "LEXICON_TSV", tsv)
    monkeypatch.setattr(config, "GLOSSARY_JSON", gl)
    lexicon.load_lexicon.cache_clear()
    lexicon.load_glossary.cache_clear()
    yield
    lexicon.load_lexicon.cache_clear()
    lexicon.load_glossary.cache_clear()


def test_read_tsv_skips_comments_and_blank() -> None:
    import tempfile

    p = Path(tempfile.mkdtemp()) / "x.tsv"
    p.write_text("# c\n\nа\tб\n", encoding="utf-8")
    assert lexicon._read_tsv(p) == {"а": "б"}


def test_apply_dictionary_lookup(temp_lexicon) -> None:
    assert lexicon.apply("четат") == "четът"


def test_apply_keeps_capitalization(temp_lexicon) -> None:
    assert lexicon.apply("Четат") == "Четът"
    assert lexicon.apply("ЧЕТАТ") == "ЧЕТЪТ"


def test_apply_unknown_word_untouched(temp_lexicon) -> None:
    assert lexicon.apply("здравей") == "здравей"


def test_apply_glossary_multword(temp_lexicon) -> None:
    assert lexicon.apply("идеята amor fati днес") == "идеята Амор Фати днес"


def test_apply_collects_oov(temp_lexicon) -> None:
    seen: set[str] = set()
    lexicon.apply("четат и непозната дума", collect_oov=seen)
    # 'четат' е в речника; 'и', 'непозната', 'дума' са OOV
    assert "непозната" in seen
    assert "четат" not in seen
    assert "и" in seen


def test_match_case() -> None:
    assert lexicon._match_case("Четат", "четът") == "Четът"
    assert lexicon._match_case("ЧЕТАТ", "четът") == "ЧЕТЪТ"
    assert lexicon._match_case("четат", "четът") == "четът"


def test_apply_empty_text() -> None:
    assert lexicon.apply("") == ""
