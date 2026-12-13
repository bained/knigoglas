"""TTS engine интерфейс - така смяната на доставчик е един файл."""
from __future__ import annotations

from abc import ABC, abstractmethod


class TTSError(RuntimeError):
    """Грешка при синтез (след изчерпани retry-и)."""


class TTSEngine(ABC):
    """Абстракция над гласовия синтез."""

    name: str = "base"

    @abstractmethod
    def synthesize(self, text: str, out_path: str) -> None:
        """Синтезира ``text`` и записва аудио файл на ``out_path``."""

    def close(self) -> None:  # pragma: no cover - по подразбиране няма ресурси
        return None

    def __enter__(self) -> "TTSEngine":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
