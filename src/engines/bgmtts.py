"""bgmtts3 engine — български неврален TTS, който работи ЛОКАЛНО (CPU).

Отворен модел (MIT): HuggingFace ``monydochev/bgmtts3``, пакет ``bgmtts3``.
За разлика от Edge, моделът има **невронен модел за ударения** (без речник) и
приема собствени ударения ударенията чрез ``+`` / акцент. Затова решава
хиперкоректността („четат" -> „четЪт", „мъжа" -> „мъжЪ").

Гласове: ``woman, man, woman2, man2, woman3, man3``.

``synth()`` връща float32 @ 24 kHz (numpy). За да спазим интерфейса на
pipeline-а (MP3 сегменти), тук записваме временен WAV и го конвертираме в MP3
с ffmpeg. Работи офлайн; моделите се теглят веднъж при първото зареждане.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from .. import config
from ..audio import ffmpeg_bin
from .base import TTSEngine, TTSError

# Публичен модел, MIT (вж. TODO.md §9).
DEFAULT_REPO = "monydochev/bgmtts3"
# Ограничаваме се до два гласа (мъжки + женски); моделът има и woman2/man2/... .
VOICES = ("woman", "man")
DEFAULT_VOICE = "man"


class BgmTTS(TTSEngine):
    """Локален български TTS (bgmtts3, ONNX/CPU)."""

    name = "bgmtts"

    def __init__(
        self,
        voice: str = DEFAULT_VOICE,
        speed: float = 1.0,
        stress: bool = True,
        melody: float = 1.0,
        model_dir: str | os.PathLike | None = None,
        repo: str = DEFAULT_REPO,
        small: bool = False,
        threads: int = 0,
    ) -> None:
        if voice not in VOICES:
            raise TTSError(f"Непознат глас '{voice}'. Допустими: {', '.join(VOICES)}")
        self.voice = voice
        self.speed = speed
        self.stress = stress
        self.melody = melody
        self.model_dir = model_dir
        self.repo = repo
        self.small = small
        self.threads = threads
        self._tts = None  # лениво зареждане

    # ------------------------------------------------------------------
    def _load(self):
        if self._tts is not None:
            return self._tts
        try:
            from bgmtts3 import TTS  # лениво: пакетът може да липсва
        except Exception as exc:  # noqa: BLE001
            raise TTSError(
                "Пакетът 'bgmtts3' не е инсталиран. Инсталирай от "
                f"https://huggingface.co/{self.repo} (bgmtts3 wheel)."
            ) from exc
        try:
            self._tts = TTS(
                model_dir=self.model_dir,
                repo=self.repo,
                small=self.small,
                threads=self.threads,
            )
        except Exception as exc:  # noqa: BLE001 - мрежа/модел
            raise TTSError(f"bgmtts3 не се зареди: {exc}") from exc
        return self._tts

    # ------------------------------------------------------------------
    def _synth_array(self, text: str):
        tts = self._load()
        try:
            return tts.synth(
                text,
                voice=self.voice,
                speed=self.speed,
                stress=self.stress,
                melody=self.melody,
            )
        except RecursionError:
            # G2P нормализаторът на модела влиза в безкрайна рекурсия при някои
            # чужди думи (напр. „Fingerspitzengefühl"). Опитваме пак без модела
            # за ударения (нашият лексикон вече е пренаписал текста).
            try:
                return tts.synth(
                    text,
                    voice=self.voice,
                    speed=self.speed,
                    stress=False,
                    melody=self.melody,
                )
            except Exception as exc2:  # noqa: BLE001
                raise TTSError(
                    f"bgmtts3 синтез се провали (дори без stress): {exc2}"
                ) from exc2
        except Exception as exc:  # noqa: BLE001
            raise TTSError(f"bgmtts3 синтез се провали: {exc}") from exc

    # ------------------------------------------------------------------
    def synthesize(self, text: str, out_path: str) -> None:
        """Синтезира ``text`` -> MP3 на ``out_path`` (24 kHz mono)."""
        text = text.strip()
        if not text:
            raise TTSError("Празен текст за синтез")

        audio = self._synth_array(text)
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        # numpy float32 -> временен WAV -> MP3 (същите параметри като Edge сегментите)
        import soundfile as sf  # зависимост на bgmtts3

        with tempfile.TemporaryDirectory(prefix="bgmtts_") as tmp:
            wav = Path(tmp) / "seg.wav"
            sf.write(str(wav), audio, config.SAMPLE_RATE, subtype="PCM_16")
            proc = subprocess.run(
                [
                    ffmpeg_bin(), "-y", "-i", str(wav),
                    "-ac", "1", "-ar", str(config.SAMPLE_RATE),
                    "-c:a", "libmp3lame", "-b:a", config.MP3_BITRATE,
                    str(out),
                ],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
            )
            if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
                msg = proc.stdout.decode("utf-8", "replace")[-1500:]
                raise TTSError(f"ffmpeg (bgmtts WAV->MP3) се провали:\n{msg}")

    # ------------------------------------------------------------------
    def stress_text(self, text: str) -> str:
        """Текстът с ударенията, които моделът ще прочете (за диагностика)."""
        return self._load().stress_text(text)

    def ipa(self, text: str) -> str:
        """IPA транскрипция (за диагностика)."""
        return self._load().ipa(text)
