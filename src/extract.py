"""Извличане на главите от EPUB-а.

Решава два проблема, специфични за този файл:

1. **Глава, разрязана на два файла.** Някои navPoint-и сочат към същия
   ``.htm`` като следващия (напр. месечен увод + 1-ви ден). Затова взимаме
   HTML-а от файла на главата до файла на СЛЕДВАЩИЯ navPoint.

2. **Липсващ HTML.** Месечните navPoint-и сочат към файла на увода, а дните
   започват от следващия файл - т.е. уводът заема точно един файл.
   Ако два navPoint-а сочат към един и същ файл (както е за ЯНУАРИ -> 1 Януари,
   които са в отделни файлове), няма проблем. Ако някога сочат към един файл,
   първата глава получава целия файл, а втората - празен блок.
"""
from __future__ import annotations

import re
import warnings

from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning

from .config import SKIP_TITLES
from .epub_parser import EpubBook, parse_day, parse_month
from .models import Block, BlockKind, Chapter
from .normalize_bg import clean_inline

BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "div", "li", "blockquote"}

# XHTML-ът в книгата е валиден XML; парсваме го като HTML нарочно (по-толерантно).
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


def _body_of(html: str) -> Tag:
    soup = BeautifulSoup(html, "lxml")
    return soup.body or soup


def _classes(tag: Tag) -> str:
    cls = tag.get("class") or []
    return " ".join(cls) if isinstance(cls, list) else str(cls)


def _classify_blocks(body: Tag) -> list[Block]:
    """Превръща тялото на един HTML документ в подредени блокове."""
    blocks: list[Block] = []
    seen: set[int] = set()

    for el in body.find_all(BLOCK_TAGS):
        # Пропусни контейнери, които съдържат други блокове (напр. div.wordsection)
        if el.name == "div" and el.find(BLOCK_TAGS) is not None:
            continue
        if id(el) in seen:
            continue
        seen.add(id(el))

        raw = "".join(
            str(c) if isinstance(c, NavigableString) else c.get_text()
            for c in el.children
        )
        text = clean_inline(raw)
        if not text:
            continue

        cls = _classes(el).lower()
        is_italic = el.find("i") is not None or el.name in {"i", "em"}
        strong = el.find(["b", "strong"]) is not None

        # Бележка за източника в скоби: '(Майсторството, „Открийте призванието си")'
        # Това е библиографска препратка - не бива да се чете на глас.
        stripped = text.strip()
        if stripped.startswith("(") and stripped.endswith(")") and len(stripped) < 250:
            kind = BlockKind.SOURCE_NOTE
        elif el.name in {"h1", "h2"}:
            kind = BlockKind.TITLE
        elif "msoquote" in cls or "quote" in cls:
            kind = BlockKind.QUOTE
        elif el.name.startswith("h") or (is_italic and not strong and len(text) < 120):
            kind = BlockKind.HEADING
        else:
            kind = BlockKind.PARAGRAPH

        blocks.append(Block(kind=kind, text=text))

    return blocks


def _is_quote_author(block: Block) -> bool:
    """'— ЕЙБРАХАМ МАСЛОУ' е авторът на епиграфа."""
    t = block.text.strip()
    return bool(t) and t[0] in "—–-" and len(t) < 80 and not t.endswith(".")


def load_chapters(epub: EpubBook, *, merge_split_sources: bool = True) -> list[Chapter]:
    """Връща всички глави в реда от TOC-а, с извлечени блокове."""
    points = epub.nav_points()
    spine = epub.spine_order()

    # Fallback за EPUB 3 без toc.ncx: приемаме всяка spine-точка за глава.
    if not points and spine:
        points = [(f"Глава {i + 1}", href) for i, href in enumerate(spine)]

    # някои .htm може да не са в navPoints; за сигурност ползваме spine реда
    spine_pos = {href: i for i, href in enumerate(spine)}

    chapters: list[Chapter] = []
    for i, (title, href) in enumerate(points):
        if title in SKIP_TITLES:
            continue

        # HTML: от този href до href-а на следващия navPoint (вкл. междинни файлове)
        next_href = None
        for _, nxt in points[i + 1:]:
            if nxt != href:
                next_href = nxt
                break

        parts = [href]
        if merge_split_sources and next_href and href in spine_pos and next_href in spine_pos:
            start, end = spine_pos[href], spine_pos[next_href]
            # всички файлове между тях (без крайния)
            parts = spine[start:end] if end > start else [href]

        blocks: list[Block] = []
        for part in parts:
            try:
                html = epub.read(part)
            except KeyError:
                continue
            blocks.extend(_classify_blocks(_body_of(html)))

        # първият TITLE блок е заглавието на главата - нека не се дублира
        if blocks and blocks[0].kind is BlockKind.TITLE:
            blocks.pop(0)

        # маркирай автора на епиграфа
        for j, b in enumerate(blocks[:-1]):
            if b.kind is BlockKind.QUOTE and _is_quote_author(blocks[j + 1]):
                blocks[j + 1].kind = BlockKind.QUOTE_AUTHOR

        month, day = parse_day(title)
        if month is None:
            month = parse_month(title)

        chapters.append(
            Chapter(
                index=len(chapters) + 1,
                title=title,
                href=href,
                blocks=blocks,
                month=month,
                day=day,
            )
        )

    return chapters
