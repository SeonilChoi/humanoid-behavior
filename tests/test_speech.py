import os
from pathlib import Path

import numpy as np
import pytest

from humanoid_behavior.speech.player import SpeechQueue
from humanoid_behavior.speech.voice import Voice, load_settings, mix_tone, pick_language

CONFIG = Path(__file__).resolve().parents[1] / "config" / "speech.yaml"


def test_one_language_per_sentence():
    # Korean text is written as escapes: the code holds no Korean
    assert pick_language("\ubc30\ud130\ub9ac\uac00 \ubd80\uc871\ud569\ub2c8\ub2e4.") == "ko"
    assert pick_language("Battery is low.") == "en"
    assert pick_language("ARTI \uc785\ub2c8\ub2e4") == "ko"
    assert pick_language("hello", ("ko",)) == "ko"


def test_tone_keeps_length_and_level():
    sr = 16000
    t = np.arange(sr) / sr
    x = (0.3 * np.sin(2 * np.pi * 200 * t) * (t > 0.2)).astype(np.float32)
    for mix in (0.0, 0.5, 1.0):
        y = mix_tone(x, sr, 110, mix)
        assert len(y) == len(x) and np.isfinite(y).all() and np.max(np.abs(y)) == pytest.approx(0.89, abs=1e-3)
    assert not np.allclose(mix_tone(x, sr, 110, 0.5), mix_tone(x, sr, 110, 0.0))
    assert len(mix_tone(np.zeros(0, np.float32), sr, 110, 0.5)) == 0


class FakeVoice:
    def say(self, text):
        if text == "boom":
            raise RuntimeError("no")
        return np.zeros(160, np.float32), 16000


def test_queue_keeps_order_and_drops_bad_text(tmp_path):
    log = []
    q = SpeechQueue(FakeVoice(), max_length=10, out_dir=tmp_path, log=log.append)
    assert q.put("one") and q.put("boom") and q.put("  two \n words ")
    assert not q.put("x" * 11) and not q.put("   ")
    q.close()
    assert q.said == ["one", "two words"]
    assert sorted(p.name for p in tmp_path.glob("*.wav")) == ["say_0001.wav", "say_0002.wav"]
    assert any(line.startswith("failed: RuntimeError") for line in log)


def test_config_loads():
    s = load_settings(CONFIG)
    assert s.voice == 7 and s.carrier_hz == 110 and s.carrier_mix == 0.5 and s.languages == ("ko", "en")


@pytest.mark.skipif(not os.environ.get("HUMANOID_SPEECH_MODEL"), reason="set HUMANOID_SPEECH_MODEL to the model folder")
def test_model_speaks_both_languages():
    s = load_settings(CONFIG)
    voice = Voice(type(s)(**{**s.__dict__, "model_dir": Path(os.environ["HUMANOID_SPEECH_MODEL"])}))
    for text in ("\uc548\ub155\ud558\uc138\uc694.", "Hello."):
        x, sr = voice.say(text)
        assert sr > 8000 and 0.2 < len(x) / sr < 10 and np.max(np.abs(x)) == pytest.approx(0.89, abs=1e-3)
