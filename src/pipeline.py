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


def _norm_for_compare(text: str) -> str:
    """Текст за сравнение: без пунктуация, кавички и разлики в интервалите."""
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def drop_repeats(blocks: list[Block], title: str = "") -> list[Block]:
    """Махни повторения на вече прочетен текст.

    Случва се в лошо конвертирани книги (Calibre/Word):

    * първият абзац е същото като заглавието на главата;
    * абзацът започва с току-що прочетения текст — напр.
      ``„Нормата“ е равносилна на желязна логика. Да не си строшите зъбите!``
      веднага след което същото се повтаря ред по ред (епиграф, изтеглен и в
      началото на главата);
    * един и същ абзац се среща два пъти подред.

    Функцията не пипа истинските повторения в диалога („— Да. — Да?“), защото
    сравнява само цели блокове и блокове, които ЗАПОЧВАТ с прочетеното.
    """
    out: list[Block] = []
    title_norm = _norm_for_compare(title)
    prev_norm = ""

    for block in blocks:
        norm = _norm_for_compare(block.text)
        if not norm:
            continue
        # 1) блокът е заглавието на главата (то се чете отделно)
        if norm == title_norm:
            continue
        # 2) точно същият текст като предишния прочетен блок
        if norm == prev_norm:
            continue
        out.append(block)
        prev_norm = norm

    # 3) абзац, който започва с вече прочетения текст и после го повтаря ред
    #    по ред (епиграфът е изтеглен в началото на главата)
    result: list[Block] = []
    i = 0
    while i < len(out):
        cur = _norm_for_compare(out[i].text)
        replay_len = _replay_len(cur, out[i + 1:])
        if replay_len:
            i += 1 + replay_len          # прескочи и абзаца, и повторените блокове
            continue
        result.append(out[i])
        i += 1
    return result


def _replay_len(text: str, following: list[Block]) -> int:
    """Колко следващи блока са повторение на началото на ``text``.

    Връща 0, ако ``text`` не е просто слепване на следващите блокове.
    """
    if not following:
        return 0
    joined = ""
    for k, block in enumerate(following, 1):
        part = _norm_for_compare(block.text)
        joined = f"{joined} {part}".strip()
        if joined == text:
            return k
        if not text.startswith(joined):
            return 0
    return 0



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
    # ``title_for_speech`` е празно при изкуствени имена („книга (част 3)“ от
    # --max-chars) — тогава НЕ се чете нищо (не искаме да чуваме „част 3“).
    spoken = ch.title_for_speech
    header = re.sub(r"\s+", " ", spoken).strip()
    if header and config.USE_LEXICON:
        header = lexicon.apply(header)

    blocks = drop_repeats(ch.blocks or [], ch.title)

    speech: list[tuple[str, BlockKind]] = ([(header, BlockKind.TITLE)]
                                          if header else [])
    for b in blocks:
        if b.kind in SKIP_KINDS:
            continue
        text = for_speech(b.text)
        if text and config.USE_LEXICON:
            text = lexicon.apply(text)
        if text:
            speech.append((text, b.kind))

    # Общ брой сегменти (за прогрес-а): всяко парче от chunker-а е един сегмент.
    total_segments = sum(len(chunks(text)) for text, _ in speech)

    for text, kind in speech:
        for chunk in chunks(text):
            counter += 1
            seg = workdir / f"seg{counter:04d}.mp3"
            # Известяваме ПРЕДИ синтеза (на слаб CPU един сегмент отнема секунди —
            # иначе конзолата изглежда замръзнала) и после — че е готов.
            if progress:
                progress(counter, total_segments, f"синтез {counter}/{total_segments}")
            engine.synthesize(chunk, str(seg))
            if not seg.exists() or seg.stat().st_size == 0:
                raise RuntimeError(f"Празен аудио сегмент: {seg}")
            parts.append(seg)
            if progress:
                progress(counter, total_segments, f"готов {counter}/{total_segments}")

        silence = workdir / f"sil{counter:04d}.mp3"
        make_silence(silence, _pause_ms(kind))
        parts.append(silence)

    if progress:
        progress(total_segments, total_segments, "сглобяване на MP3")
    return concat_to_mp3(
        parts,
        out_mp3,
        title=ch.title,
        track=(ch.index, total),
        speed=speed,
        album=album,
        artist=artist,
    )
