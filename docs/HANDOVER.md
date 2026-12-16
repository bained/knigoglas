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
python -m app.console --input "книга.epub" --start-from 100 # от глава 100 до края
python -m app.console --input "книга.epub" --start-from 100 --limit 50   # 100..149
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
- **Тестове:** 70/70 (57 стари + 13 нови за повторения/прогрес/TXT-разбиване).

## Последни поправки (дек. 2026) — конзолното приложение

1. **Повторения на вече прочетен текст — РЕШЕНО (две причини):**
   - **`src/extract.py`**: `body.find_all(BLOCK_TAGS)` със *set* връщаше едни и същи
     `<p>` под `<blockquote>` по 2–3 пъти → епиграфът се четеше няколко пъти.
     Поправено: `_block_elements()` ползва `body.select("blockquote, div, h1, …")`
     (едно минаване, всеки елемент веднъж) + `_has_block_in_text()` пропуска
     родители с блокови деца (`<li><p>…</p></li>`). За Норбеков това махна **25**
     дублирани съседни блока; Закони за всеки ден не беше засегната.
   - **`src/pipeline.py`**: `drop_repeats(blocks, title)` — маха блок = заглавието,
     блок, идентичен с предишния, и блок, който ЗАПОЧВА с текста на следващите
     блокове (изтеглен епиграф). Истинският диалог („— Да. / — Да.“) се запазва.
2. **„Невидимият“ синтез на парчетата — видим напредък:**
   - `pipeline.build_chapter(progress=fn)` вика `fn(done, total, label)` ПРЕДИ и след
     всеки сегмент (labels: `синтез k/m`, `готов k/m`, `сглобяване на MP3`).
   - `core.run_job` → ново събитие `EventType.SEGMENT` (`Event.segment(...)`).
   - `app/console.py` рисува ред под главата: лента + % + изминало + „остават ~Xs“.
     При пренасочен изход (лог файл) печата редове вместо in-place.
   - Сглобяването е на всяка глава (както и преди) — файлът се записва щом
     главата е синтезирана, без да се чакат останалите глави.
3. **Текст без глави:** `--max-chars N` (и въпрос в менюто за `.txt` с `--split none`).
   `from_text.split_by_size()` реже по край на ИЗРЕЧЕНИЕ (не след съкращения
   като `г.`), дълго изречение → по запетаи → по думи; частите се именуват
   „име (част N)“.
4. **README/PORTABLE:** портабълът вече е документиран с `python\python.exe`;
   добавена е секция „Как се подават пътища“ (кавички, `\`, забранени форми).

## Втори кръг (дек. 2026): espeak-ng, „част N“, ffmpeg, CI

5. **espeak-ng не се намираше** на други машини (от работа: „не е инсталиран“).
   `bgmtts3` вика `espeak-ng` по име → разчита на PATH (крехко при портабъл,
   кирилица в пътя, друг диск). `patch_espeak()` в `src/engines/bgmtts.py`
   подава **абсолютния път**; търси `ESPEAK_BIN` → PATH → `bin/espeak/` спрямо
   `config.ROOT`, папката на `python.exe`, cwd. Извиква се от `core._enable_espeak`.
   **Ефект:** работеше и преди дава „espeak-ng not found“ — сега се намира.
6. **„част N“ се четеше на глас** при `--max-chars`. Ново поле
   `Chapter.spoken_title` (празно = не се чете) + `title_for_speech`;
   `pipeline.build_chapter` пуска заглавие към TTS само ако не е празно.
   Името на файла пак съдържа „част N“.
7. **ffmpeg 282 MB → 154 MB.** Static full = 2×141 MB. Ползваме BtbN
   **9.1 lgpl-shared**: `ffmpeg.exe` 0.5 MB + `ffprobe.exe` 0.3 MB + 7 DLL
   (avcodec, **avdevice**, avfilter, avformat, avutil, swresample, swscale).
   БЕЗ `avdevice` → 0xC0000135 (липсваща DLL). `ffplay` НЕ се копира.
   ZIP: ~64 MB срещу ~140 MB. Проверено: concat+loudnorm на тишина, WAV→MP3,
   atempo, ffprobe, retag — всички с exit 0.
   **Клопка 2 по-горе е остаряла:** бъгът с lame беше в Gyan 9.1 **static**;
   BtbN 9.1 shared работи.
8. **CI workflow се проваляше:** сваляше `ffmpeg-release-full.zip` от Gyan → 404.
   Сега сваля BtbN 9.1 lgpl-shared, копира само нужните DLL-ове, ZIP-ът идва от
   `build_portable.ps1` (не `Compress-Archive`), има smoke test.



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
8. **BeautifulSoup `find_all` със set от тагове не е безопасен** — връща един и същ
   елемент по няколко пъти, ако блоковете са вложени (`<blockquote><p>`). Ползвай
   `select("tag1, tag2, …")` и проверявай дали родителят има блокови деца.
   Това беше причината за повтарящия се текст в MP3-ките.
9. **`limit=0` не спира работата** — `run_job` го приема като „без лимит“ и зарежда
   модела. За тестове на пътища ползвай несъществуващ вход (грешката е мигновена).
10. **Портабълът може да зареди СТАР файл от вложена папка.** При копиране веднъж се
   появи `portable\app\app\console.py` (копие от 13.12). `portable_launch.py` слага и
   `BASE/app` в `sys.path`, затова `import app.console` хващаше
   **`portable\app\app\console.py`** — стар код без новите опции (`--max-chars`,
   `--force` не се виждаха в `--help`). Ако `--help` не показва скорошна опция:
   провери за вложени папки `portable\app\app`, `portable\src\src` и ги изтрий.
11. **`.gitignore` с `portable/` криеше `src/portable/`!** Правилото без наклонена
   черта отпред матчва папка с това име на ВСЯКО ниво — т.е. и **ядрото на
   програмата** (`src/portable/core.py`, `events.py`, `inputs.py`). Те не бяха в
   GitHub и клонираното репо не можеше да се пусне. Сега е **`/portable/`**
   (само кореновата папка). При нови правила в `.gitignore` винаги проверявай с
   `git status --ignored --porcelain` дали не скрива нещо от `src/` или `app/`.
12. **`--start-from` трябва да пази номерацията на книгата.** `result.total` е
   „колко глави се обработват СЕГА“, но имената на файловете и ID3 track
   (`N/общо`) ползват **`book_total`** (главите в цялата книга). Иначе
   `--start-from 100` щеше да преименува файловете на `001_…`.

## Бързи проверки след промяна

```powershell
python -m compileall -q src app
python -m pytest -q
python -m app.console --input книга.epub --demo 2
```

```
