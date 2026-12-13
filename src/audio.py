"""Сглобяване на аудиото: сегменти -> един MP3 с паузи, loudnorm и ID3.

Edge TTS връща MP3 (24 kHz, mono). За да има естествени паузи между абзаците,
между сегментите се вмъкват тихи MP3 парчета с точно зададена дължина, след
което всичко се конкатенира и пре-кодира веднъж с ffmpeg (с ``loudnorm``).
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import config


def ffmpeg_bin() -> str:
    """Път до ffmpeg: env FFMPEG_BIN → PATH → известни fallback папки."""
    env = os.environ.get("FFMPEG_BIN")
    if env and Path(env).exists():
        return env
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    for d in config.FFMPEG_FALLBACK_DIRS:
        cand = Path(d) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if cand.exists():
            return str(cand)
    raise RuntimeError(
        "ffmpeg не е намерен (нито в PATH, нито в известните папки). "
        "Задай env FFMPEG_BIN или инсталирай ffmpeg."
    )


def ffprobe_bin() -> str:
    """Път до ffprobe (до него винаги стои ffmpeg в същия bin)."""
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    ff = Path(ffmpeg_bin())
    cand = ff.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    return str(cand if cand.exists() else ff)


def _run(args: list[str]) -> None:
    proc = subprocess.run(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
    )
    if proc.returncode != 0:
        msg = proc.stdout.decode("utf-8", "replace")[-2000:]
        raise RuntimeError(f"ffmpeg се провали ({proc.returncode}):\n{msg}")


def make_silence(path: Path, ms: int, sample_rate: int = config.SAMPLE_RATE) -> Path:
    """Създава тих MP3 с точна дължина."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _run([
        ffmpeg_bin(), "-y", "-f", "lavfi",
        "-i", f"anullsrc=r={sample_rate}:cl=mono",
        "-t", f"{ms / 1000:.3f}",
        "-c:a", "libmp3lame", "-b:a", config.MP3_BITRATE,
        str(path),
    ])
    return path


def _atempo_filter(speed: float) -> str:
    """Връща ffmpeg atempo филтър(и) за дадена скорост.

    Един ``atempo`` приема стойности само в [0.5, 2.0]. Извън диапазона
    верижираме няколко филтъра (напр. 3.0 -> ``atempo=2,atempo=1.5``).
    Филтърът променя темпото, без да пипа височината (тембъра) на гласа.
    Връща празен низ при speed == 1.0 (нищо за прилагане).
    """
    if speed <= 0:
        raise ValueError(f"atempo speed трябва да е > 0, получено: {speed}")
    if abs(speed - 1.0) < 1e-6:
        return ""

    parts: list[float] = []
    remaining = speed
    # всяка стъпка в 0.5..2.0
    while remaining > 2.0:
        parts.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        parts.append(0.5)
        remaining /= 0.5
    parts.append(remaining)
    return ",".join(f"atempo={p:.6g}" for p in parts)


def concat_to_mp3(
    parts: list[Path],
    out_path: Path,
    *,
    title: str | None = None,
    track: tuple[int, int] | None = None,
    loudnorm: bool = True,
    speed: float = config.ATEMPO_SPEED,
    album: str | None = None,
    artist: str | None = None,
) -> Path:
    """Конкатенира MP3 парчетата в един файл с тагове.

    ``speed`` != 1.0 променя темпото на готовото аудио чрез ``atempo``
    (без промяна на тембъра). Паузите се разтягат/свиват пропорционално.
    """
    if not parts:
        raise ValueError("Няма аудио части за сглобяване")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_path.with_suffix(".concat.txt")
    with list_file.open("w", encoding="utf-8") as fh:
        for p in parts:
            safe = str(p.resolve()).replace("\\", "/").replace("'", r"'\''")
            fh.write(f"file '{safe}'\n")

    filters: list[str] = []
    if loudnorm:
        filters.append(config.LOUDNORM)
    # atempo (темпо без промяна на тембъра) — след loudnorm, преди resample
    atempo = _atempo_filter(speed)
    if atempo:
        filters.append(atempo)
    # изравняваме и честотата на дискретизация
    filters.append(f"aresample={config.SAMPLE_RATE}")

    args = [
        ffmpeg_bin(), "-y",
        "-f", "concat", "-safe", "0", "-i", str(list_file),
        "-af", ",".join(filters),
        "-ac", "1", "-ar", str(config.SAMPLE_RATE),
        "-c:a", "libmp3lame", "-b:a", config.MP3_BITRATE,
    ]

    meta: list[str] = [f"album={album or config.BOOK_ALBUM}", f"artist={artist or config.BOOK_AUTHOR}"]
    if title:
        meta.append(f"title={title}")
    if track:
        meta.append(f"track={track[0]}/{track[1]}")
    args += ["-id3v2_version", "3", "-write_id3v1", "1"]
    for m in meta:
        args += ["-metadata", m]
    args.append(str(out_path))

    _run(args)
    list_file.unlink(missing_ok=True)
    return out_path
