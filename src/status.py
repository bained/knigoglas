"""Показва прогреса на batch конверсията."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", choices=["bgmtts", "edge"], default="bgmtts",
                    help="кой манифест да чете (bgmtts по подразбиране)")
    ap.add_argument("--report", default="", help="запиши в UTF-8 файл")
    args = ap.parse_args()

    if args.report:
        from contextlib import redirect_stdout

        with open(args.report, "w", encoding="utf-8") as fh, redirect_stdout(fh):
            return _run(args.engine)
    return _run(args.engine)


def _run(engine: str = "bgmtts") -> int:
    mname = "manifest.json" if engine == "edge" else "manifest_bgmtts.json"
    mpath = config.MP3_DIR / mname
    if not mpath.exists():
        print("Няма манифест - нищо не е започнало.")
        return 1

    with mpath.open("r", encoding="utf-8") as fh:
        m = json.load(fh)

    chapters = m.get("chapters", {})
    done = [v for v in chapters.values() if v.get("status") == "done"]
    failed = [k for k, v in chapters.items() if v.get("status") == "failed"]

    total_chars = 662_877
    chars_done = sum(v.get("chars", 0) for v in done)
    gen_seconds = sum(v.get("seconds", 0) for v in done)

    print(f"Книга   : {m.get('book')}")
    print(f"Глас    : {m.get('voice')}  rate={m.get('rate')}")
    print(f"Готови  : {len(done)} / 381  ({len(done) / 381 * 100:.1f}%)")
    print(f"Провалени: {len(failed)}")
    print(f"Знаци   : {chars_done:,} / {total_chars:,} "
          f"({chars_done / total_chars * 100:.1f}%)")
    print(f"Време за генериране: {gen_seconds / 60:.1f} мин")

    if done:
        rate = chars_done / gen_seconds if gen_seconds else 0
        remaining = total_chars - chars_done
        if rate:
            print(f"Темпо   : {rate:.0f} знака/сек")
            print(f"Остават : ~{remaining / rate / 60:.0f} мин генериране")

    if m.get("updated_at"):
        upd = datetime.fromisoformat(m["updated_at"])
        age = (datetime.now(timezone.utc) - upd).total_seconds()
        print(f"Последно обновяване: преди {age:.0f} сек")

    if failed:
        print(f"\nПровалени глави: {', '.join(sorted(failed, key=int))}")

    mp3s = list(config.MP3_DIR.glob("*.mp3"))
    size_mb = sum(p.stat().st_size for p in mp3s) / 1024 / 1024
    print(f"\nMP3 файлове: {len(mp3s)}  ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
