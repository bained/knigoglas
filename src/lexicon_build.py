"""Изгражда data/lexicon.tsv от топ честотните думи на книгата.

Не „измисля“ фонетика — създава шаблон с топ думите (коментар), а съществуващите
записи се запазват. Реалните пренаписани форми се добавят ръчно (или от друг
източник: балгарски речник с ударения/фонеми).

Usage:
    python -m src.lexicon_build --top 300      # покажи топ 300 думи + запиши шаблон
    python -m src.lexicon_build --top 0        # само истинския речник (без шаблон)
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter

from . import config
from .epub_parser import EpubBook
from .extract import load_chapters
from .lexicon import WORD_RE, _read_tsv
from .models import BlockKind

STOP_MIN_LEN = 3


def word_freq() -> Counter[str]:
    """Честотен речник на думите (lowercase) от цялата книга."""
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    cnt: Counter[str] = Counter()
    for ch in chapters:
        for b in ch.blocks:
            if b.kind is BlockKind.SOURCE_NOTE:
                continue
            for m in WORD_RE.finditer(b.text):
                w = m.group(0).lower()
                if len(w) >= STOP_MIN_LEN:
                    cnt[w] += 1
    return cnt


def main() -> int:
    ap = argparse.ArgumentParser(description="Шаблон за лексикон от книгата")
    ap.add_argument("--top", type=int, default=300, help="колко топ-думи да покаже")
    ap.add_argument("--report", default="", help="запиши отчета в UTF-8 файл")
    args = ap.parse_args()

    if args.report:
        from contextlib import redirect_stdout

        with open(args.report, "w", encoding="utf-8") as fh, redirect_stdout(fh):
            return _run(args)
    return _run(args)


def _run(args: argparse.Namespace) -> int:
    freq = word_freq()
    existing = {k.lower() for k in _read_tsv(config.LEXICON_TSV)}
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)

    lines = [
        "# дума<TAB>фонетична_форма  (генерирано/поддържано ръчно)",
        "# Формите САМО в коментари не се прилагат — разкоментирай и попълни.",
        "# Пример:",
        "# четат\tчетът",
        "# мъжа\tмъжъ",
        "",
    ]
    # съществуващите активни записи се запазват
    for line in config.LEXICON_TSV.read_text(encoding="utf-8").splitlines() if config.LEXICON_TSV.exists() else []:
        if line.strip() and not line.lstrip().startswith("#") and "\t" in line:
            lines.append(line)

    shown = 0
    for w, n in freq.most_common(args.top):
        if w in existing:
            continue
        lines.append(f"# {w}\t{w}\t# {n} срещания")
        shown += 1

    config.LEXICON_TSV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Речник: {config.LEXICON_TSV}")
    print(f"Уникални думи: {len(freq):,}")
    print(f"Топ думи за преглед: {shown}")
    print("\nТоп 30:")
    for w, n in freq.most_common(30):
        print(f"  {n:5d}  {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
