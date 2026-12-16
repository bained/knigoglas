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

# --- espeak-ng (английско произношение на чуждите думи) --------------------
# bgmtts3 вика ``subprocess.run(["espeak-ng", ...])`` и разчита на PATH.
# На Windows това е крехко: embeddable Python, кирилица в пътя, стартиране
# от друг диск, или PATH, зададен след старта на процеса → „espeak-ng not
# found“ и английските думи се четат с български звуци. Затова тук подаваме
# АБСОЛЮТНИЯ път до espeak-ng.exe (env ``ESPEAK_BIN`` или ``bin/espeak``).
espeak_patched = False


def _find_espeak() -> Path | None:
    """Абсолютен път до espeak-ng.exe: env ESPEAK_BIN → PATH → bin/espeak."""
    import sys

    exe_name = "espeak-ng.exe" if os.name == "nt" else "espeak-ng"
    env = os.environ.get("ESPEAK_BIN")
    if env:
        p = Path(env)
        if p.is_dir():
            p = p / exe_name
        if p.exists():
            return p
    import shutil
    found = shutil.which("espeak-ng")
    if found:
        return Path(found)
    # Портабъл: <корен>/bin/espeak/espeak-ng.exe. Проверяваме няколко възможни
    # корена, за да работи и от .venv, и от вградения Python в портабъла:
    #   * config.ROOT              — коренът на репото/портабъла (родител на src/)
    #   * папката на python.exe    — portable/python/ → ../ = portable/
    #   * текущата папка и родителя ѝ
    bases: list[Path] = [config.ROOT]
    try:
        py = Path(sys.executable).resolve()
        bases += [py.parent, py.parent.parent]
    except Exception:  # noqa: BLE001
        pass
    bases += [Path.cwd(), Path.cwd().parent]
    for base in bases:
        for sub in (Path("bin") / "espeak", Path("espeak"), Path()):
            cand = base / sub / exe_name
            if cand.exists():
                return cand
    return None


def patch_espeak(verbose: bool = False) -> Path | None:
    """Казва на bgmtts3 да ползва конкретния espeak-ng.exe (абсолютен път).

    Прави го, като обвива ``bgmtts3.frontend.g2p_en._espeak_run`` и подава
    пълния път вместо името. Идемпотентно: повторно викане не прави нищо.
    Връща пътя до espeak-ng или ``None``, ако не е намерен.
    """
    global espeak_patched
    exe = _find_espeak()
    if exe is None:
        return None
    if os.name == "nt":
        # ESPEAK_DATA_PATH трябва да сочи папката с данните (до .exe)
        data = exe.parent / "espeak-ng-data"
        if data.is_dir():
            os.environ.setdefault("ESPEAK_DATA_PATH", str(data))
    if espeak_patched:
        return exe
    try:
        from bgmtts3.frontend import g2p_en
    except Exception:  # noqa: BLE001 - пакетът може да липсва (Edge режим)
        return exe

    orig = g2p_en._espeak_run

    def _espeak_run(chunk):  # noqa: ANN001
        import subprocess

        from bgmtts3.frontend.symbols import SYMBOLS

        known = set("".join(SYMBOLS))
        try:
            raw = subprocess.run([str(exe), "-q", "--ipa", "-v", "en-us", chunk],
                                 capture_output=True, text=True).stdout
        except (FileNotFoundError, OSError):
            return orig(chunk)              # espeak изчезна → старото поведение
        out = [g2p_en._EN_MAP.get(c, c) for c in " ".join(raw.split())]
        ipa = "".join(c for c in out if c == " " or c in known).strip()
        return ipa.replace("tʃ", "ʧ").replace("dʒ", "ʤ")

    g2p_en._espeak_run = _espeak_run
    g2p_en._espeak.cache_clear()            # новите резултати да не са от кеша
    if verbose:
        print(f"espeak-ng: {exe}")
    espeak_patched = True
    return exe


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
