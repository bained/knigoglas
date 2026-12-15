# HANDOVER — контекст за продължаване (за нова AI сесия)

> **Прочети това първо в нова сесия.** Описва състоянието на проекта KnigoGlas,
> архитектурата, какво е готово, какво остава и клопките. Пълната хронология е в
> `TODO.md` (§1–§10); конкретна книга — в `docs/case-study-zakoni.md`.

## Какво е проектът

**KnigoGlas** — конвертира EPUB/TXT книги в MP3 (по един файл на глава) на български,
**офлайн**, чрез отворения модел **bgmtts3** (HuggingFace `monydochev/bgmtts3`, MIT).
Има невронен акцентуатор (решава „четат→четЪт"). Публикуван в
https://github.com/bained/knigoglas.

## Среда (важно!)

- **Python 3.14.10** в `.venv` (създаден с `py -3.14 -m venv .venv`).
- Зависимости: `requirements.txt` + `onnxruntime>=1.31` + bgmtts3 wheel от HF:
  `pip install "https://huggingface.co/monydochev/bgmtts3/resolve/main/bgmtts3-0.1.1-py3-none-any.whl"`
- **ffmpeg 7.1** в `C:\ffmpeg-7.1\ffmpeg-7.1-full_build\bin`. ffmpeg 9.x има бъг с lame на тишина — ползвай 7.1.
- **Windows PowerShell е с нестабилна terminal integration** — командите често „не се улавят".
  Пускай дълги процеси с `Start-Process ... -RedirectStandardOutput log -RedirectStandardError err`
  и после чети логовете; за пълна независимост — през
  `Invoke-CimMethod Win32_Process Create` (оцелява между командите).
- **Клопка при editor tool:** големите single-shot редакции понякога се провалят при
  съвпадение на текст с кирилица/специални символи. Прави малки, точни редакции или
  презаписвай файла на части (insert_line).

## Как се пуска (основен интерфейс)

```powershell
python -m app.console --input "книга.epub"                  # мъжки глас, цялата книга
python -m app.console --input "книга.epub" --voice woman    # женски
python -m app.console --input "книга.epub" --demo 3         # демо 3 глави
python -m app.console                                        # интерактивно меню
```
Изход: `out\<име-на-книгата>\` (демо → `...\demo\`), или `--out ПАПКА`.
Таговете (автор/албум) се взимат автоматично от метаданните на книгата.

## Архитектура (ключови файлове)

```
src/
├── config.py          настройки (ATEMPO_SPEED, MP3_BITRATE, LOUDNORM, пътища)
├── epub_parser.py     toc.ncx/spine — EPUB 2 и 3, устойчиво на подпапки (OPS/)
├── extract.py         HTML → Chapter/Block; fallback към spine при липса на toc.ncx
├── normalize_bg.py    нормализация (съкращения, кавички, ГЛАВНИ, бележки)
├── lexicon.py         фонетичен речник (data/lexicon.tsv + data/glossary.json)
├── preflight.py       сканиране на текста (умлаути, дълги думи, URL…)
├── audio.py           concat_to_mp3(loudnorm, atempo, ID3; album/artist параметри!)
├── pipeline.py        build_chapter(ch, engine, out, speed, album, artist)
├── engines/bgmtts.py  BgmTTS: voice man/woman, threads, model_dir, RecursionError fallback
├── engines/edge.py    Edge TTS (по избор, --engine edge)
├── build.py           batch (resume, --range, --month, --retry-failed, --preflight)
├── from_text.py       вход от .txt (--split none|blank|marker:)
├── retag.py           пре-тагване (ffmpeg -c copy; tmp в СЪЩАТА папка — не между дискове!)
├── manifest.py        прогрес/resume
├── status.py          прогрес (--engine bgmtts|edge)
├── to_m4b.py, finalize.py
└── portable/          ЯДРО за интерфейси: core.run_job(job, on_event, cancel) + events + inputs

app/console.py         конзола (меню + CLI) — черупка над src.portable.core
tools/build_portable.ps1   сглобява portable/ (приема -FFmpegBin)
.github/workflows/release-portable.yml   CI: сглобява портабъл при нов release

## Статус (готово)

- **Качество:** bgmtts3 (мъжки `man` / женски `woman`), невронни ударения.
- **Пълни конверсии:** Грийн 381/381; Норбеков 42/42 — мъжки глас, правилни тагове.
- **Функции:** atempo, лексикон, preflight, демо режим, `--bitrate`, `--threads`, `--no-espeak`,
  espeak-ng, EPUB в подпапки, EPUB 3 без toc.ncx, пре-тагване (`src/retag.py`), M4B.
- **Портабъл:** `tools/build_portable.ps1` → `portable/` (вграден Python 3.14 + пакети + ffmpeg + espeak-ng + модели). ZIP ~242 MB.
- **GitHub:** код + LICENSE (MIT) + NOTICE + README + PORTABLE.md + docs/, release v1.0.0, CI workflow, description + topics.
- **Тестове:** 57/57.

## Какво остава (по избор)

- [ ] **GUI (tkinter)** — TODO §10 G4. Ядрото е готово: `src.portable.core.run_job(job, on_event, cancel)`;
      GUI = черупка, която рисува `Event`-ите (LOG/PROGRESS/WARNING/ERROR/DONE) и подава `CancelToken`.
- [ ] **PDF вход** — не се поддържа; вариант `pypdf`/`pdfminer.six` за текстови PDF (сканирани искат OCR).
- [ ] Ръчно напълване на `data/lexicon.tsv` (OOV: `python -m src.lexicon_report`).
- [ ] (по избор) преименуване `Start-Console.bat` → `KnigoGlas.bat`; badge-ове в README.

## Клопки / уроци

1. **Тагове:** `config.BOOK_TITLE/BOOK_AUTHOR` бяха твърдо кодирани → всички MP3 „Робърт Грийн".
   Поправено: `run_job` подава `album=loaded.title, artist=loaded.author` → `build_chapter` → `concat_to_mp3`.
   Стари файлове: `python -m src.retag --dir out\книга --author "…" --album "…"`.
2. **ffmpeg 9.x** крашва (lame assert) при concat+loudnorm на тишина → ползвай 7.1.
3. **`os.replace` между дискове** (C:→F:) не работи → tmp в същата папка.
4. **bgmtts3 `RecursionError`** на чужди думи → `glossary.json` + fallback `stress=False`.
5. **embeddable Python** не добавя DLL-ове → `os.add_dll_directory` за `numpy.libs`, `onnxruntime`.
6. **espeak-ng 1.52** крашва; ползваме **1.49.2** + `ESPEAK_DATA_PATH` (`portable/bin/espeak`).
7. **Manifest по engine:** bgmtts → `manifest_bgmtts.json`, Edge → `manifest.json`.

## Бързи проверки след промяна

```powershell
python -m compileall -q src app
python -m pytest -q
python -m app.console --input книга.epub --demo 2
```

```
