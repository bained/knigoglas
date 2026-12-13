"""Показва резюме на демо файловете (дължина, тагове, темпо)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import config
from .audio import ffprobe_bin


def probe(path: Path) -> dict[str, str]:
    res = subprocess.run(
        [ffprobe_bin(), "-v", "error",
         "-show_entries", "format=duration,bit_rate:format_tags=title,track",
         "-of", "default=noprint_wrappers=1", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    out: dict[str, str] = {}
    for line in res.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.replace("TAG:", "")] = v
    return out


def main() -> int:
    files = sorted(config.DEMO_DIR.glob("*.mp3"))
    if not files:
        print(f"Няма файлове в {config.DEMO_DIR}")
        return 1

    print(f"{'файл':<52} {'време':>8} {'kbps':>6}  заглавие")
    print("-" * 110)
    total = 0.0
    for f in files:
        info = probe(f)
        dur = float(info.get("duration", 0) or 0)
        total += dur
        kbps = int(float(info.get("bit_rate", 0) or 0)) // 1000
        title = info.get("title", "")
        print(f"{f.name[:52]:<52} {dur:7.1f}s {kbps:6d}  {title}")

    print("-" * 110)
    print(f"Общо: {total:.1f} s ({total / 60:.1f} мин)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
