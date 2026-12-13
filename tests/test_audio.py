"""Тестове за atempo (P2): темпо без промяна на тембъра.

Unit тестовете не пипат ffmpeg; интеграционният генерира кратък тон.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.audio import _atempo_filter, concat_to_mp3, ffmpeg_bin, ffprobe_bin


# --- unit тестове за _atempo_filter ----------------------------------------
def test_atempo_off_is_empty() -> None:
    assert _atempo_filter(1.0) == ""


def test_atempo_slower_single() -> None:
    assert _atempo_filter(0.9) == "atempo=0.9"


def test_atempo_faster_single() -> None:
    assert _atempo_filter(1.25) == "atempo=1.25"


def test_atempo_above_two_chains() -> None:
    # 3.0 -> atempo=2, atempo=1.5 (всяка стъпка в 0.5..2.0)
    assert _atempo_filter(3.0) == "atempo=2,atempo=1.5"


def test_atempo_below_half_chains() -> None:
    # 0.25 -> atempo=0.5, atempo=0.5
    assert _atempo_filter(0.25) == "atempo=0.5,atempo=0.5"


def test_atempo_invalid_raises() -> None:
    with pytest.raises(ValueError):
        _atempo_filter(0)


# --- интеграционен тест (реален ffmpeg) -------------------------------------
def _tone_mp3(path: Path, seconds: float = 1.0) -> Path:
    subprocess.run(
        [
            ffmpeg_bin(), "-y", "-f", "lavfi",
            "-i", f"sine=frequency=220:duration={seconds}:sample_rate=24000",
            "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", str(path),
        ],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True,
    )
    return path


def _duration(path: Path) -> float:
    res = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def test_atempo_slower_makes_longer_audio(tmp_path: Path) -> None:
    """speed=0.9 трябва да даде ~10% по-дълго аудио от speed=1.0."""
    tone = _tone_mp3(tmp_path / "tone.mp3", seconds=2.0)

    normal = tmp_path / "normal.mp3"
    slower = tmp_path / "slower.mp3"
    concat_to_mp3([tone], normal, title="t", speed=1.0)
    concat_to_mp3([tone], slower, title="t", speed=0.9)

    d_normal = _duration(normal)
    d_slower = _duration(slower)

    assert d_normal > 0 and d_slower > 0
    # 0.9 => дължина ~ x1.111; допускаме широк толеранс заради MP3 кадри
    assert d_slower > d_normal * 1.05
    assert d_slower < d_normal * 1.25
