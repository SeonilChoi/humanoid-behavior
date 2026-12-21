"""Sentences in, sound out: a queue and one worker, so a new sentence waits for the one being spoken."""

from __future__ import annotations

import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional, Protocol

import numpy as np
from scipy.io import wavfile


class Speaks(Protocol):
    def say(self, text: str) -> tuple[np.ndarray, int]: ...


def write_wav(path: Path, x: np.ndarray, sr: int) -> None:
    wavfile.write(str(path), sr, (np.clip(x, -1.0, 1.0) * 32767).astype(np.int16))


def say_line(line: str) -> None:
    """A console that cannot show the text (code page) must not stop the speaker."""
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "backslashreplace").decode(), flush=True)


def play_wav(path: Path) -> None:
    """Blocks until the sound ended. Windows: the system player. Linux: ALSA's aplay (default device)."""
    if sys.platform == "win32":
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME)
    else:
        subprocess.run(["aplay", "-q", str(path)], check=False)


class SpeechQueue:
    def __init__(self, voice: Speaks, max_length: int = 200, out_dir: Optional[Path] = None,
                 play: Callable[[Path], None] = play_wav, log: Callable[[str], None] = say_line):
        """out_dir: keep each sentence as a wav file there and do not play it (tests, machines with no speaker)."""
        self.voice, self.max_length, self.out_dir, self._play, self._log = voice, max_length, out_dir, play, log
        self.said: list[str] = []
        self._q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._worker = threading.Thread(target=self._run, name="speech", daemon=True)
        self._worker.start()

    def put(self, text: str) -> bool:
        text = " ".join(str(text).split())
        if not text or len(text) > self.max_length:
            self._log(f"dropped: {'empty' if not text else 'too long'}")
            return False
        self._q.put(text)
        return True

    def close(self, wait: float = 30.0) -> None:
        self._q.put(None)
        self._worker.join(wait)

    def _run(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="humanoid_speech_"))
        while (text := self._q.get()) is not None:
            try:
                t0 = time.perf_counter()
                x, sr = self.voice.say(text)
                dt = time.perf_counter() - t0
                n = len(self.said) + 1
                path = (self.out_dir or tmp) / (f"say_{n:04d}.wav" if self.out_dir else "say.wav")
                write_wav(path, x, sr)
                self._log(f"say #{n}: {len(x) / sr:.1f} s of sound, made in {dt:.2f} s: {text}")
                if not self.out_dir:
                    self._play(path)
                self.said.append(text)
            except Exception as e:  # one bad sentence must not stop the speaker
                self._log(f"failed: {type(e).__name__}: {e}")
