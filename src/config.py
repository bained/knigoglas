"""Конфигурация за EPUB -> MP3 pipeline-а.

Всички пътища и настройки на гласа са събрани тук, за да не се пипат
останалите модули при смяна на глас/скорост.
"""
from __future__ import annotations

from pathlib import Path

# --- Пътища ---------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
EPUB_PATH = ROOT / "Zakoni_za_vseki_den-Robyrt_Griin.epub"
OUT_DIR = ROOT / "out"
TEXT_DIR = OUT_DIR / "text"
SEGMENT_DIR = OUT_DIR / "segments"
MP3_DIR = OUT_DIR / "mp3"
DEMO_DIR = OUT_DIR / "demo"
LOG_DIR = ROOT / "logs"
DATA_DIR = ROOT / "data"

# --- Lexicon (фонетично пренаписване преди TTS) ---------------------------
USE_LEXICON = True
LEXICON_TSV = DATA_DIR / "lexicon.tsv"
GLOSSARY_JSON = DATA_DIR / "glossary.json"

# --- ffmpeg ---------------------------------------------------------------
# Ако ffmpeg НЕ е в PATH (напр. Windows сесия, стартирана преди инсталация),
# тези места се проверяват. Може да се зададе и през env FFMPEG_BIN (пълен
# път до ffmpeg.exe) — тогава той има предимство.
FFMPEG_FALLBACK_DIRS = [
    Path(r"C:\ffmpeg-7.1\ffmpeg-7.1-full_build\bin"),
    Path.home() / "ffmpeg" / "bin",
]

# --- Метаданни за ID3 тагове ---------------------------------------------
BOOK_TITLE = "Закони за всеки ден"
BOOK_AUTHOR = "Робърт Грийн"
BOOK_ALBUM = BOOK_TITLE

# --- Настройки на гласа (Edge TTS) ---------------------------------------
VOICE = "bg-BG-BorislavNeural"   # мъжки; алтернатива: bg-BG-KalinaNeural
RATE = "-5%"                     # темпо на САМИЯ TTS (променя и интонацията)
VOLUME = "+0%"
PITCH = "+0Hz"                   # не се пипа - влошава натуралността

# --- Темпо след синтеза (atempo) ------------------------------------------
# Скорост без промяна на тембъра: прилага се във ffmpeg върху готовото аудио.
#   1.0  = изключено (натурално темпо на TTS)
#   0.95 = 5% по-бавно, 1.25 = 25% по-бързо
# Допустим диапазон на един atempo е 0.5..2.0; извън него филтърът се верижира
# автоматично (напр. 3.0 -> atempo=2,atempo=1.5).
ATEMPO_SPEED = 1.0

# --- Паузи между блокове (ms) --------------------------------------------
PAUSE_AFTER_TITLE_MS = 600
PAUSE_AFTER_QUOTE_MS = 400
PAUSE_BETWEEN_PARAGRAPHS_MS = 250
PAUSE_BETWEEN_SEGMENTS_MS = 120

# --- Audio / MP3 ----------------------------------------------------------
SAMPLE_RATE = 24000
MP3_BITRATE = "64k"
LOUDNORM = "loudnorm=I=-18:TP=-2:LRA=11"

# --- Обработка на текста -------------------------------------------------
# Колко знака най-много на една TTS заявка. Edge TTS понася големи текстове,
# но по-малките парчета дават по-надежден retry и равномерни паузи.
MAX_CHARS_PER_REQUEST = 2000

# Глави, които не бива да се озвучават.
SKIP_TITLES = {"Съдържание"}
