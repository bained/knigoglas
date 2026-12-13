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


def build_chapters(text: str, split: str, title_base: str) -> list[Chapter]:
    if split == "blank":
        chunks = _split_blank(text)
    elif split.startswith("marker:"):
        chunks = _split_marker(text, split.split(":", 1)[1])
    else:
        chunks = [text.strip()]
    out: list[Chapter] = []
    for i, ctext in enumerate(chunks, 1):
        blocks = [Block(kind=BlockKind.PARAGRAPH, text=p) for p in _paragraphs(ctext)]
        title = blocks[0].text[:80] if blocks else f"{title_base} {i}"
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
