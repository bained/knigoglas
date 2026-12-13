"""Нормализация на текст за български TTS.

Word/Calibre артефактите в тази книга правят суровия текст неподходящ за
говорен синтез. Тук се поправят: разкъсани думи и изречения, невидими
интервали, тирета, кавички, съкращения и числа.
"""
from __future__ import annotations

import re

# --- Съкращения и титли ---------------------------------------------------
# ВАЖНО: редът има значение. По-специфичните шаблони отиват ПРЕДИ по-общите,
# иначе 'т.н.' се хваща от 'т.е.'-подобни правила и изяжда следващата дума.
ABBREVIATIONS: list[tuple[str, str]] = [
    (r"\bт\.\s?нар\.", "така наречения"),
    (r"\bт\.\s?н\.", "така нататък"),
    (r"\bт\.\s?е\.", "тоест"),
    (r"\bпр\.\s?н\.\s?е\.", "преди новата ера"),
    (r"\bн\.\s?е\.", "нова ера"),
    (r"\bб\.\s?р\.", "бележка на редактора"),
    (r"\bг-жа\b\.?", "госпожа"),
    (r"\bг-ца\b\.?", "госпожица"),
    (r"\bг-н\b\.?", "господин"),
    (r"\bд-р\b\.?", "доктор"),
    (r"\bпроф\.", "професор"),
    (r"\bдоц\.", "доцент"),
    (r"\bинж\.", "инженер"),
    (r"\bсв\.", "свети"),
    (r"\bизд\.", "издателство"),
    (r"\bнапр\.", "например"),
    (r"\bвж\.", "виж"),
    (r"\bсрв\.", "сравни"),
    (r"\bстр\.", "страница"),
    (r"\bдр\.", "други"),
]

# Бележка под линия в скоби в края на главата - не бива да се чете.
FOOTNOTE_RE = re.compile(r"\((?:[^()]*?в разговор[^()]*?|[^()]*?\b(?:19|20)\d\d\b[^()]*?)\)")

_ROMAN = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8,
    "IX": 9, "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15,
    "XVI": 16, "XVII": 17, "XVIII": 18, "XIX": 19, "XX": 20, "XXI": 21,
}
_NUM_WORDS = {
    1: "първи", 2: "втори", 3: "трети", 4: "четвърти", 5: "пети", 6: "шести",
    7: "седми", 8: "осми", 9: "девети", 10: "десети", 11: "единадесети",
    12: "дванадесети", 13: "тринадесети", 14: "четиринадесети",
    15: "петнадесети", 16: "шестнадесети", 17: "седемнадесети",
    18: "осемнадесети", 19: "деветнадесети", 20: "двадесети",
    21: "двадесет и първи",
}


def _fix_whitespace(text: str) -> str:
    """Разкъсаният от Word текст има нови редове и двойни интервали."""
    text = text.replace("\u00a0", " ")          # nbsp
    text = text.replace("\u200b", "")           # zero-width space
    text = re.sub(r"[ \t\r\n\f\v]+", " ", text)  # всякакъв whitespace -> един интервал
    return text.strip()


def _fix_dashes(text: str) -> str:
    """'живот – точният' -> 'живот — точният'; залепените тирета се разделят."""
    # залепено тире между думи -> с интервали
    text = re.sub(r"(?<=\S)[—–](?=\S)", " — ", text)
    # нормализирай различните тирета до дълго тире
    text = re.sub(r"\s*[–—]\s*", " — ", text)
    # тире в началото на ред (диалог/автор на цитат) -> без водещ интервал
    text = re.sub(r"^\s*—\s*", "— ", text)
    return text


def _fix_quotes(text: str) -> str:
    """Привежда кавичките до български „…“.

    Книгата смесва прави (\") и типографски (“ ”) кавички, а затваряща
    българска кавичка често е грешно записана като „. Затова:
    първата кавичка в двойка става „, втората – “.
    """
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u201e", '"')

    out: list[str] = []
    open_q = True
    for ch in text:
        if ch == '"':
            out.append("„" if open_q else "“")
            open_q = not open_q
        else:
            out.append(ch)
    text = "".join(out)

    # „...„ (две отварящи) -> „...“ ; среща се при '„импулсни гласове„'
    text = re.sub(r"„([^„“]*?)„", r"„\1“", text)
    return text


def _fix_capital_after_particle(text: str) -> str:
    """'Волфганг Фон Гьоте' -> 'Волфганг фон Гьоте' (немски/романски частици).

    Забележка: ``\\b`` в Python regex е ASCII-базиран и не хваща кирилица,
    затова тук се ползва lookbehind вместо граница на дума.
    """
    particles = r"(?:Фон|Ван|Вон|Де|Дел|Ди|Да|Ла|Ле|Ден|Дер|Тер|Ап|Ибн|Ал|Ел)"
    return re.sub(
        rf"(?<=\s)({particles})(\s+)([А-ЯЁ])",
        lambda m: m.group(1).lower() + m.group(2) + m.group(3),
        text,
    )


def _fix_abbreviations(text: str) -> str:
    # 'г.' -> 'година' само след година (1945 г.), за да не пипа 'гр. г.'
    text = re.sub(r"(\d{3,4})\s*г\.(?!\w)", r"\1 година", text)
    for pattern, repl in ABBREVIATIONS:
        text = re.sub(pattern, repl, text)

    # След заместване на съкращение в края на изречение главната буква на
    # следващото изречение остава залепена ('и така нататък Смятаме').
    # Връщаме границата на изречението.
    text = re.sub(
        r"(така нататък|така наречения|така наречените|тоест|нова ера)\s+"
        r"([А-ЯЁ])",
        r"\1. \2",
        text,
    )
    return text


def _drop_footnotes(text: str) -> str:
    """Махни бележката под линия в скоби ('(Робърт Грийн в разговор ... 2019)')."""
    return FOOTNOTE_RE.sub("", text)


def _fix_numbers(text: str) -> str:
    # диапазон от години: 1990-1995 / 1990 – 1995 -> от 1990 до 1995
    text = re.sub(r"\b(\d{3,4})\s*[-–—]\s*(\d{3,4})\b", r"от \1 до \2", text)
    # Глава 3. -> Глава трета
    def _ordinal(m: re.Match[str]) -> str:
        n = int(m.group(2))
        return f"{m.group(1)} {_NUM_WORDS.get(n, str(n))}"

    text = re.sub(r"\b(Глава|Закон|Урок)\s+(\d{1,2})\b", _ordinal, text)
    return text


def _fix_roman(text: str) -> str:
    def _repl(m: re.Match[str]) -> str:
        word = m.group(1).upper()
        val = _ROMAN.get(word)
        return _NUM_WORDS[val] if val in _NUM_WORDS else m.group(1)

    # само standalone римски числа (напр. 'XXI век')
    return re.sub(r"\b([IVX]{1,4})\b(?=\s+(?:век|века|глава))", _repl, text)


def _fix_all_caps(text: str) -> str:
    """'ЕЙБРАХАМ МАСЛОУ' -> 'Ейбрахам Маслоу'.

    TTS чете ВСИЧКИ ГЛАВНИ букви буква по буква или прекалено напрегнато.
    """
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 4 or not all(c.isupper() for c in letters):
        return text

    out = []
    for word in text.split(" "):
        if len(word) > 1 and word.isupper():
            out.append(word[0] + word[1:].lower())
        else:
            out.append(word)
    return " ".join(out)


def clean_inline(raw: str) -> str:
    """Почиства един текстов фрагмент (съдържание на един HTML блок)."""
    text = _fix_whitespace(raw)
    if not text:
        return ""
    text = _drop_footnotes(text)
    text = _fix_quotes(text)
    text = _fix_dashes(text)
    text = _fix_abbreviations(text)
    text = _fix_numbers(text)
    text = _fix_roman(text)
    text = _fix_all_caps(text)
    text = _fix_capital_after_particle(text)
    text = _fix_whitespace(text)  # финално изравняване
    # махни самотни интервали преди пунктуация
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return text.strip()


def for_speech(block_text: str) -> str:
    """Финална подготовка точно преди подаване към TTS."""
    text = block_text
    # дългите поредици от точки -> многоточие с интервал (пауза)
    text = re.sub(r"\.{3,}", "…", text)
    # махни скоби - TTS ги игнорира лошо
    text = text.replace("(", "").replace(")", "")
    # махни останали HTML-подобни остатъци
    text = re.sub(r"<[^>]*>", " ", text)
    return _fix_whitespace(text)
