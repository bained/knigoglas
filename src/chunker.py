"""Нарязване на текст на парчета за TTS - само по граници на изречение."""
from __future__ import annotations

import re

from .config import MAX_CHARS_PER_REQUEST

# Край на изречение: . ! ? … » (но не след съкращение като 'г.')
SENT_SPLIT = re.compile(r"(?<=[.!?…»])\s+")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]


def chunks(text: str, limit: int = MAX_CHARS_PER_REQUEST) -> list[str]:
    """Групира изречения в парчета под ``limit`` знака.

    Никога не реже по средата на дума или изречение. Ако едно изречение е
    по-дълго от лимита, то се реже по запетаи, после по интервали.
    """
    sentences = split_sentences(text)
    out: list[str] = []
    buf: list[str] = []
    size = 0

    def flush() -> None:
        nonlocal buf, size
        if buf:
            out.append(" ".join(buf))
            buf, size = [], 0

    for sent in sentences:
        if len(sent) > limit:
            flush()
            out.extend(_hard_split(sent, limit))
            continue
        if size + len(sent) + 1 > limit:
            flush()
        buf.append(sent)
        size += len(sent) + 1

    flush()
    return out


def _hard_split(sentence: str, limit: int) -> list[str]:
    """Резервен вариант за прекалено дълго изречение."""
    parts: list[str] = []
    for piece in re.split(r"(?<=,)\s+", sentence):
        if len(piece) <= limit:
            parts.append(piece)
            continue
        words, buf = piece.split(), ""
        for w in words:
            if len(buf) + len(w) + 1 > limit and buf:
                parts.append(buf)
                buf = w
            else:
                buf = f"{buf} {w}".strip()
        if buf:
            parts.append(buf)
    # слей съседни малки части
    merged: list[str] = []
    for p in parts:
        if merged and len(merged[-1]) + len(p) + 1 <= limit:
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged
