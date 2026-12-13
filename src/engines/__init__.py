"""TTS engine-и."""
from .base import TTSEngine, TTSError

# Edge и BgmTTS се внасят лениво (по-лека портабъл инсталация без edge-tts).
try:  # pragma: no cover - зависи от средата
    from .edge import EdgeTTS
    _HAS_EDGE = True
except Exception:  # noqa: BLE001
    EdgeTTS = None  # type: ignore[assignment]
    _HAS_EDGE = False

try:  # pragma: no cover - зависи от средата
    from .bgmtts import BgmTTS
    _HAS_BGM = True
except Exception:  # noqa: BLE001
    BgmTTS = None  # type: ignore[assignment]
    _HAS_BGM = False

__all__ = ["TTSEngine", "TTSError", "EdgeTTS", "BgmTTS", "_HAS_EDGE", "_HAS_BGM"]
