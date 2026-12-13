"""Фонетично пренаписване за български преди TTS.

Edge TTS ИГНОРИРА Unicode маркери за ударение (U+0300) — измерено: `мъжъ` и
`мъжъ̀` звучат идентично. Затова единственият работещ канал е **самият текст**:
думите се пренаписват фонетично (напр. `четат` -> `четът`, `Амор Фати`).

Източници на пренаписани форми, по приоритет:
  1. ``glossary.json`` — ръчни поправки/външни думи (приоритет над всичко).
  2. ``lexicon.tsv``   — дума -> фонетична форма (генерира се с ``lexicon_build``).

Думите, които не са в нито един източник, остават непокътнати и се записват в
``out/lexicon/oov.txt`` (за ръчно добавяне). Homographs без изрична форма не се
гадаят — по-добре неутрално, отколкото грешно.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

from . import config

# word token: кирилица/латиница + апостроф/тире в думата
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё\u0400-\u04FF]+(?:['’-][A-Za-zА-Яа-яЁё]+)*")


def _read_tsv(path: Path) -> dict[str, str]:
    """Чете 'дума<TAB>форма' (по желание коментари с #)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        word = parts[0].strip()
        form = parts[1].strip()
        if word and form and word != form:
            out[word] = form
    return out


@functools.lru_cache(maxsize=1)
def load_lexicon() -> dict[str, str]:
    """Зарежда лексикона (веднъж) — ключове в lowercase."""
    raw = _read_tsv(config.LEXICON_TSV)
    return {k.lower(): v for k, v in raw.items()}


@functools.lru_cache(maxsize=1)
def load_glossary() -> dict[str, str]:
    """Зарежда glossary.json (веднъж) — ключове както са (може многословни)."""
    if not config.GLOSSARY_JSON.exists():
        return {}
    try:
        data = json.loads(config.GLOSSARY_JSON.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return {str(k): str(v) for k, v in data.items() if k and v and not str(k).startswith("_")}


def _match_case(src: str, form: str) -> str:
    """Пренася капитализацията: 'Четат' -> 'Четът'."""
    if src.isupper() and len(src) > 1:
        return form.upper()
    if src[:1].isupper():
        return form[:1].upper() + form[1:]
    return form


def _apply_glossary(text: str, glossary: dict[str, str]) -> str:
    """Многословни фрази от glossary първо (регистронезависимо, на граница на дума)."""
    if not glossary:
        return text
    # по-дългите фрази първи, за да не ги „изяде“ по-къса
    for phrase in sorted(glossary, key=len, reverse=True):
        repl = glossary[phrase]
        pattern = re.compile(
            r"(?<![А-Яа-яЁёA-Za-z])" + re.escape(phrase) + r"(?![А-Яа-яЁёA-Za-z])",
            re.IGNORECASE,
        )
        text = pattern.sub(lambda m: _match_case(m.group(0), repl), text)
    return text


def apply(text: str, *, collect_oov: set[str] | None = None) -> str:
    """Пренаписва думите в ``text`` според glossary + lexicon."""
    if not text:
        return text

    glossary = load_glossary()
    lexicon = load_lexicon()

    # 1) цели фрази от glossary (напр. чужди имена)
    text = _apply_glossary(text, glossary)

    # 2) дума по дума от lexicon + събиране на OOV
    def _repl(m: re.Match[str]) -> str:
        word = m.group(0)
        key = word.lower()
        if key in lexicon:
            return _match_case(word, lexicon[key])
        if collect_oov is not None:
            collect_oov.add(word)
        return word

    return WORD_RE.sub(_repl, text)


def write_oov(words: set[str], path: Path | None = None) -> Path:
    """Записва непознатите думи (за ръчно добавяне в lexicon.tsv)."""
    path = path or (config.OUT_DIR / "lexicon" / "oov.txt")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(sorted(words, key=str.lower)) + ("\n" if words else ""),
        encoding="utf-8",
    )
    return path
