"""Събития от ядрото към интерфейса (конзола или GUI).

Ядрото (``core.run_job``) не печата нищо само. Вместо това изпраща събития през
callback ``on_event(event: Event)``. Така една и същ набор от събития захранва и
конзолния изход, и GUI-то (което просто ги рисува).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EventType(str, Enum):
    LOG = "log"              # информационно съобщение (текст)
    PROGRESS = "progress"    # напредък: глава i от n
    SEGMENT = "segment"      # напредък ВЪТРЕ в главата: парче k от m
    WARNING = "warning"      # предупреждение (напр. preflight)
    ERROR = "error"          # грешка за конкретна глава (конверсията продължава)
    DONE = "done"            # целият job приключи
    STATUS = "status"        # кратък статус („зареждам модел…“)


@dataclass
class Event:
    type: EventType
    message: str = ""
    # за PROGRESS / SEGMENT: current/total са за главите,
    # sub_current/sub_total — за парчетата вътре в текущата глава
    current: int = 0
    total: int = 0
    title: str = ""
    sub_current: int = 0
    sub_total: int = 0
    label: str = ""                  # напр. „синтез 3/12“ / „сглобяване на MP3“
    # за ERROR
    chapter: int | None = None       # номер на главата (ако е приложимо)
    fatal: bool = False              # True = спря целият job
    payload: dict = field(default_factory=dict)  # свободни данни за GUI

    @classmethod
    def log(cls, msg: str) -> "Event":
        return cls(EventType.LOG, message=msg)

    @classmethod
    def status(cls, msg: str) -> "Event":
        return cls(EventType.STATUS, message=msg)

    @classmethod
    def progress(cls, current: int, total: int, title: str = "") -> "Event":
        return cls(EventType.PROGRESS, current=current, total=total, title=title)

    @classmethod
    def segment(cls, current: int, total: int, sub_current: int,
                sub_total: int, label: str = "", title: str = "") -> "Event":
        return cls(EventType.SEGMENT, current=current, total=total,
                   sub_current=sub_current, sub_total=sub_total,
                   label=label, title=title)

    @classmethod
    def warning(cls, msg: str, **payload) -> "Event":
        return cls(EventType.WARNING, message=msg, payload=payload)

    @classmethod
    def error(cls, msg: str, chapter: int | None = None, fatal: bool = False) -> "Event":
        return cls(EventType.ERROR, message=msg, chapter=chapter, fatal=fatal)

    @classmethod
    def done(cls, **payload) -> "Event":
        return cls(EventType.DONE, payload=payload)


# Тип на callback-а.
from typing import Callable  # noqa: E402
EventCallback = Callable[[Event], None]


def null_callback(_event: Event) -> None:  # pragma: no cover
    """Празен callback (за тестове/безшумен режим)."""
