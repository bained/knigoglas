"""Тестове за --start-from (конвертиране от дадена глава)."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from src import config
from src.engines.base import TTSEngine
from src.portable.core import Job, run_job
from src.portable.events import EventType


@pytest.fixture(scope="module")
def tone_mp3(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Кратък тон като „глас“ (тишината чупи lame при concat+loudnorm)."""
    import subprocess

    from src.audio import ffmpeg_bin

    d = tmp_path_factory.mktemp("tone")
    p = d / "tone.mp3"
    subprocess.run(
        [ffmpeg_bin(), "-y", "-f", "lavfi",
         "-i", "sine=frequency=220:duration=0.2:sample_rate=24000",
         "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", str(p)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    assert p.exists() and p.stat().st_size > 0
    return p


class _NoSynth(TTSEngine):
    """Не синтезира — тестваме само подбора на глави и номерацията.

    За да не пипаме пайплайна, маркираме всеки опит и вдигаме, което се
    прихваща като „провалена глава“ — така виждаме ТОЧНО кои глави се опитват.
    """
    name = "nosynth"

    def __init__(self) -> None:
        self.attempts: list[str] = []

    def synthesize(self, text: str, out_path: str) -> None:
        self.attempts.append(text)
        raise RuntimeError("тест: без синтез")


def test_start_from_offset_is_applied(tmp_path: Path, monkeypatch) -> None:
    """--start-from 5 -> започва от 5-ата глава, не от 1-вата."""
    chapters = _fake_chapters(10)
    _patch_input(monkeypatch, chapters)
    engine = _NoSynth()

    import src.portable.core as core
    monkeypatch.setattr(core, "make_engine", lambda *a, **kw: engine)

    events = []
    run_job(Job(input_path="x.epub", out_dir=str(tmp_path),
                start_from=5, limit=2, preflight=False), events.append)

    msgs = [e.message for e in events if e.type is EventType.LOG]
    assert any("Започвам от глава 5" in m for m in msgs), msgs
    # двете избрани глави са 5 и 6 (текстът им идва от заглавието)
    assert any("Глава 5" in a for a in engine.attempts), engine.attempts
    assert any("Глава 6" in a for a in engine.attempts), engine.attempts
    assert not any("Глава 4" in a for a in engine.attempts), engine.attempts
    assert not any("Глава 7" in a for a in engine.attempts), engine.attempts


def test_start_from_keeps_book_numbering(tmp_path: Path, monkeypatch) -> None:
    """Файловете запазват номера от КНИГАТА (005_..., не 001_...)."""
    chapters = _fake_chapters(10)
    _patch_input(monkeypatch, chapters)

    import src.portable.core as core
    monkeypatch.setattr(core, "make_engine",
                        lambda *a, **kw: _OkEngine())

    events = []
    res = run_job(Job(input_path="x.epub", out_dir=str(tmp_path),
                      start_from=5, limit=1, preflight=False), events.append)

    files = sorted(p.name for p in tmp_path.glob("*.mp3"))
    assert files, "няма създаден файл"
    assert files[0].startswith("005_"), files


def test_start_from_beyond_end_is_error(tmp_path: Path, monkeypatch) -> None:
    _patch_input(monkeypatch, _fake_chapters(3))
    events = []
    res = run_job(Job(input_path="x.epub", out_dir=str(tmp_path),
                      start_from=99, preflight=False), events.append)
    assert res.ok == 0
    errs = [e for e in events if e.type is EventType.ERROR]
    assert errs and "след края" in errs[0].message


def test_limit_only_unchanged(tmp_path: Path, monkeypatch) -> None:
    """Само --limit (без --start-from) работи както преди."""
    _patch_input(monkeypatch, _fake_chapters(10))
    import src.portable.core as core
    monkeypatch.setattr(core, "make_engine", lambda *a, **kw: _OkEngine())

    run_job(Job(input_path="x.epub", out_dir=str(tmp_path),
                limit=2, preflight=False), [].append)
    files = sorted(p.name for p in tmp_path.glob("*.mp3"))
    assert [f[:3] for f in files] == ["001", "002"], files


# --- помощни ---------------------------------------------------------------
class _OkEngine(TTSEngine):
    name = "ok"

    def synthesize(self, text: str, out_path: str) -> None:
        # валиден MP3, без да пипаме модела: копираме готов тон
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_bytes(_TONE.read_bytes())


def _fake_chapters(n: int):
    from src.models import Block, BlockKind, Chapter

    return [Chapter(index=i, title=f"Глава {i}", href=f"x#{i}",
                    blocks=[Block(kind=BlockKind.PARAGRAPH,
                                  text=f"Текст на глава {i}.")])
            for i in range(1, n + 1)]


def _patch_input(monkeypatch, chapters) -> None:
    """Подменя load_input, за да не зависим от реален EPUB."""
    from src.portable import core
    from src.portable.inputs import LoadedInput

    def fake_load(path, *, split="none", max_chars=None):
        return LoadedInput(source=Path("x.epub"), kind="epub",
                           chapters=chapters, title="Книга", author="Автор")

    monkeypatch.setattr(core, "load_input", fake_load)


_TONE: Path | None = None


@pytest.fixture(autouse=True)
def _set_tone(tone_mp3):
    global _TONE
    _TONE = tone_mp3
