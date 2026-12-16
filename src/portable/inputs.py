"""Зареждане на глави от различни входове (EPUB, TXT) в единен вид.

Връща списък от ``Chapter`` + метаданни, независимо от формата. Така ядрото и
интерфейсът работят с един и същ модел на данните.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..models import Chapter


@dataclass
class LoadedInput:
    source: Path
    kind: str                       # "epub" | "txt"
    chapters: list[Chapter]
    title: str = ""
    author: str = ""

    @property
    def total(self) -> int:
        return len(self.chapters)


def _load_epub(path: Path) -> LoadedInput:
    from ..epub_parser import EpubBook
    from ..extract import load_chapters

    with EpubBook(path) as epub:
        chapters = load_chapters(epub)
        meta = epub.metadata()
    return LoadedInput(source=path, kind="epub", chapters=chapters,
                       title=meta.get("title", ""), author=meta.get("author", ""))


def _load_txt(path: Path, split: str,
              max_chars: int | None = None) -> LoadedInput:
    from ..from_text import build_chapters

    text = path.read_text(encoding="utf-8")
    chapters = build_chapters(text, split, path.stem, max_chars=max_chars)
    return LoadedInput(source=path, kind="txt", chapters=chapters, title=path.stem)


def load_input(path: str | Path, *, split: str = "none",
               max_chars: int | None = None) -> LoadedInput:
    """Зарежда вход: ``.epub`` или ``.txt`` (UTF-8).

    ``max_chars`` важи само за TXT: реже дългите текстове на части по граници
    на изречение (вж. ``from_text.build_chapters``).
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Няма такъв файл: {p}")
    suffix = p.suffix.lower()
    if suffix == ".epub":
        return _load_epub(p)
    if suffix in (".txt", ".text", ".md"):
        return _load_txt(p, split, max_chars)
    raise ValueError(f"Неподдържан формат: {suffix} (очаквам .epub или .txt)")
