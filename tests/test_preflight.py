"""Тестове за preflight сканирането и ограничението на гласовете (C6)."""
from __future__ import annotations

from src.preflight import scan
from src.engines import bgmtts as bgm


def test_clean_bulgarian_text_has_no_warnings() -> None:
    rep = scan("Това е чист български текст. Те четат книга, а мъжа поглежда вълка.")
    assert not rep.has_warnings, rep.text()


def test_detects_umlaut() -> None:
    rep = scan("Немската дума Fingerspitzengefühl е дълга.")
    assert "foreign_letter" in rep.findings
    assert rep.findings["foreign_letter"].count >= 1


def test_detects_invisible_and_mixed() -> None:
    rep = scan("Дума\u200bтук и Cьopeh")
    assert "invisible" in rep.findings
    assert "mixed_script" in rep.findings


def test_detects_long_word() -> None:
    rep = scan("товаееднасупердългадумабезникаквиинтервалинаистина")
    assert "long_word" in rep.findings


def test_detects_url_and_double_space() -> None:
    rep = scan("Виж https://example.com и  двойно.")
    kinds = rep.findings
    assert "url_or_email" in kinds
    assert "double_space" in kinds


def test_only_two_bgmtts_voices() -> None:
    """Потребителят иска само man и woman."""
    assert set(bgm.VOICES) == {"woman", "man"}
    assert bgm.DEFAULT_VOICE == "man"
