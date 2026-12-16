"""Конзолен интерфейс на портабъл приложението.

Тънък слой над ``src.portable.core``: чете вход от потребителя, пуска ``run_job``
и рисува ``Event``-ите (прогрес-лента, логове, грешки). Същото ядро ще ползва и
GUI-то — то ще е „черупка" над тези интерфейси.

Стартиране:
    python -m app.console
    python -m app.console --input книга.epub --voice woman --speed 1.0
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

from src import config
from src.engines.bgmtts import DEFAULT_VOICE, VOICES
from src.portable import CancelToken, Event, EventType, Job, run_job

# --- рисуване на събитията ------------------------------------------------
_USE_COLOR = sys.stdout.isatty()
_last_progress_len = 0


def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _USE_COLOR else text


def _clear_progress() -> None:
    global _last_progress_len
    if _last_progress_len:
        sys.stdout.write("\r" + " " * _last_progress_len + "\r")
        sys.stdout.flush()
        _last_progress_len = 0


def _make_renderer() -> callable:
    """Връща on_event, който рисува в конзолата."""
    state = {"t0": 0.0, "chunk_t0": 0.0}
    # В пренасочен изход (файл/лог) in-place прогрес не работи — печатаме редове.
    interactive = _USE_COLOR

    def _bar(frac: float, width: int = 20) -> str:
        filled = int(max(0.0, min(1.0, frac)) * width)
        return "█" * filled + "░" * (width - filled)

    def _progress_line(line: str) -> None:
        """Прогрес-ред: презаписва се на място в терминал, иначе се печата."""
        global _last_progress_len
        if interactive:
            _clear_progress()
            sys.stdout.write(line)
            _last_progress_len = len(line)
            sys.stdout.flush()
        else:
            print(line, flush=True)

    def on_event(ev: Event) -> None:
        if ev.type is EventType.PROGRESS:
            total = max(ev.total, 1)
            state["t0"] = state["chunk_t0"] = time.time()   # нова глава
            _progress_line(f"  [{_bar(ev.current / total, 24)}] {ev.current}/{ev.total}"
                           f"  {ev.title[:44]}")
        elif ev.type is EventType.SEGMENT:
            # Напредък ВЪТРЕ в главата: колко парчета са ГОТОВИ + изминало време
            # и приблизително оставащо (иначе на слаб CPU изглежда замръзнало).
            now = time.time()
            if ev.sub_current == 1 and ev.label.startswith("синтез"):
                state["chunk_t0"] = now                     # първото парче тръгва
            elapsed = now - state["t0"]
            # При „сглобяване“ всички парчета са готови; при „синтез k/m“ — k-1.
            if ev.sub_current >= ev.sub_total:
                done = ev.sub_total
            elif ev.label.startswith("синтез"):
                done = max(ev.sub_current - 1, 0)
            else:
                done = ev.sub_current
            frac = done / max(ev.sub_total, 1)
            eta = ""
            spent = now - state["chunk_t0"]
            if 0 < done < ev.sub_total and spent > 1:
                eta = f"  остават ~{_fmt_sec(spent / done * (ev.sub_total - done))}"
            _progress_line(f"     └─ {ev.label:<20} {_bar(frac, 16)}"
                           f" {frac * 100:3.0f}%  {_fmt_sec(elapsed)}{eta}")
        elif ev.type is EventType.LOG:
            _clear_progress()
            print(ev.message)
        elif ev.type is EventType.STATUS:
            _clear_progress()
            print(_c("• " + ev.message, "36"))
        elif ev.type is EventType.WARNING:
            _clear_progress()
            print(_c("⚠ " + ev.message, "33"))
        elif ev.type is EventType.ERROR:
            _clear_progress()
            print(_c("✗ " + ev.message, "31"))
        elif ev.type is EventType.DONE:
            _clear_progress()
            p = ev.payload
            print()
            print(_c("Готово:", "32"),
                  f"успешни {p.get('ok', 0)}, провалени {p.get('failed', 0)}, "
                  f"пропуснати {p.get('skipped', 0)}")
            if p.get("out_dir"):
                print(f"Файлове: {p['out_dir']}")
            if p.get("failed_chapters"):
                print(_c(f"Провалени глави: {p['failed_chapters']}", "31"))
    return on_event


def _fmt_sec(seconds: float) -> str:
    """1:05 / 12s — четимо време за прогрес-реда."""
    seconds = max(int(seconds), 0)
    if seconds < 60:
        return f"{seconds}s"
    return f"{seconds // 60}:{seconds % 60:02d}"


# --- помощни за менюто -----------------------------------------------------
def _ask(prompt: str, default: str = "") -> str:
    try:
        val = input(f"{prompt}" + (f" [{default}]" if default else "") + ": ").strip()
    except EOFError:
        return default
    return val or default


def _ask_choice(prompt: str, choices: list[str], default: str) -> str:
    print(f"{prompt}:")
    for i, c in enumerate(choices, 1):
        mark = " (по подразбиране)" if c == default else ""
        print(f"  {i}) {c}{mark}")
    while True:
        val = _ask("Избор (номер или стойност)", default)
        if val in choices:
            return val
        if val.isdigit() and 1 <= int(val) <= len(choices):
            return choices[int(val) - 1]


def _default_input() -> str:
    return str(config.EPUB_PATH) if config.EPUB_PATH.exists() else ""


def _interactive() -> Job:
    print(_c("=" * 60, "36"))
    print(_c("  Voice-book reading — EPUB/TXT → MP3 (локален глас)", "1"))
    print(_c("=" * 60, "36"))
    print()

    inp = _ask("Входен файл (.epub / .txt)", _default_input())
    if not inp:
        print(_c("Няма входен файл.", "31"))
        raise SystemExit(1)

    voice = _ask_choice("Глас", list(VOICES), DEFAULT_VOICE)

    speed_s = _ask("Скорост (1.0 = нормално, 0.9 по-бавно)", "1.0")
    try:
        speed = float(speed_s)
    except ValueError:
        speed = 1.0

    out_dir = _ask("Изходна папка (празно = автоматично)", "")

    split = "none"
    max_chars: int | None = None
    if inp.lower().endswith((".txt", ".text", ".md")):
        split = _ask_choice("Как да деля главите на .txt?",
                            ["none", "blank", "marker:## "], "none")
        if split == "none":
            mc = _ask("Текстът има ли глави? Ако НЕ — до колко знака на файл "
                      "да режа (по край на изречение; напр. 6000, празно = целият файл)",
                      "")
            max_chars = int(mc) if mc.isdigit() and int(mc) > 300 else None

    start_s = _ask("Започни от глава № (празно = от първата)", "")
    start_from = int(start_s) if start_s.isdigit() and int(start_s) > 0 else None

    limit_s = _ask("Колко глави (празно = всички до края)", "")
    limit = int(limit_s) if limit_s.isdigit() and int(limit_s) > 0 else None

    demo_s = _ask("ДЕМО: създай само N примерни глави в подпапка demo/ "
                  "(празно = не)", "")
    demo = int(demo_s) if demo_s.isdigit() and int(demo_s) > 0 else None
    if demo:
        limit = None
        start_from = None

    bitrate = _ask("MP3 bitrate (напр. 64k, 96k, 128k; празно = 64k)", "")

    espeak_a = _ask("Английско произношение чрез espeak-ng? (Y/n)", "Y").lower()
    espeak = espeak_a not in ("n", "no", "не")

    return Job(input_path=inp, voice=voice, speed=speed,
               out_dir=out_dir or None, split=split, limit=limit,
               start_from=start_from,
               demo=demo, bitrate=bitrate or None, espeak=espeak,
               max_chars=max_chars)


def _run(job: Job) -> int:
    renderer = _make_renderer()
    cancel = CancelToken()

    holder: dict = {}

    def worker() -> None:
        holder["result"] = run_job(job, renderer, cancel)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    try:
        while t.is_alive():
            t.join(0.3)
    except KeyboardInterrupt:
        _clear_progress()
        print(_c("\nСпирам след текущата глава… (Ctrl+C отново за изход)", "33"))
        cancel.cancel()
        try:
            t.join()
        except KeyboardInterrupt:
            print(_c("\nПрекратено.", "31"))
            return 130

    result = holder.get("result")
    if result is None:
        return 1
    return 0 if result.success else 2


def _make_stdout_safe() -> None:
    """Прави изхода устойчив на не-UTF8 конзола (cp1252, cp866…).

    На Windows конзолата често не е UTF-8. Печатането на кирилица тогава
    хвърля ``UnicodeEncodeError`` и програмата пада (напр. при ``--help``).
    Тук превключваме stdout/stderr на UTF-8 с ``errors="replace"``, а ако
    конзолата не може — поне не падаме.
    """
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError, AttributeError):
            try:
                stream.reconfigure(errors="replace")   # поне без изключение
            except (OSError, ValueError, AttributeError):
                pass


def main() -> int:
    _make_stdout_safe()
    ap = argparse.ArgumentParser(description="Voice-book reading (конзола)")
    ap.add_argument("--input", default="", help="входен .epub/.txt (иначе меню)")
    ap.add_argument("--voice", choices=list(VOICES), default=DEFAULT_VOICE)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--out", default="", help="изходна папка")
    ap.add_argument("--split", default="none", help="none|blank|marker:<PREFIX> (за txt)")
    ap.add_argument("--max-chars", type=int, default=None,
                    help="за .txt без глави: реже текста на части до N знака, "
                         "по граници на изречение (напр. 6000)")
    ap.add_argument("--force", action="store_true",
                    help="пре-генерирай и вече готовите глави (пренебрегни manifest)")
    ap.add_argument("--start-from", type=int, default=None, metavar="N",
                    help="започни от глава N (номерът в книгата); с --limit N M "
                         "се получава диапазон N..N+M-1")
    ap.add_argument("--limit", type=int, default=None, help="само N глави (от началото или от --start-from)")
    ap.add_argument("--demo", type=int, default=None,
                    help="демо: N примерни глави в подпапка demo/ (без манифест)")
    ap.add_argument("--bitrate", default=None,
                    help="MP3 bitrate, напр. 64k (по подразбиране), 96k, 128k")
    ap.add_argument("--no-preflight", action="store_true")
    ap.add_argument("--threads", type=int, default=0,
                    help="onnxruntime нишки (0=авто; по-голямо = по-бързо на многоядрен CPU)")
    ap.add_argument("--no-espeak", action="store_true",
                    help="изключи espeak-ng (англ. думи — с български звуци; по-бързо)")
    args = ap.parse_args()

    if args.input:
        job = Job(input_path=args.input, voice=args.voice, speed=args.speed,
                  out_dir=args.out or None, split=args.split, limit=args.limit,
                  start_from=args.start_from,
                  demo=args.demo, bitrate=args.bitrate, threads=args.threads,
                  espeak=not args.no_espeak, max_chars=args.max_chars,
                  force=args.force,
                  preflight=not args.no_preflight)
    else:
        job = _interactive()

    return _run(job)


if __name__ == "__main__":
    sys.exit(main())

