"""Ядро на портабъл приложението — без print/input, само callback-и.

``run_job(job, on_event)`` върши цялата работа (preflight → синтез на главите →
прогрес/грешки) и известява интерфейса чрез ``Event``-и. Конзолата и GUI-то само
подават ``on_event`` и рисуват. Това е интерфейсът, който GUI-то ще ползва.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..audio import ffmpeg_bin
from ..manifest import Manifest
from ..pipeline import build_chapter, chapter_filename
from .events import Event, EventCallback, EventType, null_callback
from .inputs import LoadedInput, load_input


@dataclass
class Job:
    """Параметри на една конверсия."""
    input_path: str
    voice: str = "man"                 # man | woman
    speed: float = 1.0
    out_dir: str | None = None         # по подразбиране out/mp3/<име>
    split: str = "none"                # за TXT: none | blank | marker:<PREFIX>
    preflight: bool = True
    limit: int | None = None           # само първите N глави (за тест)
    start_from: int | None = None      # започни от глава № (1-базиран номер в книгата)
    demo: int | None = None            # демо: N representative глави в отделна папка
    bitrate: str | None = None         # напр. '64k'/'128k' (None = config)
    threads: int = 0                   # onnxruntime нишки (0 = авто по подразбиране)
    espeak: bool = True                # английско произношение чрез espeak-ng (по подразбиране вкл.)
    max_chars: int | None = None       # TXT без глави: реже по изречения до N знака
    force: bool = False                # пре-генерирай и вече готовите глави (игнорирай manifest)


@dataclass
class JobResult:
    ok: int = 0
    failed: int = 0
    skipped: int = 0
    total: int = 0
    out_dir: str = ""
    cancelled: bool = False
    failed_chapters: list[int] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return self.failed == 0 and not self.cancelled


class CancelToken:
    """Флаг за спиране (GUI бутон „Стоп"), безопасен между нишки."""
    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()


def _enable_espeak(emit: EventCallback) -> None:
    """Включва espeak-ng с АБСОЛЮТЕН път (иначе на Windows не се намира).

    bgmtts3 вика ``espeak-ng`` по име — крехко при портабъл, кирилица в пътя,
    друг диск или PATH, зададен след старта. Тук подаваме пълния път.
    """
    from ..engines.bgmtts import patch_espeak
    exe = patch_espeak()
    if exe is None:
        emit(Event.warning(
            "espeak-ng не е намерен — английските думи ще се четат с български звуци. "
            "Сложи espeak-ng.exe до програмата (bin/espeak/) или задай ESPEAK_BIN."))
    else:
        emit(Event.log(f"espeak-ng: {exe}"))


def _disable_espeak(emit: EventCallback) -> None:
    """Махва espeak-ng от PATH, за да ползва bgmtts българско произношение за латиница."""
    espeak_dir = os.path.join("bin", "espeak")
    parts = [p for p in os.environ.get("PATH", "").split(os.pathsep)
             if p and not p.replace("/", "\\").lower().endswith(espeak_dir.replace("/", "\\"))]
    os.environ["PATH"] = os.pathsep.join(parts)
    os.environ.pop("ESPEAK_DATA_PATH", None)
    # изчисти lru_cache на bgmtts3, ако вече е викан espeak (иначе ползва стар кеш)
    try:
        from bgmtts3.frontend import g2p_en
        g2p_en._espeak.cache_clear()
    except Exception:  # noqa: BLE001
        pass


def make_engine(voice: str, speed: float, threads: int = 0):
    """Създава bgmtts engine (единственият в портабъла)."""
    from ..engines.bgmtts import BgmTTS
    return BgmTTS(voice=voice, speed=speed, threads=threads)


def _run_preflight(chapters, emit: EventCallback) -> None:
    from ..preflight import scan
    text = "\n\n".join("\n".join(b.text for b in c.blocks) for c in chapters)
    rep = scan(text)
    if rep.has_warnings:
        for line in rep.text().splitlines():
            emit(Event.warning(line))
    else:
        emit(Event.log(rep.text()))


def run_job(job: Job, on_event: EventCallback = null_callback,
            cancel: CancelToken | None = None) -> JobResult:
    """Изпълнява конверсията и известява ``on_event``. Никога не печата."""
    emit = on_event
    cancel = cancel or CancelToken()
    result = JobResult()

    try:
        ffmpeg_bin()
    except Exception as exc:  # noqa: BLE001
        emit(Event.error(f"ffmpeg не е наличен: {exc}", fatal=True))
        return result

    try:
        loaded: LoadedInput = load_input(job.input_path, split=job.split,
                                         max_chars=job.max_chars)
    except Exception as exc:  # noqa: BLE001
        emit(Event.error(f"Не мога да заредя входа: {exc}", fatal=True))
        return result

    all_chapters = loaded.chapters
    # Общ брой глави в КНИГАТА — по него се номерират файловете и ID3 track
    # (N/общо). Остава същият и при --start-from/--limit, за да не се сменят
    # имената на вече готовите файлове (100_bg-man_... си остава 100_...).
    book_total = len(all_chapters)

    chapters = all_chapters
    if job.start_from:
        if job.start_from < 1:
            emit(Event.error("--start-from трябва да е >= 1", fatal=True))
            return result
        if job.start_from > book_total:
            emit(Event.error(
                f"--start-from {job.start_from} е след края — книгата има "
                f"{book_total} глави", fatal=True))
            return result
        chapters = chapters[job.start_from - 1:]
        emit(Event.log(f"Започвам от глава {job.start_from} (от {book_total})"))

    if job.limit:
        # При --start-from N + --limit M -> глави N..N+M-1 (диапазон)
        chapters = chapters[: job.limit]

    if job.demo:
        chapters = _pick_demo_chapters(chapters, job.demo)
        emit(Event.log(f"ДЕМО: {len(chapters)} примерни глави"))
    result.total = len(chapters)
    emit(Event.log(f"Вход: {loaded.source.name}  ({loaded.kind}, {book_total} глави)"))
    emit(Event.log(f"Глас: {job.voice}   скорост: {job.speed:g}x"))
    if len(chapters) != book_total:
        first = chapters[0].index if chapters else 0
        last = chapters[-1].index if chapters else 0
        emit(Event.log(f"Избрани глави: {first}..{last} ({len(chapters)} от {book_total})"))

    if job.preflight:
        emit(Event.status("Preflight…"))
        _run_preflight(chapters, emit)

    # временно сменяме битрейта, ако е зададен (concat_to_mp3 чете config в момента)
    _prev_bitrate = config.MP3_BITRATE
    if job.bitrate:
        config.MP3_BITRATE = job.bitrate

    # изходна папка
    if job.out_dir:
        out_dir = Path(job.out_dir)
    else:
        from ..pipeline import safe_name
        out_dir = config.MP3_DIR / safe_name(loaded.source.stem)
        if job.demo:
            out_dir = out_dir / "demo"
    out_dir.mkdir(parents=True, exist_ok=True)
    result.out_dir = str(out_dir)
    voice_tag = f"bg-{job.voice}"
    manifest = Manifest(out_dir / "manifest.json")
    if not job.demo:                      # демото е временно — без манифест прогрес
        manifest.init(book=loaded.title or loaded.source.stem,
                      voice=voice_tag, rate=f"speed={job.speed}")

    if not job.espeak:
        _disable_espeak(emit)
        emit(Event.log("espeak-ng: изключен (английските думи — с български звуци)"))
    else:
        _enable_espeak(emit)

    emit(Event.status("Зареждам модел…"))
    try:
        engine = make_engine(job.voice, job.speed, job.threads)
    except Exception as exc:  # noqa: BLE001
        emit(Event.error(f"Моделът не се зареди: {exc}", fatal=True))
        return result

    for i, ch in enumerate(chapters, 1):
        # За екрана: ако заглавието не се чете (изкуствени „част N“), показваме
        # името на файла — потребителят вижда „част 1“, но не я чува.
        shown = ch.title_for_speech or ch.title
        if cancel.cancelled:
            result.cancelled = True
            emit(Event.warning("Спряно от потребителя."))
            break

        out = out_dir / chapter_filename(ch, book_total, voice_tag=voice_tag)
        if (not job.demo and not job.force
                and manifest.is_done(ch.index) and out.exists()):
            result.skipped += 1
            emit(Event.progress(i, result.total, shown))
            continue

        emit(Event.progress(i, result.total, shown))
        emit(Event.status(f"[{i}/{result.total}] {shown}"))
        t0 = time.time()

        def on_segment(done: int, total: int, label: str,
                       _i=i, _title=shown) -> None:
            """Напредък вътре в главата (парчетата, които се синтезират)."""
            emit(Event.segment(_i, result.total, done, total, label, _title))

        try:
            build_chapter(ch, engine, out, total=book_total,
                          workdir=config.SEGMENT_DIR / f"job{ch.index:03d}",
                          speed=job.speed,
                          album=(loaded.title or None),
                          artist=(loaded.author or None),
                          progress=on_segment)
            if not job.demo:
                manifest.mark_done(ch.index, path=out.name,
                                   seconds=time.time() - t0, chars=ch.char_count)
            result.ok += 1
            emit(Event.log(f"✓ {out.name}  ({time.time() - t0:.1f}s)"))
        except Exception as exc:  # noqa: BLE001
            result.failed += 1
            result.failed_chapters.append(ch.index)
            if not job.demo:
                manifest.mark_failed(ch.index, f"{type(exc).__name__}: {exc}")
            emit(Event.error(f"[{i}/{result.total}] {ch.title}: {exc}", chapter=ch.index))

    if job.bitrate:                       # възстановяваме
        config.MP3_BITRATE = _prev_bitrate

    emit(Event.done(ok=result.ok, failed=result.failed, skipped=result.skipped,
                    out_dir=result.out_dir, cancelled=result.cancelled,
                    failed_chapters=result.failed_chapters))
    return result


def _pick_demo_chapters(chapters, n: int) -> list:
    """N 'представителни' глави: първа, най-дълга(разумна), средна, последна.

    За демо избягваме прекалено дългите глави (напр. Предговор 10k знака), за да
    е бързо; ако всички са дълги — взимаме каквото има.
    """
    if not chapters:
        return []
    n = max(1, min(n, len(chapters)))
    if n >= len(chapters):
        return list(chapters)

    DEMO_MAX_CHARS = 3000
    short = [c for c in chapters if c.char_count <= DEMO_MAX_CHARS] or chapters

    def _ok(c):
        return c.char_count <= DEMO_MAX_CHARS or short is chapters

    cand: list = []
    # първа, средна, последна — но само ако са „разумни"; иначе от short
    for c in (chapters[0], chapters[len(chapters) // 2], chapters[-1],
              sorted(short, key=lambda x: x.char_count, reverse=True)[0]):
        if _ok(c):
            cand.append(c)

    out: list = []
    seen: set[int] = set()
    for c in cand:
        if c.index not in seen:
            seen.add(c.index)
            out.append(c)
    for c in short:                                                          # допълваме до n
        if len(out) >= n:
            break
        if c.index not in seen:
            seen.add(c.index)
            out.append(c)
    return sorted(out[:n], key=lambda c: c.index)
