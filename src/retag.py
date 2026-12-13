"""Пре-тагване на готови MP3 (без пре-синтез): поправя artist/album.

Ползва ffmpeg -c copy + -metadata (само пренаписва ID3 таговете).

Usage:
    python -m src.retag --dir out/norbekov --author "Мирзакарим Норбеков" --album "Опитът на един глупак"
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .audio import ffmpeg_bin


def retag_file(path: Path, author: str, album: str) -> bool:
    tmp = path.with_suffix(".retag.mp3")  # в същата папка (същия диск)
    proc = subprocess.run(
        [ffmpeg_bin(), "-y", "-i", str(path), "-c", "copy",
         "-metadata", f"artist={author}", "-metadata", f"album={album}",
         "-id3v2_version", "3", str(tmp)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    if proc.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(path)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Пре-тагване на MP3")
    ap.add_argument("--dir", required=True, help="папка с MP3")
    ap.add_argument("--author", default="", help="artist")
    ap.add_argument("--album", default="", help="album")
    args = ap.parse_args()

    d = Path(args.dir)
    files = sorted(d.glob("*.mp3"))
    if not files:
        print(f"Няма MP3 в {d}")
        return 1

    ok = fail = 0
    for i, f in enumerate(files, 1):
        if retag_file(f, args.author, args.album):
            ok += 1
        else:
            fail += 1
            print(f"  x {f.name}")
        if i % 20 == 0:
            print(f"  ... {i}/{len(files)}")
    print(f"Готово: {ok} успешни, {fail} провалени от {len(files)}")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
