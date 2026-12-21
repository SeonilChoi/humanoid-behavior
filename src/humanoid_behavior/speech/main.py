"""humanoid-speech: the robot's speaker program.

Subscribes to humanoid/speech on the robot's link and says each sentence. It runs where the speaker is: next to
the simulated robot on the simulation PC, on the on-board computer of a real robot. It never moves the robot.
"""

from __future__ import annotations

import argparse
import json
import signal
import threading
from pathlib import Path

import zenoh

from humanoid_interfaces import ros2
from humanoid_interfaces.version import is_compatible

from .player import SpeechQueue
from .voice import Voice, load_settings

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config" / "speech.yaml"


def zenoh_config(connect: str) -> zenoh.Config:
    """Client of the robot's link on one explicit endpoint; no multicast scouting onto the LAN."""
    cfg = {"mode": "client", "scouting": {"multicast": {"enabled": False}}, "connect": {"endpoints": [connect]}}
    return zenoh.Config.from_json5(json.dumps(cfg))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--connect", default="tcp/127.0.0.1:7447", help="the robot's link (simulated robot or Zenoh bridge)")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--model_dir", default=None, help="overrides model_dir of the config")
    ap.add_argument("--wav_dir", default=None, help="write wav files here instead of playing")
    ap.add_argument("--test", default=None, metavar="TEXT", help="say this once and exit (no link needed)")
    args = ap.parse_args()

    settings = load_settings(args.config)
    if args.model_dir:
        settings = type(settings)(**{**settings.__dict__, "model_dir": Path(args.model_dir).resolve()})
    out_dir = Path(args.wav_dir).resolve() if args.wav_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    speaker = SpeechQueue(Voice(settings), settings.max_length, out_dir)

    if args.test is not None:
        speaker.put(args.test)
        speaker.close()
        return

    last_seq = [-1]

    def on_speech(sample: zenoh.Sample) -> None:
        try:
            m = ros2.Speech.deserialize(sample.payload.to_bytes())
        except Exception:
            return
        if not is_compatible(m.major) or m.seq == last_seq[0]:
            return
        last_seq[0] = m.seq
        speaker.put(m.text)

    session = zenoh.open(zenoh_config(args.connect))
    sub = session.declare_subscriber(ros2.KEY_SPEECH, on_speech)
    print(f"speaker ready on {args.connect} (voice {settings.voice}, {settings.carrier_hz:g} Hz tone)", flush=True)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    while not stop.wait(0.5):
        pass
    sub.undeclare()
    session.close()
    speaker.close(5.0)


if __name__ == "__main__":
    main()
