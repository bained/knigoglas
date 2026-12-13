"""Проверка: има ли дублиран/загубен текст между главите.

Това е най-важната проверка - при нарязване по файлове е лесно да се
дублира или загуби съдържание на границата между две глави.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

from . import config
from .epub_parser import EpubBook
from .extract import load_chapters
from .models import BlockKind


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", default="check.txt")
    args = ap.parse_args()

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)

    lines: list[str] = []

    # 1. Дублирани абзаци между съседни глави
    lines.append("=== ДУБЛИРАНИ АБЗАЦИ МЕЖДУ ГЛАВИ (без бележки) ===")
    dup_count = 0
    for i in range(len(chapters) - 1):
        a = {norm(b.text) for b in chapters[i].blocks
             if len(b.text) > 40 and b.kind is not BlockKind.SOURCE_NOTE}
        b = {norm(x.text) for x in chapters[i + 1].blocks
             if len(x.text) > 40 and x.kind is not BlockKind.SOURCE_NOTE}
        common = a & b
        for c in common:
            dup_count += 1
            lines.append(f"  [{chapters[i].index}] {chapters[i].title[:30]} "
                         f"<-> [{chapters[i+1].index}] {chapters[i+1].title[:30]}")
            lines.append(f"      {c[:100]}...")
    lines.append(f"Общо дублирани: {dup_count}")

    # 2. Празни глави
    lines.append("\n=== ПРАЗНИ ГЛАВИ (0 блока) ===")
    empty = [c for c in chapters if not c.blocks]
    for c in empty:
        lines.append(f"  {c.index}: {c.title}")
    lines.append(f"Общо празни: {len(empty)}")

    # 3. Глави с подозрително малко съдържание
    lines.append("\n=== ГЛАВИ ПОД 200 ЗНАКА ===")
    tiny = [c for c in chapters if 0 < c.char_count < 200]
    for c in tiny:
        lines.append(f"  {c.index}: {c.title} ({c.char_count} зн.)")
    lines.append(f"Общо малки: {len(tiny)}")

    # 4. Повтарящи се части в рамките на една глава
    lines.append("\n=== ВЪТРЕШНИ ПОВТОРЕНИЯ (същият абзац 2+ пъти) ===")
    inner = 0
    for c in chapters:
        texts = [norm(b.text) for b in c.blocks if len(b.text) > 60]
        for t, n in Counter(texts).items():
            if n > 1:
                inner += 1
                lines.append(f"  Глава {c.index} ({c.title[:30]}): x{n}")
                lines.append(f"      {t[:100]}...")
    lines.append(f"Общо вътрешни повторения: {inner}")

    # 5. Остатъци от HTML/артефакти
    lines.append("\n=== ОСТАТЪЦИ (тагове, entities, странни символи) ===")
    bad = 0
    for c in chapters:
        for b in c.blocks:
            t = b.text
            if re.search(r"<[a-zA-Z/]|&[a-z]+;|&#\d+;", t):
                bad += 1
                lines.append(f"  Глава {c.index}: {t[:110]}")
    lines.append(f"Общо остатъци: {bad}")

    # 6. Бележки под линия (не се четат)
    lines.append("\n=== БЕЛЕЖКИ ПОД ЛИНИЯ (изключени от аудиото) ===")
    notes = [(c, b) for c in chapters for b in c.blocks
             if b.kind is BlockKind.SOURCE_NOTE]
    for c, b in notes[:10]:
        lines.append(f"  Глава {c.index}: {b.text[:90]}")
    lines.append(f"Общо бележки: {len(notes)}")

    # 7. Обобщение
    total = sum(c.char_count for c in chapters)
    spoken = sum(len(b.text) for c in chapters for b in c.blocks
                 if b.kind is not BlockKind.SOURCE_NOTE)
    lines.append("\n=== ОБОБЩЕНИЕ ===")
    lines.append(f"Глави: {len(chapters)}")
    lines.append(f"Знаци (всички): {total:,}")
    lines.append(f"Знаци (за озвучаване): {spoken:,}")
    lines.append(f"Очаквано аудио при 14 зн/сек: {spoken / 14 / 60:.1f} мин "
                 f"({spoken / 14 / 3600:.1f} ч)")

    text = "\n".join(lines)
    with open(args.report, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"Записано в {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
