# Сглобява ПОРТАБЪЛ папка за Voice-book reading (конзолна версия).
# Употреба:  powershell -ExecutionPolicy Bypass -File tools\build_portable.ps1
# Резултат:  .\portable\  (една папка; стартирай Start-Console.bat)
#
# Изисква: интернет (сваля embeddable Python), наличен .venv с инсталирани пакети,
#          C:\ffmpeg-7.1 (ffmpeg/ffprobe), HF кеш с моделите bgmtts3.

param(
  [string]$FFmpegBin = 'C:\ffmpeg-7.1\ffmpeg-7.1-full_build\bin'
)

$ErrorActionPreference = 'Stop'
function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "ГРЕШКА: $msg" -ForegroundColor Red; exit 1 }

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
$Portable = Join-Path $Root 'portable'
$PyVer = '3.14.10'

$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) { Fail "Липсва .venv\Scripts\python.exe" }

$sysVer = & $venvPy -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($sysVer -ne ($PyVer -replace '\.\d+$','')) {
  Write-Host "Внимание: venv е $sysVer, embeddable ще е $PyVer" -ForegroundColor Yellow
}

Step "1/8 Създавам структура$Portable"
if (Test-Path $Portable) { Remove-Item $Portable -Recurse -Force }
New-Item -ItemType Directory -Path $Portable | Out-Null
foreach ($d in 'python','models','bin','app','data','out') {
  New-Item -ItemType Directory -Path (Join-Path $Portable $d) | Out-Null
}

Step "2/8 Свалям embeddable Python $PyVer"
$zip = Join-Path $env:TEMP "python-$PyVer-embed-amd64.zip"
$url = "https://www.python.org/ftp/python/$PyVer/python-$PyVer-embed-amd64.zip"
if (-not (Test-Path $zip)) {
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
}
Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $Portable 'python') -Force
Write-Host "OK: Python embeddable"

Step "3/8 Копирам site-packages от venv (същата версия -> ABI съвместим)"
$srcSP = Join-Path $Root '.venv\Lib\site-packages'
$dstSP = Join-Path $Portable 'python\Lib\site-packages'
New-Item -ItemType Directory -Path (Join-Path $Portable 'python\Lib') -Force | Out-Null
New-Item -ItemType Directory -Path $dstSP -Force | Out-Null
# Копираме ЦЕЛИЯ site-packages с изключения (по-надеждно от изброяване:
# soundfile е модул-файл, numpy.libs е папка с DLL и т.н.).
$excludeRx = '^(_pytest|pytest|pytest-.*|edge_tts|edge_tts-.*|pip|setuptools|pkg_resources|wheel|wheel-.*|distutils-precedence|__pycache__)'
Get-ChildItem $srcSP -Force | Where-Object { $_.Name -notmatch $excludeRx } | ForEach-Object {
  Copy-Item -Recurse -Force $_.FullName (Join-Path $dstSP $_.Name)
}
Write-Host "OK: site-packages копиран"

Step "4/8 Настройвам ._pth (добавям Lib\site-packages и корена на приложението)"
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

Step "5/8 Копирам ffmpeg/ffprobe"
$ff = $FFmpegBin
if (-not (Test-Path "$ff\ffmpeg.exe")) { Fail "Липсва $ff\ffmpeg.exe (подай -FFmpegBin или вж. config.FFMPEG_FALLBACK_DIRS)" }
Copy-Item "$ff\ffmpeg.exe","$ff\ffprobe.exe" (Join-Path $Portable 'bin') -Force
Write-Host "OK: ffmpeg/ffprobe from $ff"

Step "5b/8 Копирам espeak-ng (английско произношение) в bin\espeak"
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

Step "6/8 Копирам моделите bgmtts3 (плоска папка -> model_dir)"
$hub = Join-Path $env:USERPROFILE '.cache\huggingface\hub\models--monydochev--bgmtts3\snapshots'
$snap = Get-ChildItem $hub -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $snap) { Fail "Не намирам bgmtts3 в HF кеша; пусни веднъж инструмента, за да се изтеглят" }
$models = Join-Path $Portable 'models'
Get-ChildItem $snap.FullName -File | Where-Object { $_.Extension -in '.onnx','.json' } |
  ForEach-Object { Copy-Item $_.FullName (Join-Path $models $_.Name) -Force }
$mSize = [math]::Round((Get-ChildItem $models | Measure-Object Length -Sum).Sum/1MB,1)
Write-Host "OK: модели ($mSize MB)"

Step "7/8 Копирам кода (src, app, data) + конфиг"
foreach ($d in 'src','app','data') {
  Copy-Item -Recurse -Force (Join-Path $Root $d) (Join-Path $Portable $d)
}
# чистене на __pycache__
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

Step "8/8 Стартови .bat"
Set-Content -Path (Join-Path $Portable 'Start-Console.bat') -Encoding ASCII -Value @'
@echo off
cd /d "%~dp0"
"python\python.exe" "app\portable_launch.py" %*
pause
'@
Write-Host "OK: Start-Console.bat"

Write-Host "`nГОТОВО. Портабъл: $Portable" -ForegroundColor Green
Write-Host "Стартирай: portable\Start-Console.bat" -ForegroundColor Green