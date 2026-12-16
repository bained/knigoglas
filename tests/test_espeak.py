"""Тестове за espeak-ng (абсолютен път) и за нечетените изкуствени заглавия."""
from __future__ import annotations

import os
from pathlib import Path

from src.from_text import build_chapters
from src.models import Block, BlockKind, Chapter


def test_max_chars_parts_are_not_spoken() -> None:
    """Частите от --max-chars НЕ се четат на глас („част 3“ не се чува)."""
    text = ("Първо изречение тук. Второ изречение тук. Трето изречение тук. ") * 40
    chapters = build_chapters(text, "none", "kniga", max_chars=500)
    assert len(chapters) > 1
    for ch in chapters:
        assert "част" in ch.title            # името за файл е описателно
        assert ch.title_for_speech == ""     # но НЕ се произнася


def test_normal_titles_are_spoken() -> None:
    """Обикновените глави си се четат (spoken_title не е зададено)."""
    ch = Chapter(index=1, title="3 Януари. Гласът", href="x")
    assert ch.title_for_speech == "3 Януари. Гласът"


def test_spoken_title_can_override() -> None:
    ch = Chapter(index=1, title="книга (част 2)", href="x", spoken_title="Глава втора")
    assert ch.title == "книга (част 2)"
    assert ch.title_for_speech == "Глава втора"


def test_find_espeak_uses_absolute_path_from_bin(tmp_path: Path, monkeypatch) -> None:
    """espeak-ng се намира без PATH — по абсолютен път в bin/espeak/."""
    from src import config
    from src.engines import bgmtts as bg

    fake = tmp_path / "bin" / "espeak" / ("espeak-ng.exe" if os.name == "nt" else "espeak-ng")
    fake.parent.mkdir(parents=True)
    fake.write_bytes(b"fake")

    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("PATH", "")                     # без espeak в PATH
    monkeypatch.delenv("ESPEAK_BIN", raising=False)

    found = bg._find_espeak()
    assert found is not None and found == fake


def test_find_espeak_respects_env(tmp_path: Path, monkeypatch) -> None:
    from src.engines import bgmtts as bg

    fake = tmp_path / ("espeak-ng.exe" if os.name == "nt" else "espeak-ng")
    fake.write_bytes(b"fake")
    monkeypatch.setenv("ESPEAK_BIN", str(fake))
    assert bg._find_espeak() == fake


def test_find_espeak_returns_none_when_missing(tmp_path: Path, monkeypatch) -> None:
    from src import config
    from src.engines import bgmtts as bg

    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("ESPEAK_BIN", raising=False)
    monkeypatch.chdir(tmp_path)
    assert bg._find_espeak() is None
