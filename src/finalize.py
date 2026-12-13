"""Финална обработка: плейлист, проверка на целостта и месечни сборки.

Usage:
    python -m src.finalize                 # плейлист + проверка
    python -m src.finalize --m3u           # само плейлист
    python -m src.finalize --verify        # само проверка
    python -m src.finalize --monthly       # 12 месечни MP3-ки
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import config
from .audio import ffmpeg_bin, ffprobe_bin
from .epub_parser import EpubBook
from .extract import load_chapters
from .pipeline import chapter_filename

MONTH_NAMES = {
    1: "Януари", 2: "Февруари", 3: "Март", 4: "Април", 5: "Май", 6: "Юни",
    7: "Юли", 8: "Август", 9: "Септември", 10: "Октомври", 11: "Ноември",
    12: "Декември",
}


def duration(path: Path) -> float:
    res = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def _chapters():
    with EpubBook(config.EPUB_PATH) as epub:
        return load_chapters(epub)


def make_playlist(chapters, voice: str) -> Path:
    """M3U плейлист в правилния ред - за да не бърка плеърът подредбата."""
    total = len(chapters)
    lines = ["#EXTM3U", "#PLAYLIST:Закони за всеки ден"]
    found = 0
    cum = 0.0
    for ch in chapters:
        p = config.MP3_DIR / chapter_filename(ch, total, voice_tag=voice)
        if not p.exists():
            continue
        found += 1
        lines.append(f"#EXTINF:{int(cum)},Робърт Грийн - {ch.title}")
        lines.append(p.name)
    out = config.MP3_DIR / f"playlist_{voice}.m3u"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Плейлист: {out.name} ({found} глави)")
    return out


def verify(chapters, voice: str) -> int:
    """Проверява, че всеки файл съществува, е валиден и е с разумна дължина."""
    total = len(chapters)
    missing: list[int] = []
    broken: list[str] = []
    suspicious: list[str] = []
    total_sec = 0.0

    for ch in chapters:
        p = config.MP3_DIR / chapter_filename(ch, total, voice_tag=voice)
        if not p.exists():
            missing.append(ch.index)
            continue
        dur = duration(p)
        if dur <= 0:
            broken.append(p.name)
            continue
        total_sec += dur
        # ~13 знака/сек; приемаме 7..25 знака/сек като нормално
        rate = ch.char_count / dur if dur else 0
        if not (6 <= rate <= 30):
            suspicious.append(f"{p.name} ({dur:.0f}s, {rate:.1f} зн/сек)")

    print(f"Файлове: {total - len(missing)} / {total}")
    print(f"Общо аудио: {total_sec / 3600:.2f} ч")
    if missing:
        print(f"\n❌ ЛИПСВАЩИ ({len(missing)}): {missing[:20]}")
    if broken:
        print(f"\n❌ ПОВРЕДЕНИ ({len(broken)}): {broken[:10]}")
    if suspicious:
        print(f"\n⚠️  СЪМНИТЕЛНИ ({len(suspicious)}):")
        for s in suspicious[:15]:
            print(f"   {s}")
    if not (missing or broken):
        print("\n✅ Всички файлове са налице и валидни")
    return 0 if not (missing or broken) else 1


def monthly(chapters, voice: str) -> None:
    """Сглобява по един MP3 на месец - удобно за слушане напред-назад."""
    total = len(chapters)
    out_dir = config.MP3_DIR / "monthly"
    out_dir.mkdir(exist_ok=True)

    for month in range(1, 13):
        chs = [c for c in chapters if c.month == month]
        files = []
        for ch in chs:
            p = config.MP3_DIR / chapter_filename(ch, total, voice_tag=voice)
            if p.exists():
                files.append(p)
        if not files:
            continue

        list_file = out_dir / f"m{month:02d}.concat.txt"
        with list_file.open("w", encoding="utf-8") as fh:
            for p in files:
                safe = str(p.resolve()).replace("\\", "/").replace("'", r"'\''")
                fh.write(f"file '{safe}'\n")

        out = out_dir / f"{month:02d}_{MONTH_NAMES[month]}.mp3"
        subprocess.run([
            ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-ac", "1", "-ar", str(config.SAMPLE_RATE),
            "-c:a", "libmp3lame", "-b:a", config.MP3_BITRATE,
            "-id3v2_version", "3",
            "-metadata", f"title={MONTH_NAMES[month]}",
            "-metadata", f"album={config.BOOK_ALBUM}",
            "-metadata", f"artist={config.BOOK_AUTHOR}",
            "-metadata", f"track={month}/12",
            str(out),
        ], check=False)
        list_file.unlink(missing_ok=True)
        if out.exists():
            print(f"  {out.name}  ({duration(out) / 60:.0f} мин, {len(files)} глави)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", choices=["male", "female"], default="male")
    ap.add_argument("--m3u", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--monthly", action="store_true")
    ap.add_argument("--report", default="", help="запиши в UTF-8 файл")
    args = ap.parse_args()

    if args.report:
        from contextlib import redirect_stdout

        with open(args.report, "w", encoding="utf-8") as fh, redirect_stdout(fh):
            return _run(args)
    return _run(args)


def _run(args: argparse.Namespace) -> int:
    chapters = _chapters()
    do_all = not (args.m3u or args.verify or args.monthly)

    if do_all or args.verify:
        rc = verify(chapters, args.voice)
        print()
    else:
        rc = 0
    if do_all or args.m3u:
        make_playlist(chapters, args.voice)
    if args.monthly:
        print("\nМесечни сборки:")
        monthly(chapters, args.voice)
    return rc


if __name__ == "__main__":
    sys.exit(main())
