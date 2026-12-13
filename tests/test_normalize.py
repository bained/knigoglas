"""Тестове за нормализацията на български текст.

Пускане:  .venv\\Scripts\\python.exe -m pytest tests -q
"""
from __future__ import annotations

from src.normalize_bg import clean_inline, for_speech


def test_abbreviation_tn_does_not_eat_next_word() -> None:
    """'и т.н. И тогава' - регресия: 'т.н.' изяждаше 'И'."""
    out = clean_inline("лед, дърво и т.н. И тогава си помислих")
    assert "и така нататък" in out
    assert "И тогава" in out
    assert "така наречен И" not in out


def test_abbreviation_tnart() -> None:
    assert "така наречения" in clean_inline("т.нар. импулсни гласове")


def test_abbreviation_te() -> None:
    assert "тоест" in clean_inline("житейската ви задача, т.е. нещата")


def test_titles() -> None:
    assert clean_inline("г-н Иванов") == "господин Иванов"
    assert clean_inline("г-жа Петрова") == "госпожа Петрова"
    assert clean_inline("д-р Ковачев") == "доктор Ковачев"


def test_quotes_paired() -> None:
    """Затваряща кавичка трябва да е “, не „."""
    out = clean_inline('нарича „импулсни гласове" и пак')
    assert "„импулсни гласове“" in out
    assert "„импулсни гласове„" not in out


def test_quotes_wrong_closing_in_source() -> None:
    """Източникът има '„...„' (две отварящи) - поправя се до „...“."""
    out = clean_inline("нарича „импулсни гласове„. Той")
    assert "„импулсни гласове“" in out


def test_footnote_dropped() -> None:
    out = clean_inline("(Робърт Грийн в разговор в Live Talks Los Angeles, 11 февруари 2019 година)")
    assert out == ""
    out2 = clean_inline("Текст преди. (Робърт Грийн в разговор, 2019 година)")
    assert "Робърт Грийн" not in out2
    assert out2 == "Текст преди."


def test_all_caps_to_title_case() -> None:
    """'ЕЙБРАХАМ МАСЛОУ' се чете лошо от TTS."""
    assert clean_inline("— ЕЙБРАХАМ МАСЛОУ") == "— Ейбрахам Маслоу"


def test_name_particles_lowercased() -> None:
    assert "фон Гьоте" in clean_inline("Йохан Волфганг Фон Гьоте")


def test_whitespace_collapsed() -> None:
    """Word артефакт: думи, разкъсани с нови редове."""
    raw = "Очарован\r\nсъм от думите\r\nоще от\r\nвремето"
    assert clean_inline(raw) == "Очарован съм от думите още от времето"


def test_dash_spacing() -> None:
    out = clean_inline("живот – точният")
    assert out == "живот — точният"


def test_year_abbreviation() -> None:
    assert clean_inline("през 1945 г. се случи") == "през 1945 година се случи"


def test_year_range() -> None:
    assert "от 1990 до 1995" in clean_inline("в периода 1990-1995 година")


def test_speech_drops_parentheses() -> None:
    assert "(" not in for_speech("текст (в скоби) край")


def test_nbsp_and_zero_width() -> None:
    assert clean_inline("дума\u00a0тук\u200b") == "дума тук"


def test_abbrev_keeps_sentence_boundary() -> None:
    """'и т.н. Смятаме' - границата на изречението трябва да оцелее."""
    out = clean_inline("трудолюбието си и т.н. Смятаме, че ако")
    assert "и така нататък. Смятаме" in out


def test_tnart_keeps_sentence_boundary() -> None:
    out = clean_inline("гласове т.нар. Импулсни гласове")
    assert "така наречения. Импулсни" in out

