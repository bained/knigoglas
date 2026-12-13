"""Отчита непознатите (OOV) думи, които лексиконът не покрива.

Пуска се върху цялата книга; за всяка дума извън ``lexicon.tsv``/``glossary``
брои срещанията и записва ``out/lexicon/oov.txt``. Така лесно се вижда какво
да се добави, за да покрием ~90% от текста.

Usage:
    python -m src.lexicon_report
    python -m src.lexicon_report --min-count 3 --report oov.txt
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

from . import config, lexicon
from .epub_parser import EpubBook
from .extract import load_chapters
from .models import BlockKind


def main() -> int:
    ap = argparse.ArgumentParser(description="OOV отчет за лексикона")
    ap.add_argument("--min-count", type=int, default=1, help="покажи само думи с >= N срещания")
    ap.add_argument("--report", default="", help="изходен файл (по подразбиране out/lexicon/oov.txt)")
    args = ap.parse_args()

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)

    glossary = lexicon.load_glossary()
    lex = lexicon.load_lexicon()

    oov: Counter[str] = Counter()
    total_words = 0
    covered = 0

    for ch in chapters:
        for b in ch.blocks:
            if b.kind is BlockKind.SOURCE_NOTE:
                continue
            # glossary фрази първо (както при apply)
            for m in lexicon.WORD_RE.finditer(b.text):
                total_words += 1
                w = m.group(0).lower()
                if w in lex:
                    covered += 1
                elif m.group(0) in glossary or w in {k.lower() for k in glossary}:
                    covered += 1
                else:
                    oov[w] += 1

    # запиши OOV думите заедно с честотата им
    out = config.OUT_DIR / "lexicon" / "oov.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    items = [(w, n) for w, n in oov.items() if n >= args.min_count]
    items.sort(key=lambda x: (-x[1], x[0]))
    out.write_text("".join(f"{w}\t{n}\n" for w, n in items), encoding="utf-8")
    pct = 100 * covered / total_words if total_words else 0
    print(f"Думи: {total_words:,}   покрити: {covered:,} ({pct:.1f}%)   OOV уникални: {len(oov):,}")
    print(f"Записано: {out}  ({len(items)} думи с >= {args.min_count} срещания)")
    print("\nТоп OOV:")
    for w, n in items[:30]:
        print(f"  {n:5d}  {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
