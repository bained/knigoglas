"""Диагностика: как изглежда извлеченият текст (без TTS).

Usage:
    python -m src.dump_text            # обобщение на всички глави
    python -m src.dump_text --show 3   # пълния текст на глава 3
    python -m src.dump_text --out all  # запиши всички глави в out/text/
"""
from __future__ import annotations

import argparse
import sys

from . import config
from .epub_parser import EpubBook
from .extract import load_chapters
from .pipeline import safe_name


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, default=0, help="покажи пълния текст на глава N")
    ap.add_argument("--out", choices=["all"], help="запиши всички глави в out/text/")
    ap.add_argument("--report", default="", help="запиши изхода в UTF-8 файл")
    ap.add_argument("--max-lines", type=int, default=60)
    args = ap.parse_args()

    if args.report:
        from contextlib import redirect_stdout
        from pathlib import Path

        with open(args.report, "w", encoding="utf-8") as fh, redirect_stdout(fh):
            return _run(args)
    return _run(args)


def _run(args: argparse.Namespace) -> int:

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)

    print(f"Глави: {len(chapters)}")
    total = sum(c.char_count for c in chapters)
    print(f"Общо знаци: {total:,}")
    print()

    if args.show:
        if not 0 < args.show <= len(chapters):
            print("Няма такава глава")
            return 1
        ch = chapters[args.show - 1]
        print(f"=== Глава {args.show} ===")
        print(f"Заглавие: {ch.title}")
        print(f"Месец/ден: {ch.month}/{ch.day}   Знаци: {ch.char_count}")
        print("-" * 70)
        for b in ch.blocks:
            print(f"[{b.kind.value}] {b.text}")
            print()
        return 0

    if args.out == "all":
        config.TEXT_DIR.mkdir(parents=True, exist_ok=True)
        for ch in chapters:
            name = f"{ch.index:03d}_{safe_name(ch.title)}.txt"
            (config.TEXT_DIR / name).write_text(
                f"{ch.title}\n\n{ch.text}\n", encoding="utf-8"
            )
        print(f"Записани в {config.TEXT_DIR}")
        return 0

    for ch in chapters[: args.max_lines]:
        print(f"{ch.index:3d} | m={str(ch.month):>4} d={str(ch.day):>4} | "
              f"{ch.char_count:6d} | {len(ch.blocks):3d} blk | {ch.title}")
    if len(chapters) > args.max_lines:
        print(f"... още {len(chapters) - args.max_lines} глави")
    return 0


if __name__ == "__main__":
    sys.exit(main())

