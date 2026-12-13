"""Показва ТОЧНО какво се подава към TTS (след нормализация).

Usage:
    python -m src.dump_speech --chapter 7
    python -m src.dump_speech --chapter 7 --all
"""
from __future__ import annotations

import argparse
import sys

from . import config, lexicon
from .epub_parser import EpubBook
from .extract import load_chapters
from .models import BlockKind
from .normalize_bg import for_speech
from .pipeline import SKIP_KINDS


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--all", action="store_true", help="всички блокове")
    ap.add_argument("--report", default="", help="запиши в UTF-8 файл")
    args = ap.parse_args()

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)

    if not 0 < args.chapter <= len(chapters):
        print("Няма такава глава")
        return 1

    ch = chapters[args.chapter - 1]
    lines = [f"ГЛАВА {ch.index}: {ch.title}", f"Знаци: {ch.char_count}", ""]

    lines.append("--- ЗАГЛАВИЕ (чете се първо) ---")
    lines.append(ch.title)
    lines.append("")

    for i, b in enumerate(ch.blocks, 1):
        if b.kind in SKIP_KINDS:
            lines.append(f"[{i}] ({b.kind.value}) ПРОПУСНАТО")
            lines.append("")
            continue
        text = for_speech(b.text)
        if config.USE_LEXICON:
            text = lexicon.apply(text)
        if not args.all and len(text) > 400:
            text = text[:400] + " …"
        lines.append(f"[{i}] ({b.kind.value})")
        lines.append(text)
        lines.append("")

    body = "\n".join(lines)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(body)
        print(f"Записано в {args.report}")
    else:
        print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
