"""Тестове за извличането на структурата от EPUB-а."""
from __future__ import annotations

from src import config
from src.epub_parser import EpubBook, parse_day, parse_month
from src.extract import load_chapters
from src.models import BlockKind
from src.pipeline import chapter_filename, safe_name


def test_parse_day() -> None:
    assert parse_day("3 Януари. Гласът") == (1, 3)
    assert parse_day("31 Декември. Висшата форма на свободата") == (12, 31)
    assert parse_day("Предговор") == (None, None)


def test_parse_month() -> None:
    assert parse_month("ЯНУАРИ. Житейската ви задача") == 1
    assert parse_month("ДЕКЕМВРИ. Космическото величие") == 12
    assert parse_month("Предговор") is None


def test_safe_name_transliterates() -> None:
    name = safe_name("3 Януари. Гласът")
    assert name.isascii()
    assert " " not in name


def test_chapter_filename_has_order_and_date() -> None:
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    ch = next(c for c in chapters if c.title.startswith("3 Януари"))
    name = chapter_filename(ch, 381)
    assert name.startswith("007_01-03_")
    assert name.endswith(".mp3")


def test_no_duplicated_paragraphs_between_chapters() -> None:
    """Регресия: бележките под линия се дублираха между главите."""
    import re

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)

    def norm(t: str) -> str:
        return re.sub(r"\s+", " ", t).strip().lower()

    for i in range(len(chapters) - 1):
        a = {norm(b.text) for b in chapters[i].blocks
             if len(b.text) > 40 and b.kind is not BlockKind.SOURCE_NOTE}
        b = {norm(x.text) for x in chapters[i + 1].blocks
             if len(x.text) > 40 and x.kind is not BlockKind.SOURCE_NOTE}
        assert not (a & b), (
            f"Дублиран текст между {chapters[i].title} и {chapters[i+1].title}"
        )


def test_no_empty_chapters() -> None:
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    assert chapters
    assert all(c.blocks for c in chapters)


def test_source_notes_are_not_paragraphs() -> None:
    """'(Майсторството, „...")' е бележка и не се чете."""
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    notes = [b for c in chapters for b in c.blocks
             if b.kind is BlockKind.SOURCE_NOTE]
    assert notes, "Очаквахме бележки под линия"
    assert all(b.text.startswith("(") for b in notes)


def test_chapter_with_epigraph_has_quote_author() -> None:
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    ch = next(c for c in chapters if c.title.startswith("3 Януари"))
    kinds = [b.kind for b in ch.blocks]
    assert BlockKind.QUOTE in kinds
    assert BlockKind.QUOTE_AUTHOR in kinds


def test_month_intro_has_no_day() -> None:
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    ch = next(c for c in chapters if c.title.startswith("ЯНУАРИ"))
    assert ch.month == 1
    assert ch.day is None
