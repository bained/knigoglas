# KnigoGlas — EPUB/TXT → MP3 (български TTS)

Превръща EPUB и TXT книги в по един `.mp3` на глава с естествен български глас —
**офлайн**, на обикновен CPU, чрез отворения модел
[bgmtts3](https://huggingface.co/monydochev/bgmtts3) (проект „Глас БГ", MIT).
Моделът има **невронен акцентуатор** и решава типичните български грешки:
„четат → четЪт", „мъжа → мъжЪ".

- **Два гласа:** `man` (мъжки, по подразбиране) и `woman` (женски)
- **Офлайн:** моделите се теглят веднъж, после работи без интернет
- **Портабъл:** готов ZIP без инсталация (вграден Python + ffmpeg + модели)
- **Английско произношение** за чужди думи (чрез espeak-ng)

> **Портабъл версия (без инсталация):** виж **Releases** (`.zip`) — разархивирай и
> пусни `Start-Console.bat`. Ръководство: [`PORTABLE.md`](PORTABLE.md).
> За разработчици/AI: [`docs/HANDOVER.md`](docs/HANDOVER.md).

---

## Бърз старт

```powershell
# 1. Среда (веднъж)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Зависимости (веднъж)
pip install -r requirements.txt
pip install "onnxruntime>=1.31"
pip install "https://huggingface.co/monydochev/bgmtts3/resolve/main/bgmtts3-0.1.1-py3-none-any.whl"

# 3. Конвертирай книга (по подразбиране мъжки глас)
python -m app.console --input "C:\Книги\книга.epub"
```

Резултатът е в `out\<име-на-книгата>\` — по един MP3 на глава.

---

## Как се подава входът и къде е изходът

| Вход | Резултат |
|---|---|
| `--input книга.epub` | `out\книга\` — MP3 на глава |
| `--input книга.txt` (UTF-8) | `out\книга\` — MP3 на глава |
| `--demo 3` | `out\книга\demo\` — 3 примерни глави |
| `--out D:\Моята\папка` | в посочената папка |

**Таговете** (автор/заглавие) се взимат автоматично от метаданните на книгата —
всеки MP3 е с правилния автор и албум.


---

## Команди

Основният интерфейс е **`app.console`** (интерактивно меню или директни аргументи).

| Команда | Какво прави |
|---|---|
| `python -m app.console` | интерактивно меню |
| `python -m app.console --input к.epub` | конвертира цялата книга (мъжки глас) |
| `python -m app.console --input к.epub --voice woman` | женски глас |
| `python -m app.console --input к.epub --demo 3` | демо: 3 примерни глави в `demo/` |
| `python -m app.console --input к.epub --out D:\папка` | собствена изходна папка |
| `python -m app.console --input к.epub --speed 0.9` | по-бавно темпо без промяна на тембъра |
| `python -m app.console --input к.epub --bitrate 128k` | друг MP3 битрейт (по подразбиране 64k) |
| `python -m app.console --input к.epub --threads 8` | повече onnxruntime нишки |
| `python -m app.console --input к.epub --no-espeak` | без английско произношение (по-бързо) |

### Текстови файлове (.txt)

| Команда | Какво прави |
|---|---|
| `python -m src.from_text --file к.txt --split blank` | глави по празни редове |
| `python -m src.from_text --file к.txt --split marker:##` | глава започва с `##` |
| `python -m src.from_text --file к.txt` | целият файл = 1 глава |

### Проверки и помощни

| Команда | Какво прави |
|---|---|
| `python -m src.preflight --epub` / `--file к.txt` | сканира за проблемни символи/думи/URL |
| `python -m src.retag --dir out\книга --author "..." --album "..."` | пре-тагване на готови MP3 |
| `python -m src.status` | прогрес (manifest) |
| `python -m src.to_m4b` | цялата книга в един `.m4b` с глави |
| `python -m pytest` | тестове |

---

## Гласове

Генераторът ползва **локалния** модел
[`bgmtts3`](https://huggingface.co/monydochev/bgmtts3) (MIT, проект „Глас БГ") — на CPU, офлайн.
Два гласа:

| Глас | Тип |
|---|---|
| `man` | мъжки (**по подразбиране**) |
| `woman` | женски |

```powershell
python -m app.console --input книга.epub                 # мъжки (man)
python -m app.console --input книга.epub --voice woman   # женски (woman)
```

> Моделите (~70 MB) се теглят веднъж в `~/.cache/huggingface`, после работи офлайн.
> Файловете се именуват `bg-man_...` / `bg-woman_...`.

---

## Входни текстове — формати и изисквания

1. **EPUB** — основният път. Структурата (главите) се чете автоматично (EPUB 2 / EPUB 3,
   плътно или в подпапки). Бележките под линия и артефактите от Word се почистват.
2. **Обикновен `.txt` (UTF-8)** — през `python -m src.from_text --file книга.txt`
   (или `app.console --input книга.txt`). Разделяне на глави: `--split none|blank|marker:<PREFIX>`.

**Задължително:**
- **UTF-8** (не Windows-1251). PDF/DOCX/HTML → конвертирай първо до `.txt` UTF-8.
- Един абзац = един блок, отделен с празен ред (за правилни паузи).

**Препоръчително:**
- Почистен текст без колонтитули/номера на страници.
- Чужди думи с умлаути (`Fingerspitzengefühl`) → добави ги в `data/glossary.json`.
- Без URL-и/имейли (иначе се прочитат буквално).


---

## Preflight — сканиране преди синтез

Проверява текста за неща, които могат да счупят конвертирането:

- умлаути/чужди букви, невидими/управляващи символи, смесена кирилица+латиница;
- много дълги думи (>30 знака), URL-и/имейли, двойни интервали, emoji.

```powershell
python -m src.preflight --epub
python -m src.preflight --file книга.txt --report pf.txt
```

---

## Демо режим и качество на звука

**Демо** — бърза проверка: избира няколко представителни глави (първа, средна,
последна; избягва прекалено дългите) и ги записва в подпапка **`demo/`**, без да
пипа основната конверсия.

```powershell
python -m app.console --input книга.epub --demo 3
```

**Качество (bitrate):** изходът е MP3, моно, 24 kHz, **64 kbps** — прозрачно за говор.
Моделът синтезира 24 kHz моно, т.е. 128/256 kbps не добавят качество, само размер.
За съвместимост — `--bitrate 128k`.

---

## Произношение (лексикон)

За думи, които моделът произнася грешно, ползвай **фонетично пренаписване**:

| Файл | Роля |
|---|---|
| `data/lexicon.tsv` | `дума<TAB>форма`, по един на ред (`#` = коментар) |
| `data/glossary.json` | ръчни поправки, приоритет; може многословни |

```powershell
python -m src.lexicon_build --top 300   # шаблон с топ-думите на книгата
python -m src.lexicon_report            # какво липсва → out\lexicon\oov.txt
```

---

## Портабъл версия (без инсталация)

За разпространение: **портабъл папка** — работи без Python и без интернет.
Съдържа вграден Python 3.14, пакети, ffmpeg, **espeak-ng** и моделите bgmtts3.

```
portable\
├── Start-Console.bat     ← двоен клик
├── python\               вграден Python + пакети
├── bin\                  ffmpeg + espeak\
├── models\               bgmtts3
├── app\  src\  data\
└── out\                  резултати
```

Сглобяване (машина с интернет): `powershell -ExecutionPolicy Bypass -File tools\build_portable.ps1`
(приема `-FFmpegBin <път>`). CI: `.github/workflows/release-portable.yml` сглобява
портабъла автоматично при нов release.

> Архитектура: интерфейсите (конзола сега, GUI по-късно) са „черупки" над
> `src/portable/core.py` (`run_job` + callback събития).

---

## Структура

```
src/
├── config.py         настройки
├── epub_parser.py    toc.ncx / spine (EPUB 2 и 3, подпапки)
├── extract.py        HTML → блокове
├── normalize_bg.py   българска нормализация
├── chunker.py        реже по изречения
├── lexicon.py        фонетичен речник
├── preflight.py      сканиране на текст
├── audio.py          сегменти → MP3 (loudnorm, atempo, ID3)
├── pipeline.py       глава → MP3
├── engines/          base, bgmtts (основен), edge
├── build.py, from_text.py, manifest.py, status.py, retag.py, finalize.py, to_m4b.py
└── portable/         ядро + входове + събития (конзола/GUI)

app/console.py        конзола (меню + CLI)
tools/build_portable.ps1
```

---

## Настройки

В `src/config.py`:

```python
ATEMPO_SPEED = 1.0   # темпо след синтеза (0.9 = -10%), без промяна на тембъра
MP3_BITRATE  = "64k"
LOUDNORM     = "loudnorm=I=-18:TP=-2:LRA=11"
```

> Глас/скорост/битрейт/папка — през аргументи на `app.console`.

---

## Лиценз

Кодът е под **MIT** (вж. [`LICENSE`](LICENSE)). Ползва отворения модел **bgmtts3** (MIT) и
**espeak-ng** (GPL-3.0, отделен .exe) — вж. [`NOTICE`](NOTICE).

> Преди голяма конверсия пусни **preflight** — открива тези проблеми.
