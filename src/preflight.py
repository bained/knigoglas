"""Предварително сканиране (preflight) на текста за неща, които чупят TTS.

Не всяка „странна" буква е проблем — но някои водят до рекурсия/грешка в G2P
нормализатора на bgmtts3 (напр. много дълги думи без интервали, чужди букви),
до нечетими символи или до неверни ударения. Тук събираме сигнали, за да се
поправи текстът ПРЕДИ синтез.

CLI:
    python -m src.preflight --epub              # цялата книга
    python -m src.preflight --file book.txt     # текстов файл
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

# Умлаути/специфични латински/чужди букви, които G2P може да не разпознае.
FOREIGN_LETTERS = set(
    "üöäßÄÖÜẞñÑçÇéèêëáàâãåæøœîïíìóòôõúùûýÿÅÆØŒśźżłćń"
    "ßÐðÞþĳĲŊŋŦŧĐđĦħĿŀĽľŔŕŘřŠšŤťŮůŽž"
)

# Невидими/управляващи символи, които объркват синтеза.
INVISIBLE = {
    "\u200b": "zero-width space",
    "\u200c": "ZWNJ",
    "\u200d": "ZWJ",
    "\u2060": "word joiner",
    "\ufeff": "BOM",
    "\u00ad": "soft hyphen",
    "\u2007": "figure space",
    "\u202f": "narrow nbsp",
}

URL_RE = re.compile(r"(https?://\S+|www\.\S+|\b[\w.-]+@[\w.-]+\.\w+\b)", re.IGNORECASE)
LONG_WORD_CHARS = 30  # без интервал — риск за G2P рекурсия


@dataclass
class Finding:
    kind: str          # кратък код, напр. 'foreign_letter'
    count: int
    samples: list[str] = field(default_factory=list)


@dataclass
class Report:
    total_chars: int = 0
    findings: dict[str, Finding] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, kind: str, samples: list[str], count: int | None = None) -> None:
        f = self.findings.setdefault(kind, Finding(kind, 0, []))
        f.count += count if count is not None else len(samples)
        for s in samples:
            if s not in f.samples and len(f.samples) < 8:
                f.samples.append(s)

    @property
    def has_warnings(self) -> bool:
        return bool(self.findings)

    def text(self) -> str:
        lines = [f"Прегледани знаци: {self.total_chars:,}"]
        if not self.findings:
            lines.append("✅ Не са намерени проблемни конструкции.")
            return "\n".join(lines)
        names = {
            "foreign_letter": "Чужди/умлаут букви (могат да счупят G2P)",
            "invisible": "Невидими/управляващи символи",
            "mixed_script": "Дума със смесена кирилица+латиница",
            "url_or_email": "URL/имейл (ще се прочете буквално)",
            "long_word": f"Думи >{LONG_WORD_CHARS} знака без интервал",
            "double_space": "Двойни интервали",
            "weird_symbol": "Необичайни символи",
        }
        lines.append("⚠️  Намерени потенциални проблеми:")
        for kind, f in sorted(self.findings.items()):
            label = names.get(kind, kind)
            sample = " ".join(repr(s) for s in f.samples[:6])
            lines.append(f"  • {label}: {f.count}  {sample}")
        if self.notes:
            lines.append("")
            lines.extend(f"  ℹ️  {n}" for n in self.notes)
        return "\n".join(lines)


def scan(text: str) -> Report:
    """Сканира един текстов низ и връща Report."""
    rep = Report(total_chars=len(text))

    foreign: Counter[str] = Counter()
    invisible: Counter[str] = Counter()
    weird: Counter[str] = Counter()
    mixed: list[str] = []
    long_words: list[str] = []

    for ch in text:
        if ch in INVISIBLE:
            invisible[ch] += 1
            continue
        if ch in FOREIGN_LETTERS:
            foreign[ch] += 1
            continue
        if ch in "\t\r":
            weird["tab_or_cr"] += 1
            continue
        if ch in "\n":
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("C"):
            invisible["control"] += 1
        elif cat in ("So", "Sk") and ch not in "„“”–—‘’°№":
            weird[ch] += 1

    if foreign:
        rep.add("foreign_letter", [f"{c}×{n}" for c, n in foreign.most_common()],
                count=sum(foreign.values()))
    if invisible:
        rep.add("invisible", [f"{INVISIBLE.get(c, 'control')}×{n}" for c, n in invisible.most_common()],
                count=sum(invisible.values()))
    if weird:
        rep.add("weird_symbol", [f"{repr(c)}×{n}" for c, n in weird.most_common(8)],
                count=sum(weird.values()))

    urls = URL_RE.findall(text)
    if urls:
        rep.add("url_or_email", urls, count=len(urls))

    for m in re.finditer(r"[A-Za-zА-Яа-яЁё0-9'’-]+", text):
        w = m.group(0)
        has_cyr = any("а" <= c.lower() <= "я" or c.lower() == "ё" for c in w)
        has_lat = any("a" <= c.lower() <= "z" for c in w)
        if has_cyr and has_lat:
            mixed.append(w)
        if len(w) > LONG_WORD_CHARS:
            long_words.append(w)
    if mixed:
        rep.add("mixed_script", mixed, count=len(mixed))
    if long_words:
        rep.add("long_word", long_words, count=len(long_words))

    dbl = len(re.findall(r"  +", text))
    if dbl:
        rep.add("double_space", [], count=dbl)

    if long_words:
        rep.notes.append("Много дългите думи могат да вкарат G2P в рекурсия; "
                         "добави ги в data/glossary.json с фонетична форма.")
    if foreign:
        rep.notes.append("Чуждите букви: добави думата в data/glossary.json "
                         "(напр. „Fingerspitzengefühl“ → „Фингершпиценгефюл“).")
    return rep


def scan_file(path: str) -> Report:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return scan(fh.read())


def main() -> int:
    ap = argparse.ArgumentParser(description="Preflight сканиране на текст за TTS")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--file", help="текстов файл (UTF-8)")
    g.add_argument("--epub", action="store_true", help="цялата книга от config.EPUB_PATH")
    ap.add_argument("--report", default="", help="запиши в UTF-8 файл")
    args = ap.parse_args()

    if args.epub:
        from . import config
        from .epub_parser import EpubBook
        from .extract import load_chapters

        with EpubBook(config.EPUB_PATH) as epub:
            chapters = load_chapters(epub)
        text = "\n\n".join(c.text for c in chapters)
    else:
        text = open(args.file, "r", encoding="utf-8", errors="replace").read()

    rep = scan(text)
    out = rep.text()
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
        print(f"Записано в {args.report}")
    else:
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

