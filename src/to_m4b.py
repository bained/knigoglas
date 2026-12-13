"""Сглобява цялата книга в един .m4b файл с chapters (за Audiobook плеъри).

M4B е форматът на Apple Books / VLC / Smart Audiobook Player: един файл,
но с маркери за всяка глава - можеш да прескачаш между глави.

Usage:
    python -m src.to_m4b
    python -m src.to_m4b --voice female
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config
from .audio import ffmpeg_bin, ffprobe_bin
from .epub_parser import EpubBook
from .extract import load_chapters
from .pipeline import chapter_filename


def ffmpeg_exe(name: str) -> str:
    """Оставено за съвместимост: ffmpeg/ffprobe през централизираните функции."""
    return ffprobe_bin() if name == "ffprobe" else ffmpeg_bin()


def probe_duration(path: Path) -> float:
    res = subprocess.run(
        [ffmpeg_exe("ffprobe"), "-v", "error", "-show_entries",
         "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description="Книга -> един .m4b с глави")
    ap.add_argument("--voice", choices=["male", "female"], default="male")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    with EpubBook(config.EPUB_PATH) as epub:
        chapters = load_chapters(epub)
    total = len(chapters)

    pairs: list[tuple[Path, str]] = []
    for ch in chapters:
        p = config.MP3_DIR / chapter_filename(ch, total, voice_tag=args.voice)
        if p.exists():
            pairs.append((p, ch.title))

    if not pairs:
        print("Няма готови MP3 файлове.")
        return 1

    out = Path(args.out) if args.out else (
        config.MP3_DIR / f"Zakoni_za_vseki_den_{args.voice}.m4b"
    )

    tmp = Path(tempfile.mkdtemp(prefix="m4b_"))
    try:
        # 1. списък за concat
        list_file = tmp / "list.txt"
        with list_file.open("w", encoding="utf-8") as fh:
            for p, _ in pairs:
                safe = str(p.resolve()).replace("\\", "/").replace("'", r"'\''")
                fh.write(f"file '{safe}'\n")

        # 2. metadata файл с chapters
        meta = tmp / "meta.txt"
        lines = [
            ";FFMETADATA1",
            f"title={config.BOOK_TITLE}",
            f"artist={config.BOOK_AUTHOR}",
            f"album={config.BOOK_ALBUM}",
            "genre=Audiobook",
            "language=bul",
        ]
        pos_ms = 0
        for p, title in pairs:
            dur_ms = int(probe_duration(p) * 1000)
            lines += [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={pos_ms}",
                f"END={pos_ms + dur_ms}",
                f"title={title}",
            ]
            pos_ms += dur_ms
        meta.write_text("\n".join(lines) + "\n", encoding="utf-8")

        print(f"Глави: {len(pairs)}   общо: {pos_ms / 3600000:.2f} ч")
        print("Кодиране в AAC... (може да отнеме няколко минути)")

        res = subprocess.run([
            ffmpeg_exe("ffmpeg"), "-y",
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-i", str(meta),
            "-map_metadata", "1", "-map_chapters", "1",
            "-c:a", "aac", "-b:a", "64k", "-ac", "1",
            "-movflags", "+faststart",
            str(out),
        ], capture_output=True, text=True, encoding="utf-8", check=False)

        if not out.exists():
            print("ГРЕШКА при кодиране:")
            print((res.stderr or "")[-2000:])
            return 1

        print(f"\nГотово: {out}")
        print(f"Размер: {out.stat().st_size / 1024 / 1024:.0f} MB")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
