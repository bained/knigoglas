"""Тестове за pipeline-а (без мрежа - използва fake engine)."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from src import config
from src.engines.base import TTSEngine
from src.epub_parser import EpubBook
from src.extract import load_chapters
from src.pipeline import build_chapter, chapter_filename, safe_name, spoken_chars

# Генерираме истински MP3 с ffmpeg еднократно. ВАЖНО: НЕ тишина (anullsrc) —
# при concat + loudnorm на чиста тишина libmp3lame пада с assert
# (psymodel.c: el >= 0). Реалният говор/тон кодира нормално, затова
# използваме кратък синусоидален тон като реалистичен „глас"-заместител.
@pytest.fixture(scope="module")
def silent_mp3(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import subprocess

    from src.audio import ffmpeg_bin

    d = tmp_path_factory.mktemp("tone")
    p = d / "tone.mp3"
    subprocess.run(
        [
            ffmpeg_bin(), "-y", "-f", "lavfi",
            "-i", "sine=frequency=220:duration=0.2:sample_rate=24000",
            "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k",
            str(p),
        ],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    assert p.exists() and p.stat().st_size > 0
    return p


class FakeEngine(TTSEngine):
    """Връща готов тих MP3 вместо да ходи по мрежата."""

    name = "fake"

    def __init__(self, src: Path) -> None:
        self.src = src
        self.calls: list[str] = []

    def synthesize(self, text: str, out_path: str) -> None:
        self.calls.append(text)
        Path(out_path).write_bytes(self.src.read_bytes())


@pytest.fixture(scope="module")
def book_chapters():
    with EpubBook(config.EPUB_PATH) as epub:
        return load_chapters(epub)


def test_safe_name_is_ascii_and_dash_separated() -> None:
    name = safe_name("31 Декември. Висшата форма на свободата")
    assert name.isascii()
    assert " " not in name
    assert "(" not in name


def test_filename_contains_voice_tag() -> None:
    from src.models import Chapter

    ch = Chapter(index=7, title="3 Януари. Гласът", href="x", month=1, day=3)
    assert "male" in chapter_filename(ch, 381, voice_tag="male")
    assert "female" in chapter_filename(ch, 381, voice_tag="female")


def test_spoken_chars_excludes_source_notes() -> None:
    """Бележките под линия не се озвучават - не бива да влизат в прогнозата."""
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    for ch in chapters:
        assert spoken_chars(ch) <= ch.char_count


def test_stale_segments_are_cleared(book_chapters, silent_mp3, tmp_path: Path) -> None:
    """Регресия: остарели seg файлове от прекъснато пускане чупеха concat-а."""
    ch = next(c for c in book_chapters if c.title.startswith("2 Януари"))
    workdir = tmp_path / "seg"
    workdir.mkdir()
    # фалшив "остатък" от предишно пускане
    (workdir / "seg0001.mp3").write_bytes(b"garbage")
    (workdir / "seg9999.mp3").write_bytes(b"garbage")

    out = tmp_path / "out.mp3"
    engine = FakeEngine(silent_mp3)
    build_chapter(ch, engine, out, total=381, workdir=workdir)

    assert out.exists() and out.stat().st_size > 0
    # старите файлове трябва да са изчезнали
    assert not (workdir / "seg9999.mp3").exists()


def test_segments_created_and_matching(book_chapters, silent_mp3, tmp_path: Path) -> None:
    """Всяко парче текст трябва да има сегмент - без пропуснати."""
    ch = next(c for c in book_chapters if c.title.startswith("2 Януари"))
    workdir = tmp_path / "seg2"
    out = tmp_path / "out2.mp3"
    engine = FakeEngine(silent_mp3)

    build_chapter(ch, engine, out, total=381, workdir=workdir)

    segs = sorted(workdir.glob("seg*.mp3"))
    # броят сегменти == броят извиквания на engine-а
    assert len(segs) == len(engine.calls)
    assert len(engine.calls) >= 1
    assert out.exists()


def test_output_has_valid_mp3_header(book_chapters, silent_mp3, tmp_path: Path) -> None:
    ch = next(c for c in book_chapters if c.title.startswith("2 Януари"))
    out = tmp_path / "hdr.mp3"
    build_chapter(ch, FakeEngine(silent_mp3), out, total=381,
                  workdir=tmp_path / "seg3")
    head = out.read_bytes()[:3]
    assert head in (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"), head


def test_lexicon_applied_in_pipeline(silent_mp3, tmp_path: Path,
                                     monkeypatch) -> None:
    """build_chapter трябва да подава ПРЕНАПИСАН текст към TTS (P1)."""
    from src import config, lexicon
    from src.models import Block, BlockKind, Chapter

    tsv = tmp_path / "lexicon.tsv"
    tsv.write_text("четат\tчетът\n", encoding="utf-8")
    monkeypatch.setattr(config, "LEXICON_TSV", tsv)
    monkeypatch.setattr(config, "USE_LEXICON", True)
    lexicon.load_lexicon.cache_clear()

    ch = Chapter(index=1, title="Тест", href="x",
                 blocks=[Block(kind=BlockKind.PARAGRAPH, text="Те четат книга.")])
    engine = FakeEngine(silent_mp3)
    build_chapter(ch, engine, tmp_path / "lex.mp3", total=1,
                  workdir=tmp_path / "segl")

    joined = " ".join(engine.calls)
    assert "четът" in joined
    assert "четат" not in joined
    lexicon.load_lexicon.cache_clear()


def test_progress_reports_each_segment(silent_mp3, tmp_path: Path) -> None:
    """По време на главата трябва да идва напредък за всяко парче (иначе
    конзолата изглежда замръзнала на слаб компютър)."""
    from src.models import Block, BlockKind, Chapter

    ch = Chapter(index=1, title="Тест", href="x", blocks=[
        Block(kind=BlockKind.PARAGRAPH, text="Първо изречение. " * 60),
        Block(kind=BlockKind.PARAGRAPH, text="Второ изречение. " * 60),
    ])
    calls: list[tuple[int, int, str]] = []
    build_chapter(ch, FakeEngine(silent_mp3), tmp_path / "prog.mp3", total=1,
                  workdir=tmp_path / "segp",
                  progress=lambda done, total, label: calls.append((done, total, label)))

    assert calls, "няма съобщения за напредък"
    totals = {total for _, total, _ in calls}
    assert len(totals) == 1                     # един и същ общ брой сегменти
    total = totals.pop()
    assert total >= 2
    assert any(label.startswith("синтез") for _, _, label in calls)
    assert any(label.startswith("готов") for _, _, label in calls)
    assert calls[-1][2] == "сглобяване на MP3"

