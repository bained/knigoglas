"""Edge TTS engine (безплатен, Microsoft neural гласове).

Гласове за български:
  * ``bg-BG-BorislavNeural`` (мъжки)
  * ``bg-BG-KalinaNeural``   (женски)
"""
from __future__ import annotations

import asyncio
import re

import edge_tts

from .. import config
from .base import TTSEngine, TTSError

RETRIES = 3
BACKOFF_S = (2, 5, 10)


class EdgeTTS(TTSEngine):
    name = "edge"

    def __init__(
        self,
        voice: str = config.VOICE,
        rate: str = config.RATE,
        volume: str = config.VOLUME,
        pitch: str = config.PITCH,
    ) -> None:
        self.voice = voice
        self.rate = rate
        self.volume = volume
        self.pitch = pitch

    # ------------------------------------------------------------------
    async def _synth_async(self, text: str, out_path: str) -> None:
        communicate = edge_tts.Communicate(
            text,
            self.voice,
            rate=self.rate,
            volume=self.volume,
            pitch=self.pitch,
        )
        await communicate.save(out_path)

    # ------------------------------------------------------------------
    def synthesize(self, text: str, out_path: str) -> None:
        text = text.strip()
        if not text:
            raise TTSError("Празен текст за синтез")

        last: Exception | None = None
        for attempt in range(RETRIES):
            try:
                asyncio.run(self._synth_async(text, out_path))
                return
            except Exception as exc:  # noqa: BLE001 - cloud грешките са разнообразни
                last = exc
                if attempt < RETRIES - 1:
                    import time

                    time.sleep(BACKOFF_S[attempt])

        raise TTSError(f"Edge TTS се провали след {RETRIES} опита: {last}") from last

    # ------------------------------------------------------------------
    @staticmethod
    def list_bulgarian_voices() -> list[tuple[str, str]]:
        async def _ls() -> list[tuple[str, str]]:
            voices = await edge_tts.list_voices()
            return [
                (v["ShortName"], v["Gender"])
                for v in voices
                if v["Locale"].startswith("bg-")
            ]

        return asyncio.run(_ls())
