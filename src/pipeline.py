"""Озвучаване на една глава: блокове -> сегменти -> един MP3."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import config
from . import lexicon
from .audio import concat_to_mp3, make_silence
from .chunker import chunks
from .engines.base import TTSEngine
from .models import BlockKind, Chapter
from .normalize_bg import for_speech

TRANSLIT = str.maketrans({
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sht", "ъ": "a",
    "ь": "y", "ю": "yu", "я": "ya",
})


def safe_name(title: str, max_len: int = 60) -> str:
    """Заглавие -> безопасно име на файл (транслитерирано)."""
    name = title.lower().translate(TRANSLIT)
    name = re.sub(r"[^a-z0-9]+", "-", name).strip("-")
    return (name[:max_len].rstrip("-")) or "chapter"


def chapter_filename(ch: Chapter, total: int, voice_tag: str = "") -> str:
    width = max(3, len(str(total)))
    prefix = f"{ch.index:0{width}d}"
    if ch.month and ch.day:
        prefix += f"_{ch.month:02d}-{ch.day:02d}"
    elif ch.month:
        prefix += f"_{ch.month:02d}-00"
    tag = f"_{voice_tag}" if voice_tag else ""
    return f"{prefix}{tag}_{safe_name(ch.title)}.mp3"


def _pause_ms(block: BlockKind) -> int:
    return {
        BlockKind.TITLE: config.PAUSE_AFTER_TITLE_MS,
        BlockKind.QUOTE: config.PAUSE_AFTER_QUOTE_MS,
        BlockKind.QUOTE_AUTHOR: config.PAUSE_AFTER_QUOTE_MS,
        BlockKind.HEADING: config.PAUSE_AFTER_QUOTE_MS,
        BlockKind.PARAGRAPH: config.PAUSE_BETWEEN_PARAGRAPHS_MS,
        BlockKind.SOURCE_NOTE: 0,
    }[block]


# Блокове, които НЕ се озвучават (библиографски препратки).
SKIP_KINDS = {BlockKind.SOURCE_NOTE}


def spoken_chars(ch: Chapter) -> int:
    """Колко знака РЕАЛНО ще се озвучат (без бележките под линия и заглавието наново)."""
    return sum(len(b.text) for b in ch.blocks if b.kind not in SKIP_KINDS)


def build_chapter(
    ch: Chapter,
    engine: TTSEngine,
    out_mp3: Path,
    *,
    total: int,
    workdir: Path | None = None,
    progress: callable | None = None,
    speed: float = config.ATEMPO_SPEED,
    album: str | None = None,
    artist: str | None = None,
) -> Path:
    """Озвучава една глава и връща пътя до MP3 файла.

    ``speed`` != 1.0 променя темпото на готовото аудио (atempo), без да пипа
    тембъра на гласа (вж. ``audio.concat_to_mp3``).
    """
    workdir = workdir or (config.SEGMENT_DIR / f"ch{ch.index:03d}")

    # ВАЖНО: изчисти старата папка. Ако предишно пускане е било прекъснато,
    # в нея има остарели seg*.mp3 файлове с различна номерация и concat-ът
    # се проваля (или, по-лошо, смесва части от различни опити).
    if workdir.exists():
        shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True, exist_ok=True)

    parts: list[Path] = []
    counter = 0

    # Заглавието се чете първо. '3 Януари. Гласът' -> '3 Януари. Гласът'
    # (един интервал; точката дава естествена пауза на TTS).
    header = re.sub(r"\s+", " ", ch.title).strip()
    if config.USE_LEXICON:
        header = lexicon.apply(header)

    blocks = ch.blocks or []
    # ако първият блок е същият като заглавието, не го повтаряй
    if blocks and blocks[0].text.strip().lower() == ch.title.strip().lower():
        blocks = blocks[1:]

    speech: list[tuple[str, BlockKind]] = [(header, BlockKind.TITLE)]
    for b in blocks:
        if b.kind in SKIP_KINDS:
            continue
        text = for_speech(b.text)
        if text and config.USE_LEXICON:
            text = lexicon.apply(text)
        if text:
            speech.append((text, b.kind))

    for text, kind in speech:
        for chunk in chunks(text):
            counter += 1
            seg = workdir / f"seg{counter:04d}.mp3"
            engine.synthesize(chunk, str(seg))
            if not seg.exists() or seg.stat().st_size == 0:
                raise RuntimeError(f"Празен аудио сегмент: {seg}")
            parts.append(seg)
            if progress:
                progress(counter, len(speech))

        silence = workdir / f"sil{counter:04d}.mp3"
        make_silence(silence, _pause_ms(kind))
        parts.append(silence)

    return concat_to_mp3(
        parts,
        out_mp3,
        title=ch.title,
        track=(ch.index, total),
        speed=speed,
        album=album,
        artist=artist,
    )
