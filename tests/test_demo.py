"""Тестове за демо-подбора на глави (без синтез)."""
from __future__ import annotations

from src.models import Block, BlockKind, Chapter
from src.portable.core import _pick_demo_chapters


def _mk(i: int, chars: int) -> Chapter:
    return Chapter(index=i, title=f"Глава {i}", href=f"x#{i}",
                   blocks=[Block(kind=BlockKind.PARAGRAPH, text="а" * chars)])


def test_pick_demo_returns_requested_count() -> None:
    chapters = [_mk(i, 500) for i in range(1, 21)]
    picked = _pick_demo_chapters(chapters, 3)
    assert len(picked) == 3
    assert len({c.index for c in picked}) == 3


def test_pick_demo_avoids_very_long() -> None:
    chapters = [_mk(i, 500) for i in range(1, 20)]
    chapters.append(_mk(99, 12000))       # огромна (Предговор)
    picked = _pick_demo_chapters(chapters, 3)
    assert all(c.char_count <= 3000 for c in picked)


def test_pick_demo_all_when_few() -> None:
    chapters = [_mk(1, 500), _mk(2, 600)]
    assert len(_pick_demo_chapters(chapters, 5)) == 2
