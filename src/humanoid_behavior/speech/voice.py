"""Text to samples: an on-board speech model, then a fixed-pitch robot tone mixed in."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
import yaml
from scipy import signal

MODEL_FILES = {
    "duration_predictor": "duration_predictor.int8.onnx",
    "text_encoder": "text_encoder.int8.onnx",
    "vector_estimator": "vector_estimator.int8.onnx",
    "vocoder": "vocoder.int8.onnx",
    "tts_json": "tts.json",
    "unicode_indexer": "unicode_indexer.bin",
    "voice_style": "voice.bin",
}


@dataclass(frozen=True)
class VoiceSettings:
    model_dir: Path
    voice: int = 7
    speed: float = 1.0
    steps: int = 8
    carrier_hz: float = 110.0
    carrier_mix: float = 0.5
    languages: tuple[str, ...] = ("ko", "en")
    max_length: int = 200


def load_settings(path: str | Path) -> VoiceSettings:
    path = Path(path).resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return VoiceSettings(
        model_dir=(path.parent / raw["model_dir"]).resolve(), voice=int(raw["voice"]), speed=float(raw["speed"]),
        steps=int(raw["steps"]), carrier_hz=float(raw["carrier_hz"]), carrier_mix=float(raw["carrier_mix"]),
        languages=tuple(raw["languages"]), max_length=int(raw["max_length"]),
    )


def pick_language(text: str, languages: Sequence[str] = ("ko", "en")) -> str:
    """One language per sentence: Korean when the text has any Hangul, else English."""
    hangul = any("\uac00" <= c <= "\ud7a3" or "\u3131" <= c <= "\u318e" for c in text)
    want = "ko" if hangul else "en"
    return want if want in languages else languages[0]


def robot_tone(x: np.ndarray, sr: int, hz: float, bands: int = 28, noise: float = 0.08) -> np.ndarray:
    """Channel vocoder: the speech envelope of each band on a sawtooth carrier of one fixed pitch."""
    t = np.arange(len(x)) / sr
    carrier = signal.sawtooth(2 * np.pi * hz * t) + noise * np.random.default_rng(0).standard_normal(len(x))
    edges = np.geomspace(100, min(9000, sr / 2 * 0.9), bands + 1)
    lowpass = signal.butter(2, 40, fs=sr, output="sos")
    out = np.zeros(len(x), dtype=np.float64)
    for lo, hi in zip(edges[:-1], edges[1:]):
        band = signal.butter(2, [lo, hi], btype="band", fs=sr, output="sos")
        envelope = np.maximum(signal.sosfilt(lowpass, np.abs(signal.sosfilt(band, x))), 0)
        out += signal.sosfilt(band, carrier) * envelope
    return out.astype(np.float32)


def mix_tone(x: np.ndarray, sr: int, hz: float, mix: float, peak: float = 0.89) -> np.ndarray:
    """Natural voice and robot tone, each at full scale first, then the sum at one peak level."""
    x = np.asarray(x, dtype=np.float32)
    if len(x) == 0:
        return x

    def unit(v: np.ndarray) -> np.ndarray:
        return v / (float(np.max(np.abs(v))) or 1.0)

    y = unit(x) if mix <= 0 else (1 - mix) * unit(x) + mix * unit(robot_tone(x, sr, hz))
    return (unit(y) * peak).astype(np.float32)


class Voice:
    """Loads the model once; say() returns the samples of one sentence."""

    def __init__(self, settings: VoiceSettings, threads: int = 4):
        import sherpa_onnx  # heavy, and not needed by the tests of the tone and the queue

        self.settings = settings
        missing = [f for f in MODEL_FILES.values() if not (settings.model_dir / f).is_file()]
        if missing:
            raise FileNotFoundError(f"speech model files missing in {settings.model_dir}: {', '.join(missing)}")
        self._sherpa = sherpa_onnx
        files = {k: str(settings.model_dir / f) for k, f in MODEL_FILES.items()}
        self._tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(**files), num_threads=threads, provider="cpu")))

    def say(self, text: str) -> tuple[np.ndarray, int]:
        s = self.settings
        gen = self._sherpa.GenerationConfig()
        gen.sid, gen.speed, gen.num_steps = s.voice, s.speed, s.steps
        gen.extra = {"lang": pick_language(text, s.languages)}
        audio = self._tts.generate(text, gen)
        x = np.asarray(audio.samples, dtype=np.float32)
        return mix_tone(x, audio.sample_rate, s.carrier_hz, s.carrier_mix), audio.sample_rate
