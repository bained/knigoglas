"""Тестове за разбиването на текст на глави (без EPUB)."""
from __future__ import annotations

from src.from_text import build_chapters, split_by_size

PARA = ("Аз съм Иван Петров. Той отиде в София. г. Иванов каза: здравейте! "
        "Кратко. Средно изречение тук има. Последното изречение. ")


def test_split_by_size_respects_limit() -> None:
    parts = split_by_size(PARA * 200, 500)
    assert len(parts) > 1
    assert all(len(p) <= 500 for p in parts)


def test_split_by_size_ends_on_sentence_boundary() -> None:
    """Парчетата свършват на край на изречение (не по средата на дума)."""
    parts = split_by_size(PARA * 50, 400)
    for p in parts:
        assert p.rstrip().endswith((".", "!", "?", "…", "»")), p[-30:]


def test_split_by_size_does_not_break_after_abbreviation() -> None:
    """'г. Иванов' не е край на изречение — не бива да се реже там."""
    parts = split_by_size(PARA * 50, 400)
    assert not any(p.rstrip().endswith("г.") for p in parts)
    assert any("г. Иванов" in p for p in parts)


def test_split_by_size_never_breaks_word() -> None:
    """Дълга дума се запазва цяла, дори да е по-дълга от лимита."""
    text = "Кратко изречение. " + "суперкалифраджилистикекспиалидocious" * 3 + " Край."
    parts = split_by_size(text, 50)
    joined = " ".join(parts)
    assert "суперкалифраджилистикекспиалидocious" * 3 in joined


def test_build_chapters_max_chars_splits_and_names() -> None:
    chapters = build_chapters(PARA * 100, "none", "kniga", max_chars=500)
    assert len(chapters) > 1
    assert chapters[0].title == "kniga (част 1)"
    assert all(len(c.text) <= 700 for c in chapters)


def test_build_chapters_without_max_chars_is_one_chapter() -> None:
    chapters = build_chapters(PARA * 100, "none", "kniga")
    assert len(chapters) == 1
