"""Пълна конверсия на книгата: EPUB -> MP3 за всяка глава.

Usage:
    python -m src.build --dry-run          # план + прогноза, без синтез
    python -m src.build                    # всички глави (с resume)
    python -m src.build --month 1          # само Януари
    python -m src.build --range 1 50       # глави 1..50
    python -m src.build --retry-failed     # само провалените
    python -m src.build --voice female     # друг глас
    python -m src.build --limit 5          # само първите 5 (за тест)
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import config
from .audio import ffmpeg_bin
from .engines.edge import EdgeTTS

try:
    from .engines.bgmtts import BgmTTS, VOICES as BGM_VOICES, DEFAULT_VOICE as BGM_DEFAULT_VOICE
except Exception:  # noqa: BLE001
    BgmTTS = None  # type: ignore[assignment]
    BGM_VOICES = ("woman", "man")
    BGM_DEFAULT_VOICE = "man"
from .epub_parser import EpubBook
from .extract import load_chapters
from .manifest import Manifest
from .models import Chapter
from .pipeline import build_chapter, chapter_filename, spoken_chars

VOICES = {"male": "bg-BG-BorislavNeural", "female": "bg-BG-KalinaNeural"}
CHARS_PER_SEC = 13.3  # измерено при -5%


def fmt_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}ч {m}м"
    if m:
        return f"{m}м {s}с"
    return f"{s}с"


def select(chapters: list[Chapter], args) -> list[Chapter]:
    out = chapters
    if args.month:
        out = [c for c in out if c.month == args.month]
    if args.range:
        lo, hi = args.range
        out = [c for c in out if lo <= c.index <= hi]
    if args.limit:
        out = out[: args.limit]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="EPUB -> MP3 за цялата книга")
    ap.add_argument("--voice", choices=sorted(VOICES), default="male")
    ap.add_argument("--engine", choices=["edge", "bgmtts"], default="bgmtts",
                    help="bgmtts (локален, 6 гласа, ML ударения — по подразбиране) "
                         "или edge (облак, 2 гласа)")
    ap.add_argument("--bgmtts-voice", default=BGM_DEFAULT_VOICE,
                    choices=list(BGM_VOICES),
                    help="глас за --engine bgmtts (woman/man)")
    ap.add_argument("--rate", default=config.RATE,
                    help="темпо на TTS (напр. -5%%, +0%%); променя и интонацията")
    ap.add_argument("--speed", type=float, default=config.ATEMPO_SPEED,
                    help="темпо след синтез чрез atempo (1.0=изкл., 0.9=-10%%, 1.25=+25%%); "
                         "запазва тембъра")
    ap.add_argument("--month", type=int, help="само един месец (1..12)")
    ap.add_argument("--range", nargs=2, type=int, metavar=("FROM", "TO"))
    ap.add_argument("--limit", type=int, help="обработи само първите N глави")
    ap.add_argument("--dry-run", action="store_true", help="само план, без синтез")
    ap.add_argument("--preflight", action="store_true",
                    help="сканирай текста за опасни неща (умлаути, дълги думи, URL) преди синтез")
    ap.add_argument("--strict", action="store_true",
                    help="с --preflight: спри, ако има предупреждения")
    ap.add_argument("--retry-failed", action="store_true",
                    help="повтори само провалените глави")
    ap.add_argument("--force", action="store_true", help="пре-генерирай и готовите")
    args = ap.parse_args()

    if args.engine == "bgmtts":
        if BgmTTS is None:
            print("Грешка: пакетът bgmtts3 не е инсталиран (виж TODO §9).")
            return 2
        voice = args.bgmtts_voice
        voice_tag = f"bg-{voice}"
    else:
        voice = VOICES[args.voice]
        voice_tag = args.voice
    config.MP3_DIR.mkdir(parents=True, exist_ok=True)
    # отделен манифест за всеки engine — Edge и bgmtts не си пречат
    manifest_name = "manifest.json" if args.engine == "edge" else "manifest_bgmtts.json"
    manifest = Manifest(config.MP3_DIR / manifest_name)

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
        meta = epub.metadata()

    total = len(chapters)
    manifest.init(book=meta.get("title", ""), voice=voice,
                  rate=(f"speed={args.speed}" if args.engine == "bgmtts" else args.rate))

    todo = select(chapters, args)
    if args.retry_failed:
        failed = set(manifest.failed_indices())
        todo = [c for c in todo if c.index in failed]

    if not args.force:
        pending = [c for c in todo if not manifest.is_done(c.index)]
    else:
        pending = todo

    chars = sum(spoken_chars(c) for c in pending)
    est_audio = chars / CHARS_PER_SEC / max(args.speed, 1e-6)
    print(f"Книга: {meta.get('title')}   глави: {total}")
    print(f"Глас: [{args.engine}] {voice}   rate: {args.rate}   speed: {args.speed:g}x")
    print(f"Избрани: {len(todo)}   за обработка: {len(pending)}")
    print(f"Знаци: {chars:,}   очаквано аудио: {fmt_time(est_audio)}")

    stats = manifest.stats()
    print(f"Вече готови: {stats['done']}   провалени: {stats['failed']}")

    if args.preflight:
        from .preflight import scan as _preflight_scan
        scan_text = "\n\n".join(
            "\n".join(b.text for b in c.blocks) for c in pending
        )
        rep = _preflight_scan(scan_text)
        print("\n=== Preflight ===")
        print(rep.text())
        if rep.has_warnings and args.strict:
            print("\n--strict: спирам, за да поправиш текста (напр. data/glossary.json).")
            return 3

    if args.dry_run:
        print("\n--dry-run: нищо не е синтезирано.")
        for c in pending[:15]:
            print(f"  {c.index:3d} [{c.month}:{c.day}] {c.char_count:5d} зн.  {c.title[:55]}")
        if len(pending) > 15:
            print(f"  ... още {len(pending) - 15}")
        return 0

    if not pending:
        print("\nНяма какво да се прави — всичко е готово.")
        print(f"Файлове: {config.MP3_DIR}")
        return 0

    ffmpeg_bin()
    if args.engine == "bgmtts":
        engine = BgmTTS(voice=args.bgmtts_voice, speed=args.speed)
    else:
        engine = EdgeTTS(voice=voice, rate=args.rate)

    # ограничен паралелизъм: вървим последователно (Edge е мрежов, 1 е достатъчно)
    started = time.time()
    ok = failed = 0

    for n, ch in enumerate(pending, 1):
        out = config.MP3_DIR / chapter_filename(ch, total, voice_tag=voice_tag)
        elapsed = time.time() - started
        eta = (elapsed / (n - 1)) * (len(pending) - n + 1) if n > 1 else 0
        print(f"\n[{n}/{len(pending)}] {ch.title}")
        print(f"      {ch.char_count} зн. | минало {fmt_time(elapsed)} | остават ~{fmt_time(eta)}")
        sys.stdout.flush()

        t0 = time.time()
        try:
            build_chapter(ch, engine, out, total=total,
                          workdir=config.SEGMENT_DIR / f"ch{ch.index:03d}",
                          speed=args.speed)
            if not out.exists() or out.stat().st_size == 0:
                raise RuntimeError("MP3 файлът не е създаден или е празен")
            gen = time.time() - t0
            manifest.mark_done(ch.index, path=out.name, seconds=gen, chars=ch.char_count)
            ok += 1
            print(f"      ✓ {out.name}  ({fmt_time(gen)})")
            # изчисти междинните сегменти - пести място
            _cleanup_segments(ch.index)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            manifest.mark_failed(ch.index, f"{type(exc).__name__}: {exc}")
            print(f"      ✗ ГРЕШКА: {str(exc)[:300]}")
            # сегментите се оставят за диагностика
            _cleanup_concat_list(out)
        sys.stdout.flush()

    total_time = time.time() - started
    print("\n" + "=" * 70)
    print(f"Готово: {ok} успешни, {failed} провалени за {fmt_time(total_time)}")
    stats = manifest.stats()
    print(f"Общо в манифеста: {stats['done']} готови / {total} глави")
    if stats["failed"]:
        print(f"⚠️  Провалени глави: {manifest.failed_indices()}")
        print("   Пусни: python -m src.build --retry-failed")
    print(f"Файлове: {config.MP3_DIR}")
    return 0 if failed == 0 else 2


def _cleanup_segments(index: int) -> None:
    import shutil

    d = config.SEGMENT_DIR / f"ch{index:03d}"
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def _cleanup_concat_list(out: Path) -> None:
    """Махни списъчния файл на ffmpeg (остава при грешка)."""
    for suffix in (".concat.txt",):
        p = out.with_suffix(suffix)
        p.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
