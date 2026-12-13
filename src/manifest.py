"""Манифест за проследяване на прогреса - позволява resume при прекъсване.

Записва се след ВСЯКА завършена глава, така че при спиране на процеса
(затворен терминал, грешка, рестарт) да продължим оттам, а не отначало.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_NAME = "manifest.json"


class Manifest:
    """Състояние на batch конверсията."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict = {
            "book": "",
            "voice": "",
            "rate": "",
            "started_at": None,
            "updated_at": None,
            "chapters": {},
        }
        if self.path.exists():
            self.load()

    # -- персистентност ----------------------------------------------------
    def load(self) -> None:
        with self.path.open("r", encoding="utf-8") as fh:
            self.data = json.load(fh)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data["updated_at"] = datetime.now(timezone.utc).isoformat()
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)
        tmp.replace(self.path)  # атомарна подмяна - не се разваля при crash

    # -- настройки ---------------------------------------------------------
    def init(self, *, book: str, voice: str, rate: str) -> None:
        """Задава параметрите. Ако гласът се е сменил - изчиства прогреса."""
        changed = (
            self.data.get("voice") and self.data["voice"] != voice
        ) or (
            self.data.get("rate") and self.data["rate"] != rate
        )
        if changed:
            self.data["chapters"] = {}
            self.data["started_at"] = None
        self.data["book"] = book
        self.data["voice"] = voice
        self.data["rate"] = rate
        if not self.data["started_at"]:
            self.data["started_at"] = datetime.now(timezone.utc).isoformat()
        self.save()

    # -- глави -------------------------------------------------------------
    def is_done(self, index: int) -> bool:
        rec = self.data["chapters"].get(str(index))
        return bool(rec and rec.get("status") == "done")

    def mark_done(self, index: int, *, path: str, seconds: float, chars: int) -> None:
        self.data["chapters"][str(index)] = {
            "status": "done",
            "path": path,
            "seconds": round(seconds, 1),
            "chars": chars,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.save()

    def mark_failed(self, index: int, error: str) -> None:
        self.data["chapters"][str(index)] = {
            "status": "failed",
            "error": error[:500],
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.save()

    def mark_skipped(self, index: int, reason: str) -> None:
        self.data["chapters"][str(index)] = {
            "status": "skipped",
            "reason": reason,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        self.save()

    # -- статистика --------------------------------------------------------
    def stats(self) -> dict[str, int]:
        counts = {"done": 0, "failed": 0, "skipped": 0}
        total_seconds = 0.0
        for rec in self.data["chapters"].values():
            status = rec.get("status", "?")
            counts[status] = counts.get(status, 0) + 1
            if status == "done":
                total_seconds += rec.get("seconds", 0)
        return {
            **counts,
            "total": len(self.data["chapters"]),
            "audio_seconds": int(total_seconds),
        }

    def failed_indices(self) -> list[int]:
        return sorted(
            int(k) for k, v in self.data["chapters"].items()
            if v.get("status") == "failed"
        )
