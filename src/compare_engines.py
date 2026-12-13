"""C5 — сравнение на engine-ите (Edge vs bgmtts) върху една и съща глава.

Синтезира избрана глава с двата engine-а и печата дължини/време, за да се чуят
рамо до рамо. Плюс специални тестови изречения с проблемните думи
(четат / мъжа / вълка), за да се чуе разликата в ударенията.

Usage:
    python -m src.compare_engines --chapter 7
    python -m src.compare_engines --chapter "3 Януари. Гласът"
    python -m src.compare_engines --test-sentences      # само тестовите изречения
    python -m src.compare_engines --chapter 7 --bgmtts-voice woman2
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from . import config
from .audio import concat_to_mp3, ffmpeg_bin, ffprobe_bin, make_silence
from .build import VOICES as EDGE_VOICES
from .chunker import chunks
from .engines.base import TTSEngine
from .engines.edge import EdgeTTS
from .epub_parser import EpubBook
from .extract import load_chapters
from .models import Chapter
from .pipeline import build_chapter

try:
    from .engines.bgmtts import BgmTTS, VOICES as BGM_VOICES, DEFAULT_VOICE as BGM_DEFAULT_VOICE
except Exception:  # noqa: BLE001
    BgmTTS = None  # type: ignore[assignment]
    BGM_VOICES = ("woman", "man")
    BGM_DEFAULT_VOICE = "man"

OUT = config.OUT_DIR / "compare"

# Изречения с думите, по които Edge греши (хиперкоректност).
TEST_SENTENCES = [
    "Те четат книга, а после мъжа поглежда вълка на пътя.",
    "Хората, които мислят, че знаят всичко, най-често грешат.",
    "Мъжът отвори вратата и видя, че децата вече спят.",
]


def _duration(path: Path) -> float:
    r = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=False,
    )
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _pick(chapters: list[Chapter], key: str) -> Chapter | None:
    if key.isdigit():
        i = int(key)
        return chapters[i - 1] if 0 < i <= len(chapters) else None
    for ch in chapters:
        if ch.title.strip().lower() == key.strip().lower():
            return ch
    return None


def _make_engines(args) -> list[tuple[str, TTSEngine, str]]:
    """[(име, engine, voice_tag)] — винаги Edge + bgmtts (ако е наличен)."""
    engines: list[tuple[str, TTSEngine, str]] = [
        ("edge", EdgeTTS(voice=EDGE_VOICES["male"], rate=args.rate), "male"),
    ]
    if BgmTTS is not None:
        engines.append(("bgmtts", BgmTTS(voice=args.bgmtts_voice, speed=args.speed),
                        f"bg-{args.bgmtts_voice}"))
    else:
        print("⚠️  bgmtts3 не е инсталиран — сравнението ще е само с Edge (виж TODO §9).")
    return engines


def _synth_sentences(engine: TTSEngine, sentences: list[str], out: Path,
                     speed: float) -> None:
    """Синтезира списък изречения в един MP3 с паузи (без лексикон/pipeline)."""
    parts: list[Path] = []
    sil = out.with_suffix(".sil.mp3")
    make_silence(sil, 300)
    for i, s in enumerate(sentences, 1):
        for j, chunk in enumerate(chunks(s), 1):
            seg = out.with_suffix(f".s{i}_{j}.mp3")
            engine.synthesize(chunk, str(seg))
            parts.append(seg)
        parts.append(sil)
    concat_to_mp3(parts, out, title="Сравнение", speed=speed)
    for p in parts:
        p.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Edge vs bgmtts сравнение")
    ap.add_argument("--chapter", default="", help="номер или точно заглавие на глава")
    ap.add_argument("--rate", default=config.RATE, help="Edge rate")
    ap.add_argument("--speed", type=float, default=config.ATEMPO_SPEED)
    ap.add_argument("--bgmtts-voice", default=BGM_DEFAULT_VOICE,
                    choices=list(BGM_VOICES))
    ap.add_argument("--test-sentences", action="store_true",
                    help="само тестовите изречения с проблемни думи")
    args = ap.parse_args()

    ffmpeg_bin()
    OUT.mkdir(parents=True, exist_ok=True)
    engines = _make_engines(args)

    # --- режим 1: тестови изречения (четат/мъжа/вълка) ---------------------
    if args.test_sentences or not args.chapter:
        print("=== Тестови изречения (Edge vs bgmtts) ===")
        for s in TEST_SENTENCES:
            print(f"  • {s}")
        for name, engine, _tag in engines:
            out = OUT / f"sent_{name}.mp3"
            t0 = time.time()
            _synth_sentences(engine, TEST_SENTENCES, out, args.speed)
            print(f"  [{name:6}] {out.name}  {_duration(out):5.1f}s "
                  f"({time.time()-t0:.1f}s)")
        if BgmTTS is not None:
            print("\n  bgmtts ударения:")
            for s in TEST_SENTENCES:
                print("   ", engines[-1][1].stress_text(s))  # type: ignore[attr-defined]
        if not args.chapter:
            print(f"\nИзход: {OUT}")
            return 0

    # --- режим 2: цяла глава ----------------------------------------------
    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    total = len(chapters)
    ch = _pick(chapters, args.chapter)
    if ch is None:
        print(f"Няма такава глава: {args.chapter}")
        return 1

    print(f"\n=== Глава: {ch.title}  ({ch.char_count} знака) ===")
    for name, engine, tag in engines:
        out = OUT / f"ch{ch.index:03d}_{name}_{tag}.mp3"
        t0 = time.time()
        build_chapter(ch, engine, out, total=total,
                      workdir=config.SEGMENT_DIR / f"cmp_{name}_{ch.index:03d}",
                      speed=args.speed)
        gen = time.time() - t0
        dur = _duration(out)
        print(f"  [{name:6}] {out.name}")
        print(f"           аудио {dur:6.1f}s   генериране {gen:5.1f}s "
              f"({dur / gen if gen else 0:.1f}× реално)")

    print(f"\nИзход: {OUT}\nПусни ch{ch.index:03d}_edge_*.mp3 vs ch{ch.index:03d}_bgmtts_*.mp3")
    return 0


if __name__ == "__main__":
    sys.exit(main())

