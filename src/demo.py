"""ДЕМО: озвучава няколко разнообразни глави, за да се чуе качеството.

Usage:
    python -m src.demo                       # 2 глави (бързо демо)
    python -m src.demo --all-picks           # 4 разнообразни глави
    python -m src.demo --voice female        # bg-BG-KalinaNeural (женски)
    python -m src.demo --rate -5%            # по-бавно
    python -m src.demo --indices 5 7 4 3     # конкретни глави
    python -m src.demo --text "пробен текст" # само един текст (най-бързо)
    python -m src.demo --speed-check         # измери темпото на глава
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import config
from .audio import concat_to_mp3, ffmpeg_bin, ffprobe_bin, make_silence
from .chunker import chunks
from .engines.edge import EdgeTTS

try:
    from .engines.bgmtts import BgmTTS, VOICES as BGM_VOICES, DEFAULT_VOICE as BGM_DEFAULT_VOICE
except Exception:  # noqa: BLE001
    BgmTTS = None  # type: ignore[assignment]
    BGM_VOICES = ("woman", "man")
    BGM_DEFAULT_VOICE = "man"
from .epub_parser import EpubBook
from .extract import load_chapters
from .pipeline import build_chapter, chapter_filename

# Главите се избират, за да покрият различните типове съдържание:
#   * къса дневна глава с епиграф
#   * глава с диалог/кавички и дълъг текст
#   * месечен увод (курсив подзаглавие, по-дълъг)
#   * най-дългата глава (Предговор) - проверка за обрязване
DEMO_PICKS = {
    "short_day": "2 Януари. Преоткрийте детското си увлечение",
    "classic_day": "3 Януари. Гласът",
    "month_intro": "ЯНУАРИ. Житейската ви задача",
    "longest": "Предговор",
}

VOICES = {
    "male": "bg-BG-BorislavNeural",
    "female": "bg-BG-KalinaNeural",
}


def _pick(chapters, title: str):
    for ch in chapters:
        if ch.title.strip() == title.strip():
            return ch
    return None


DEFAULT_TEXT = (
    "Начинът да възстановим смисъла и стойността на живота е да "
    "възстановим силата на опита. Той е забелязал, че децата от много "
    "ранна възраст знаят точно какво харесват и какво не харесват. "
    "Това е изключително човешко и силно."
)


def _synth_text(engine: EdgeTTS, text: str, out: Path,
                speed: float = config.ATEMPO_SPEED) -> None:
    """Синтезира свободен текст (за бърза проверка на гласа)."""
    parts: list[Path] = []
    silent = out.with_suffix(".sil.mp3")
    make_silence(silent, 150)
    for i, chunk in enumerate(chunks(text), 1):
        seg = out.with_suffix(f".{i}.mp3")
        engine.synthesize(chunk, str(seg))
        parts.append(seg)
        parts.append(silent)
    concat_to_mp3(parts, out, title="Демо текст", speed=speed)
    for p in parts:
        p.unlink(missing_ok=True)


def _duration(path: Path) -> float:
    import subprocess

    res = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=False,
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description="Демо на Edge TTS върху реални глави")
    ap.add_argument("--voice", choices=sorted(VOICES), default="male")
    ap.add_argument("--engine", choices=["edge", "bgmtts"], default="bgmtts",
                    help="bgmtts (локален) или edge (облак)")
    ap.add_argument("--bgmtts-voice", default=BGM_DEFAULT_VOICE,
                    choices=list(BGM_VOICES),
                    help="глас за --engine bgmtts (woman/man)")
    ap.add_argument("--rate", default=config.RATE, help="напр. -5%%, +0%%, -10%%")
    ap.add_argument("--speed", type=float, default=config.ATEMPO_SPEED,
                    help="темпо след синтез чрез atempo (1.0=изкл., 0.9=-10%%, 1.25=+25%%); "
                         "запазва тембъра")
    ap.add_argument("--indices", nargs="*", type=int, help="конкретни номера на глави")
    ap.add_argument("--all-picks", action="store_true",
                    help="озвучи всичките 4 примерни глави (по подразбиране: 2)")
    ap.add_argument("--text", default="", help="синтезирай само този текст")
    ap.add_argument("--speed-check", action="store_true",
                    help="измери реалното темпо (знака/сек) на една глава")
    args = ap.parse_args()

    ffmpeg_bin()  # ранна проверка
    config.DEMO_DIR.mkdir(parents=True, exist_ok=True)

    if args.engine == "bgmtts":
        if BgmTTS is None:
            print("Грешка: пакетът bgmtts3 не е инсталиран (виж TODO §9).")
            return 2
        voice = args.bgmtts_voice
        voice_tag = f"bg-{voice}"
        engine = BgmTTS(voice=args.bgmtts_voice, speed=args.speed)
    else:
        voice = VOICES[args.voice]
        voice_tag = args.voice
        engine = EdgeTTS(voice=voice, rate=args.rate)
    print(f"Глас: [{args.engine}] {voice}   rate: {args.rate}   speed: {args.speed:g}x")
    print(f"Изход: {config.DEMO_DIR}\n")

    # --- режим 1: свободен текст -----------------------------------------
    if args.text:
        out = config.DEMO_DIR / "text_demo.mp3"
        t0 = time.time()
        _synth_text(engine, args.text, out, speed=args.speed)
        print(f"-> {out.name} ({time.time() - t0:.1f} s)")
        return 0

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    total = len(chapters)
    print(f"Глави в книгата: {total}")

    # --- режим 2: измерване на темпото -----------------------------------
    if args.speed_check:
        idx = args.indices[0] if args.indices else 7
        ch = chapters[idx - 1]
        out = config.DEMO_DIR / f"speed_{idx}.mp3"
        t0 = time.time()
        build_chapter(ch, engine, out, total=total,
                      workdir=config.SEGMENT_DIR / f"speed{idx:03d}",
                      speed=args.speed)
        wall = time.time() - t0
        dur = _duration(out)
        letters = len(ch.text)
        rate = letters / dur if dur else 0
        print(f"Глава {idx}: {ch.title}")
        print(f"  знаци: {letters}")
        print(f"  аудио: {dur:.1f} s  ({rate:.1f} знака/сек)")
        print(f"  генериране: {wall:.1f} s ({dur / wall:.1f}x по-бързо от реалното)")
        spoken = sum(len(b.text) for c in chapters for b in c.blocks
                     if b.kind.value != "source_note")
        print(f"\nПрогноза за цялата книга ({spoken:,} знака):")
        if rate:
            print(f"  ~{spoken / rate / 60:.0f} мин аудио ({spoken / rate / 3600:.1f} ч)")
        if wall:
            print(f"  ~{spoken / (letters / wall) / 60:.0f} мин генериране")
        return 0

    # --- режим 3: реални глави -------------------------------------------
    if args.indices:
        selected = [chapters[i - 1] for i in args.indices if 0 < i <= total]
    else:
        keys = list(DEMO_PICKS) if args.all_picks else ["classic_day", "month_intro"]
        selected = [c for c in (_pick(chapters, DEMO_PICKS[k]) for k in keys) if c]

    if not selected:
        print("Не намерих глави за демото.")
        return 1

    started = time.time()
    for n, ch in enumerate(selected, 1):
        out = config.DEMO_DIR / chapter_filename(ch, total, voice_tag=voice_tag)
        print(f"[{n}/{len(selected)}] {ch.title}")
        print(f"        {ch.char_count} знака, {len(ch.blocks)} блока")

        t0 = time.time()
        build_chapter(ch, engine, out, total=total,
                      workdir=config.SEGMENT_DIR / f"demo{ch.index:03d}",
                      speed=args.speed)
        dur = time.time() - t0
        size_kb = out.stat().st_size / 1024 if out.exists() else 0
        print(f"        -> {out.name}  ({size_kb:.0f} KB, {dur:.1f} s)\n")

    print(f"Готово за {time.time() - started:.1f} s.")
    print(f"Пусни файловете от: {config.DEMO_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
