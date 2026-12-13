"""Класове на данните, които се движат между стъпките на pipeline-а."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class BlockKind(str, Enum):
    """Тип на текстовия блок - влияе на паузите и на четенето."""

    TITLE = "title"      # заглавие на глава
    QUOTE = "quote"      # цитат в началото (епиграф)
    QUOTE_AUTHOR = "quote_author"
    PARAGRAPH = "paragraph"
    HEADING = "heading"  # подзаглавие (курсив/удебелено в началото на раздел)
    SOURCE_NOTE = "source_note"  # '(Майсторството, „...")' - НЕ се чете


@dataclass
class Block:
    kind: BlockKind
    text: str

    def __str__(self) -> str:  # pragma: no cover - за дебъг
        return f"[{self.kind.value}] {self.text[:70]}"


@dataclass
class Chapter:
    """Една логическа глава, извлечена от EPUB-а.

    ``index`` е 1-базиран пореден номер в книгата (за ID3 track).
    """

    index: int
    title: str
    href: str                      # файлът, в който започва главата
    blocks: list[Block] = field(default_factory=list)
    month: int | None = None       # 1..12 за дневните глави
    day: int | None = None         # 1..31

    @property
    def char_count(self) -> int:
        return sum(len(b.text) for b in self.blocks)

    @property
    def text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)
