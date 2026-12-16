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
python -m app.console --input "F:\Books\book.epub"
```

Резултатът е в `out\book\` — по един MP3 на глава.

> ⚠️ Пътищата се слагат в **двойни кавички** (виж „Как се подават пътища“ по-долу).

---

## Как се подава входът и къде е изходът

| Вход | Резултат |
|---|---|
| `--input "book.epub"` | `out\book\` — MP3 на глава |
| `--input "book.txt"` (UTF-8) | `out\book\` — MP3 на глава |
| `--demo 3` | `out\book\demo\` — 3 примерни глави |
| `--out "D:\Audio books\book"` | в посочената папка |

**Таговете** (автор/заглавие) се взимат автоматично от метаданните на книгата —
всеки MP3 е с правилния автор и албум.

### Как се подават пътища (ВАЖНО)

Пътищата винаги се слагат **в двойни кавички** — така работят и с интервали, и с
български букви в името на папката:

```powershell
# ✅ правилно — пълен път, двойни кавички, обратни наклонени черти
python -m app.console --input "F:\Books\my book.epub" --out "D:\Audio books\my book"

# ✅ правилно — относителен път към текущата папка
python -m app.console --input "books\my-book.epub"

# ❌ грешно — без кавички при интервал: програмата получава две отделни думи
python -m app.console --input F:\Books\my book.epub

# ❌ грешно — наклонена черта наляво „\“ в края на път в кавички
#    PowerShell я приема като escape и чупи кавичката
python -m app.console --input "F:\Books\my book\"
```

Правила за безопасност:

1. **Винаги двойни кавички** около пътя (`"…"`).
2. **Пълният път** (с диска, напр. `F:\Books\...`) е най-надежден.
3. Вътре в пътя ползвай **`\`** (обратна наклонена черта). Ако пишеш `/`,
   Windows обикновено го разбира, но `\` е сигурно.
4. Никога не оставяй `\` непосредствено преди затварящата кавичка —
   добави име на файл (`"F:\Books\book.epub"`, не `"F:\Books\"`).
5. В интерактивното меню просто постави пътя **без кавички** — въпросът вече
   чете целия ред до Enter (напр. `F:\Books\my book.epub`).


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
| `python -m app.console --input "к.epub" --threads 8` | повече onnxruntime нишки |
| `python -m app.console --input "к.epub" --no-espeak` | без английско произношение (по-бързо) |
| `python -m app.console --input "к.txt" --max-chars 6000` | TXT без глави → части по ~6000 знака |
| `python -m app.console --input "к.epub" --force` | пре-генерира и готовите глави (напр. след поправка) |
| `python -m app.console --input "к.epub" --start-from 100` | започни от глава 100 (до края) |
| `python -m app.console --input "к.epub" --start-from 100 --limit 50` | глави 100–149 (диапазон) |

### Текстови файлове (.txt)

| Команда | Какво прави |
|---|---|
| `python -m app.console --input "к.txt" --split blank` | глави по празни редове |
| `python -m app.console --input "к.txt" --split "marker:##"` | глава започва с `##` |
| `python -m app.console --input "к.txt"` | целият файл = 1 глава |
| `python -m app.console --input "к.txt" --max-chars 6000` | **без глави**: реже на части по ~6000 знака, по край на изречение |

> При `--max-chars` файловете се именуват „книга (част 1)“, „(част 2)“…, но
> **гласът не казва „част N“** — чува се само текстът на книгата.

#### Как програмата разбира къде има глави

| Формат | Откъде се взимат главите |
|---|---|
| **EPUB** | от съдържанието на книгата (`toc.ncx` / EPUB 3 nav) — всяка точка от съдържанието = една глава; текстът се събира до следващата точка (дори да е разхвърлян в няколко HTML файла) |
| **EPUB 3 без toc.ncx** | всяка секция от `spine`-а = една глава |
| **TXT** | както кажеш: `--split blank` (2+ празни реда = нова глава), `--split "marker:##"` (ред, започващ с `##`), или нищо = целият файл е една глава |

Ако текстът **няма глави** (един дълъг `.txt`), ползвай **`--max-chars N`**:
текстът се реже на части до N знака, но **винаги на край на изречение** —
никога по средата на дума или изречение. Частите се именуват „*име на файла* (част 1)“,
„(част 2)“ и т.н., така че получаваш нормални по дължина MP3-ки. Препоръчително:
`--max-chars 6000` (~8–10 минути аудио на файл).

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

### Стартиране от портабъла

| Начин | Команда |
|---|---|
| двоен клик | `Start-Console.bat` (интерактивно меню) |
| команден ред | `python\python.exe app\portable_launch.py --input "F:\books\book.epub"` |
| със стартовия .bat | `Start-Console.bat --input "F:\books\book.epub" --voice woman` |

> ⚠️ В портабъла Python-ът е **вътре в папката** (`portable\python\python.exe`),
> не системният. Затова командите започват с **`python\python.exe`**, а не с `python`.
> Всички команди се пускат **от папката на портабъла** (там, където е `Start-Console.bat`).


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
