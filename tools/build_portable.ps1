# Сглобява ПОРТАБЪЛ папка за Voice-book reading (конзолна версия).
# Употреба:  powershell -ExecutionPolicy Bypass -File tools\build_portable.ps1 [-Version 1.2.0]
# Резултат:  .\portable\  (една папка; стартирай Start-Console.bat)
#            + knigoglas-portable-<version>.zip  (чист архив за качване)
#
# Изисква: интернет (сваля embeddable Python + ffmpeg), наличен .venv с
#          инсталирани пакети, HF кеш с моделите bgmtts3.
#
# Забележка за ffmpeg: -FFmpegBin трябва да е папка с ffmpeg.exe, ffprobe.exe
# и (ако са shared билд) DLL-овете до тях. Скриптът копира и *.dll — така
# работи и статичен, и shared билд. Препоръчително: ffmpeg 9.1 lgpl-shared
# (154 MB вместо 282 MB при static full и ZIP 64 MB вместо 140 MB).

param(
  [string]$FFmpegBin = 'C:\ffmpeg-7.1\ffmpeg-7.1-full_build\bin',
  [string]$Version = ''
)

$ErrorActionPreference = 'Stop'
function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "ГРЕШКА: $msg" -ForegroundColor Red; exit 1 }

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
# $PSScriptRoot е по-надежден (винаги абсолютен), особено при ./tools/... в CI
if ($PSScriptRoot) {
  $Root = Split-Path -Parent $PSScriptRoot
}
$Root = (Resolve-Path $Root).Path
Set-Location $Root
$Portable = Join-Path $Root 'portable'
$PyVer = '3.14.10'
Write-Host "Root: $Root"

$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { Fail "Липсва .venv\Scripts\python.exe" }

$sysVer = & $venvPy -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($sysVer -ne ($PyVer -replace '\.\d+$','')) {
  Write-Host "Внимание: venv е $sysVer, embeddable ще е $PyVer" -ForegroundColor Yellow
}

Step "1/9 Създавам структура$Portable"
if (Test-Path $Portable) { Remove-Item $Portable -Recurse -Force }
New-Item -ItemType Directory -Path $Portable | Out-Null
foreach ($d in 'python','models','bin','app','data','out') {
  New-Item -ItemType Directory -Path (Join-Path $Portable $d) | Out-Null
}

Step "2/9 Свалям embeddable Python $PyVer"
$zip = Join-Path $env:TEMP "python-$PyVer-embed-amd64.zip"
$url = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
if (-not (Test-Path $zip)) {
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
}
Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $Portable 'python') -Force
Write-Host "OK: Python embeddable"

Step "3/9 Копирам site-packages от venv (същата версия -> ABI съвместим)"
$srcSP = Join-Path $Root '.venv\Lib\site-packages'
$dstSP = Join-Path $Portable 'python\Lib\site-packages'
New-Item -ItemType Directory -Path (Join-Path $Portable 'python\Lib') -Force | Out-Null
New-Item -ItemType Directory -Path $dstSP -Force | Out-Null
# Копираме ЦЕЛИЯ site-packages с изключения (по-надеждно от изброяване:
# soundfile е модул-файл, numpy.libs е папка с DLL и т.н.).
$excludeRx = '^(_pytest|pytest|pytest-.*|edge_tts|edge_tts-.*|pip|setuptools|pkg_resources|wheel|wheel-.*|distutils-precedence|__pycache__|pygments|Pygments-.*|hf_xet|hf_xet-.*)'
Get-ChildItem $srcSP -Force | Where-Object { $_.Name -notmatch $excludeRx } | ForEach-Object {
  Copy-Item -Recurse -Force $_.FullName (Join-Path $dstSP $_.Name)
}
Write-Host "OK: site-packages копиран"

Step "4/9 Настройвам ._pth (добавям Lib\site-packages и корена на приложението)"
$pth = Get-ChildItem (Join-Path $Portable 'python') -Filter 'python*._pth' | Select-Object -First 1
if (-not $pth) { Fail "Не намирам python*._pth в embeddable пакета" }
$appRoot = (Resolve-Path $Portable).Path -replace '\\','/'
$pthContent = @(
  "python$($PyVer.Split('.')[0])$($PyVer.Split('.')[1]).zip",
  ".",
  "Lib\site-packages",
  "..",
  "..\app",
  "import site"
)
Set-Content -Path $pth.FullName -Value $pthContent -Encoding ASCII
Write-Host "OK: $($pth.Name) настроен"

Step "5/9 Копирам ffmpeg/ffprobe (+ DLL при shared билд)"
$ff = $FFmpegBin
if (-not (Test-Path "$ff\ffmpeg.exe")) { Fail "Липсва $ff\ffmpeg.exe (подай -FFmpegBin или вж. config.FFMPEG_FALLBACK_DIRS)" }
Copy-Item "$ff\ffmpeg.exe","$ff\ffprobe.exe" (Join-Path $Portable 'bin') -Force
# Shared билд (напр. BtbN lgpl-shared) има нужда и от DLL-овете до exe-то:
# avcodec, avdevice, avfilter, avformat, avutil, swresample, swscale.
$dlls = Get-ChildItem $ff -Filter '*.dll' -File -ErrorAction SilentlyContinue
if ($dlls) {
  $dlls | Copy-Item -Destination (Join-Path $Portable 'bin') -Force
  Write-Host "OK: ffmpeg + $($dlls.Count) DLL от $ff"
} else {
  Write-Host "OK: ffmpeg/ffprobe (статичен билд) от $ff"
}
$ffMB = [math]::Round((Get-ChildItem (Join-Path $Portable 'bin') -File | Measure-Object Length -Sum).Sum/1MB, 1)
Write-Host "    ffmpeg общо: $ffMB MB"

Step "6/9 Копирам espeak-ng (английско произношение) в bin\espeak"
# 1.52 build крашва (access violation), затова ползваме проверената 1.49.2.
# MSI се РАЗАРХИВИРА с msiexec /a (без инсталация).
$espVer = '1.49.2'
$espMsi = Join-Path $env:TEMP "espeak-$espVer.msi"
if (-not (Test-Path $espMsi)) {
  Invoke-WebRequest -Uri "https://github.com/espeak-ng/espeak-ng/releases/download/$espVer/espeak-ng-x64.msi" -OutFile $espMsi -UseBasicParsing
}
$espTmp = Join-Path $env:TEMP "espeak_extract_$espVer"
if (Test-Path $espTmp) { Remove-Item $espTmp -Recurse -Force }
New-Item -ItemType Directory $espTmp | Out-Null
$mi = Start-Process msiexec -ArgumentList @('/a', "`"$espMsi`"", '/qn', "TARGETDIR=`"$espTmp`"") -Wait -PassThru
$espSrc = Get-ChildItem $espTmp -Recurse -Filter 'espeak-ng.exe' | Select-Object -First 1
if (-not $espSrc) { Fail "espeak-ng не се извлече от MSI" }
$espDir = $espSrc.DirectoryName
$espDst = Join-Path $Portable 'bin\espeak'
New-Item -ItemType Directory $espDst -Force | Out-Null
Copy-Item (Join-Path $espDir 'espeak-ng.exe'),(Join-Path $espDir 'libespeak-ng.dll') $espDst -Force
Copy-Item (Join-Path $espDir 'espeak-ng-data') (Join-Path $espDst 'espeak-ng-data') -Recurse -Force
Write-Host "OK: espeak-ng $espVer -> bin\espeak"

Step "7/9 Копирам моделите bgmtts3 (плоска папка -> model_dir)"
$hub = Join-Path $env:USERPROFILE '.cache\huggingface\hub\models--monydochev--bgmtts3\snapshots'
$snap = Get-ChildItem $hub -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $snap) { Fail "Не намирам bgmtts3 в HF кеша; пусни веднъж инструмента, за да се изтеглят" }
$models = Join-Path $Portable 'models'
Get-ChildItem $snap.FullName -File | Where-Object { $_.Extension -in '.onnx','.json' } |
  ForEach-Object { Copy-Item $_.FullName (Join-Path $models $_.Name) -Force }
$mSize = [math]::Round((Get-ChildItem $models | Measure-Object Length -Sum).Sum/1MB,1)
Write-Host "OK: модели ($mSize MB)"

Step "8/9 Копирам кода (src, app, data) + конфиг"
# ВАЖНО: Copy-Item -Recurse КЪМ съществуваща папка прави ВЛОЖЕНА подпапка
# (app/app, src/src) вместо да слее съдържанието. Затова копираме съдържанието
# на източника (src\*), а не папката. Вж. docs/HANDOVER.md клопка 13.
foreach ($d in 'src','app','data') {
  $from = Join-Path $Root $d
  $to = Join-Path $Portable $d
  if (-not (Test-Path $from)) { Fail "Липсва изходната папка $from (Root=$Root)" }
  New-Item -ItemType Directory -Force $to | Out-Null
  # Копираме елемент по елемент (без wildcard '*' — в някои среди се държи
  # непредвидимо и пропуска файлове, вж. docs/HANDOVER.md клопка 14).
  foreach ($item in (Get-ChildItem -LiteralPath $from -Force)) {
    Copy-Item -LiteralPath $item.FullName -Destination $to -Recurse -Force
  }
  $n = (Get-ChildItem $to -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object).Count
  if (-not $n) { Fail "Копирането на $d се провали — $to е празна" }
  Write-Host "  $d -> $to ($n файла)"
}
# задължителни файлове — без тях програмата не стартира
foreach ($req in 'src\portable\core.py', 'src\portable\events.py', 'src\portable\inputs.py',
                 'src\portable\__init__.py', 'app\console.py', 'app\__init__.py',
                 'src\pipeline.py', 'src\extract.py', 'src\engines\bgmtts.py') {
  if (-not (Test-Path (Join-Path $Portable $req))) {
    Fail "След копирането липсва $req в $Portable"
  }
}
Write-Host "OK: критичните файлове са налични"
# чистене на __pycache__ и на стари вложени копия (app\app, src\src — караха
# launcher-а да зарежда СТАР код, вж. docs/HANDOVER.md клопка 10)
foreach ($nested in (Join-Path $Portable 'app\app'), (Join-Path $Portable 'src\src')) {
  if (Test-Path $nested) { Remove-Item $nested -Recurse -Force }
}
Get-ChildItem (Join-Path $Portable 'src'),(Join-Path $Portable 'app') -Recurse -Directory -Filter '__pycache__' |
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# config: моделите са локални -> казваме на bgmtts да ползва ../models
$cfg = Join-Path $Portable 'app\portable_config.py'
Set-Content -Path $cfg -Encoding UTF8 -Value @'
"""Портабъл настройки: локални модели и ffmpeg, офлайн."""
from pathlib import Path
import os

BASE = Path(__file__).resolve().parent.parent   # portable/
os.environ.setdefault("HF_HUB_OFFLINE", "1")
MODEL_DIR = str(BASE / "models")
FFMPEG_DIR = str(BASE / "bin")
'@

# launcher: подава model_dir/ffmpeg към оригиналния console
$launch = Join-Path $Portable 'app\portable_launch.py'
Set-Content -Path $launch -Encoding UTF8 -Value @'
"""Стартов entry за портабъла: настройва пътищата и пуска конзолата."""
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SP = BASE / "python" / "Lib" / "site-packages"
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "app"))

import os
# ffmpeg от bin/ и локални модели (офлайн)
os.environ["PATH"] = str(BASE / "bin") + os.pathsep + os.environ.get("PATH", "")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
# embeddable Python не добавя DLL-овете на пакетите автоматично -> правим го ние
for sub in ("numpy.libs", "onnxruntime", "onnxruntime" + os.sep + "capi"):
    d = SP / sub
    if d.is_dir():
        try:
            os.add_dll_directory(str(d))
        except (AttributeError, OSError):
            pass
        os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]

from src import config
config.FFMPEG_FALLBACK_DIRS.insert(0, BASE / "bin")

# казваме на bgmtts3 да ползва локалната папка с модели
import src.engines.bgmtts as _b
_orig_init = _b.BgmTTS.__init__   # ЗАПАЗИ оригинала ПРЕДИ замяната (иначе рекурсия)
def _patched_init(self, *a, **kw):
    kw.setdefault("model_dir", str(BASE / "models"))
    _orig_init(self, *a, **kw)
_b.BgmTTS.__init__ = _patched_init

import app.console as _console
raise SystemExit(_console.main())
'@
Write-Host "OK: код + launcher"

Step "8b/9 Стартови .bat"
Set-Content -Path (Join-Path $Portable 'Start-Console.bat') -Encoding ASCII -Value @'
@echo off
cd /d "%~dp0"
"python\python.exe" "app\portable_launch.py" %*
pause
'@
Write-Host "OK: Start-Console.bat"

Step "9/9 Почистване на кешове и създаване на ZIP"
# 1) .pyc/.pyo кешове (генерират се при първо пускане; ~36 MB)
Get-ChildItem $Portable -Recurse -File -Include '*.pyc','*.pyo' -Force |
  Remove-Item -Force -ErrorAction SilentlyContinue
# 2) всички __pycache__ (вкл. вътре в site-packages)
Get-ChildItem $Portable -Recurse -Directory -Filter '__pycache__' -Force |
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
# 3) тестове и резултати — не са нужни на потребителя
foreach ($junk in 'tests', '_pytest_cache', '.pytest_cache', '.git') {
  $p = Join-Path $Portable $junk
  if (Test-Path $p) { Remove-Item $p -Recurse -Force -ErrorAction SilentlyContinue }
}
Get-ChildItem (Join-Path $Portable 'out') -Force -ErrorAction SilentlyContinue |
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
# 4) библиотеки, които не се ползват офлайн (транзитивни, само за теглене/CLI)
$sp = Join-Path $Portable 'python\Lib\site-packages'
foreach ($junk in 'pygments', 'hf_xet', 'pygments-*.dist-info', 'hf_xet-*.dist-info') {
  Get-ChildItem $sp -Filter $junk -Force -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}
$sizeMB = [math]::Round((Get-ChildItem $Portable -Recurse -File | Measure-Object Length -Sum).Sum/1MB, 0)
Write-Host "OK: почистено (папка: $sizeMB MB)"

# ZIP: версия от param или дата
if (-not $Version) { $Version = Get-Date -Format 'yyyy.MM.dd' }
$zipPath = Join-Path $Root "knigoglas-portable-$Version.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Write-Host "ZIP: $zipPath (това отнема няколко минути)…"
$sw = [Diagnostics.Stopwatch]::StartNew()
Add-Type -AssemblyName System.IO.Compression.FileSystem
# Fastest: файловете (exe/dll/onnx) вече са компресирани; Optimal е 5-10x
# по-бавен за ~1-2 MB разлика. Ако има 7-Zip, ползваме го (по-бърз и по-малък).
$sevenZip = @(
  'C:\Program Files\7-Zip\7z.exe',
  'C:\Program Files (x86)\7-Zip\7z.exe'
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($sevenZip) {
  & $sevenZip a -tzip -mx=5 -mmt=on $zipPath (Join-Path $Portable '*') | Out-Null
} else {
  [System.IO.Compression.ZipFile]::CreateFromDirectory(
    $Portable, $zipPath, [System.IO.Compression.CompressionLevel]::Fastest, $true)
}
$sw.Stop()
$zipMB = [math]::Round((Get-Item $zipPath).Length/1MB, 0)
Write-Host "OK: ZIP готов за $([math]::Round($sw.Elapsed.TotalSeconds,0)) s"
Write-Host "OK: $zipPath ($zipMB MB)"

Write-Host "`nГОТОВО. Портабъл: $Portable" -ForegroundColor Green
Write-Host "Стартирай: portable\Start-Console.bat" -ForegroundColor Green
Write-Host "За качване: $zipPath" -ForegroundColor Green