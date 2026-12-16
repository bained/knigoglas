"""Генерира MP3 от обикновен текстов файл (UTF-8) — за произволен текст/книга.

Вход: .txt в UTF-8. Разделяне на „глави":
  * по подразбиране цялият файл = една глава;
  * ``--split blank`` — главите се делят по 2+ празни реда;
  * ``--split marker:<PREFIX>`` — всеки ред, започващ с PREFIX, е нова глава.

Текстът минава през същата нормализация и лексикон, както EPUB пътя.

Usage:
    python -m src.from_text --file book.txt --bgmtts-voice woman
    python -m src.from_text --file book.txt --split blank
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from . import config
from .audio import ffmpeg_bin
from .manifest import Manifest
from .models import Block, BlockKind, Chapter
from .pipeline import build_chapter, chapter_filename, safe_name

try:
    from .engines.bgmtts import BgmTTS, DEFAULT_VOICE as BGM_DEFAULT_VOICE, VOICES as BGM_VOICES
except Exception:  # noqa: BLE001
    BgmTTS = None  # type: ignore[assignment]
    BGM_DEFAULT_VOICE = "man"
    BGM_VOICES = ("woman", "man")


def _paragraphs(text: str) -> list[str]:
    blocks = re.split(r"\n\s*\n", text)
    return [re.sub(r"[ \t\r\f\v]+", " ", b).strip() for b in blocks if b.strip()]


def _split_blank(text: str) -> list[str]:
    # 2+ празни реда => нова глава
    parts = re.split(r"\n(?:[ \t]*\n){2,}", text)
    return [p.strip() for p in parts if p.strip()]


# --- разбиване по размер (за текст без глави) ------------------------------
SENTENCE_END = re.compile(r"(?<=[.!?…»])\s+")
# Не режем след съкращение/инициал („г. Иванов“, „А. С. Пушкин“).
NOT_A_BREAK = re.compile(r"(\b[А-ЯЁA-Z]|\b(?:г|гр|др|проф|инж|стр|т|б)\.)$", re.IGNORECASE)


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    """Границите на изреченията като (start, end) в ``text``."""
    spans: list[tuple[int, int]] = []
    start = 0
    for m in SENTENCE_END.finditer(text):
        end = m.start()
        if end <= start:
            continue
        # не режем след съкращение — продължаваме изречението
        if NOT_A_BREAK.search(text[start:end]):
            continue
        spans.append((start, end))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def split_by_size(text: str, max_chars: int) -> list[str]:
    """Реже текста на парчета до ``max_chars`` знака, но САМО на край на изречение.

    За текстове без ясни глави (един дълъг .txt): вместо „целият файл = 1 глава“
    (един огромен MP3) или рязане по средата на изречение, режем на границите на
    изреченията и запълваме всяко парче до лимита.

    Ако едно изречение само по себе си е по-дълго от лимита, то се реже по
    запетаи, после по интервали — никога по средата на дума.
    """
    if max_chars <= 0:
        raise ValueError("max_chars трябва да е > 0")

    pieces: list[str] = []
    buf = ""
    for start, end in _sentence_spans(text):
        sent = text[start:end].strip()
        if not sent:
            continue
        if len(sent) > max_chars:
            if buf:
                pieces.append(buf)
                buf = ""
            pieces.extend(_split_long_sentence(sent, max_chars))
            continue
        cand = f"{buf} {sent}".strip() if buf else sent
        if len(cand) > max_chars:
            pieces.append(buf)
            buf = sent
        else:
            buf = cand
    if buf:
        pieces.append(buf)
    return [p for p in pieces if p.strip()]


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    """Прекалено дълго изречение -> части по запетаи, после по думи."""
    parts: list[str] = []
    buf = ""
    for piece in re.split(r"(?<=[,;:])\s+", sentence):
        if len(piece) > max_chars:
            if buf:
                parts.append(buf)
                buf = ""
            words: list[str] = []
            for w in piece.split():
                cand = f"{' '.join(words)} {w}".strip() if words else w
                if len(cand) > max_chars and words:
                    parts.append(" ".join(words))
                    words = [w]
                else:
                    words.append(w)
            if words:
                parts.append(" ".join(words))
            continue
        cand = f"{buf} {piece}".strip() if buf else piece
        if len(cand) > max_chars:
            parts.append(buf)
            buf = piece
        else:
            buf = cand
    if buf:
        parts.append(buf)
    return parts


def _split_marker(text: str, prefix: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    for line in text.splitlines():
        if line.strip().startswith(prefix):
            if cur:
                parts.append("\n".join(cur).strip())
                cur = []
            cur.append(line.strip().lstrip(prefix).strip() or line.strip())
        else:
            cur.append(line)
    if cur:
        parts.append("\n".join(cur).strip())
    return [p for p in parts if p.strip()]


def build_chapters(text: str, split: str, title_base: str,
                   max_chars: int | None = None) -> list[Chapter]:
    """Текст -> глави.

    ``split``:
      * ``none``   — целият файл е една глава (освен ако ``max_chars`` не е зададено);
      * ``blank``  — главите се делят на 2+ празни реда;
      * ``marker:<PREFIX>`` — нов ред, започващ с PREFIX, отваря глава.

    ``max_chars`` (по избор) — ако текстовете на главите са по-дълги от това,
    всяка глава се реже на части ДО този размер по граници на ИЗРЕЧЕНИЕ.
    Така от един текстов файл без ясни глави се получават нормални по размер
    MP3-ки, без срязани по средата думи/изречения.
    """
    if split == "blank":
        chunks = _split_blank(text)
    elif split.startswith("marker:"):
        chunks = _split_marker(text, split.split(":", 1)[1])
    else:
        chunks = [text.strip()]

    if max_chars:
        chunks = [part for c in chunks for part in split_by_size(c, max_chars)]

    out: list[Chapter] = []
    for i, ctext in enumerate(chunks, 1):
        blocks = [Block(kind=BlockKind.PARAGRAPH, text=p) for p in _paragraphs(ctext)]
        if not blocks:
            continue
        if max_chars and len(chunks) > 1:
            # Няма реални заглавия — имената на файловете стават „книга (част N)“,
            # но НЕ се четат на глас (spoken_title=""): потребителят не иска да
            # чува „част 3“ в аудиото.
            title = f"{title_base} (част {i})"
            out.append(Chapter(index=i, title=title, href=f"text#{i}",
                               blocks=blocks, spoken_title=""))
            continue
        title = blocks[0].text[:80]
        out.append(Chapter(index=i, title=title, href=f"text#{i}", blocks=blocks))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="TXT (UTF-8) -> MP3")
    ap.add_argument("--file", required=True, help="текстов файл в UTF-8")
    ap.add_argument("--engine", choices=["bgmtts", "edge"], default="bgmtts")
    ap.add_argument("--bgmtts-voice", default=BGM_DEFAULT_VOICE, choices=list(BGM_VOICES))
    ap.add_argument("--split", default="none",
                    help="none | blank | marker:<PREFIX>")
    ap.add_argument("--speed", type=float, default=config.ATEMPO_SPEED)
    args = ap.parse_args()

    src = Path(args.file)
    if not src.exists():
        print(f"Няма файл: {src}")
        return 1
    text = src.read_text(encoding="utf-8")

    chapters = build_chapters(text, args.split, src.stem)
    total = len(chapters)

    if args.engine == "bgmtts":
        if BgmTTS is None:
            print("Грешка: bgmtts3 не е инсталиран.")
            return 2
        engine = BgmTTS(voice=args.bgmtts_voice, speed=args.speed)
        voice_tag = f"bg-{args.bgmtts_voice}"
    else:
        from .engines.edge import EdgeTTS
        engine = EdgeTTS(voice=config.VOICE, rate=config.RATE)
        voice_tag = "male"

    out_dir = config.MP3_DIR / safe_name(src.stem)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = Manifest(out_dir / "manifest.json")
    manifest.init(book=src.stem, voice=voice_tag, rate=f"speed={args.speed}")

    ffmpeg_bin()
    print(f"Файл: {src.name}   глави: {total}   глас: [{args.engine}] {voice_tag}")
    for ch in chapters:
        out = out_dir / chapter_filename(ch, total, voice_tag=voice_tag)
        if manifest.is_done(ch.index) and out.exists():
            print(f"[{ch.index}/{total}] {ch.title[:50]} — готово, пропускам")
            continue
        t0 = time.time()
        try:
            build_chapter(ch, engine, out, total=total,
                          workdir=config.SEGMENT_DIR / f"txt{ch.index:03d}",
                          speed=args.speed)
            manifest.mark_done(ch.index, path=out.name,
                               seconds=time.time() - t0, chars=ch.char_count)
            print(f"[{ch.index}/{total}] ✓ {out.name}  ({time.time()-t0:.1f}s)")
        except Exception as exc:  # noqa: BLE001
            manifest.mark_failed(ch.index, f"{type(exc).__name__}: {exc}")
            print(f"[{ch.index}/{total}] ✗ ГРЕШКА: {exc}")
    print(f"\nФайлове: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
