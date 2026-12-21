#!/usr/bin/env python3
"""Speech synthesis time and memory on this computer (the speaker program's voice, no sound played).

Loads the voice of config/speech.yaml the way humanoid-speech does and synthesises every sentence of a text file
several times. Per sentence it prints the synthesis time, the length of the sound and their ratio; at the end the
model load time and the peak memory of this process. Nothing is sent anywhere and the robot is not involved.

    .venv/bin/python tools/speech_bench.py [--model_dir DIR] [--threads 1,2,4] [--repeat 3] [--out FILE.json]
                                           [--loop SECONDS] [--wav_dir DIR]

- ratio = synthesis time / sound length. Under 1 the robot can speak without a growing delay.
- --threads takes a list: the whole run is repeated per thread count (each in a fresh process, so the peak memory is
  per setting).
- --loop SECONDS keeps synthesising for that long after the table: load for the controller timing test
  (humanoid-controller tools/loop_jitter).
- The first synthesis after loading is reported apart ("first"): it is what the first `say` after start-up costs.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def peak_memory_mb() -> float | None:
    """Peak resident memory of this process, or None where the system does not tell."""
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
    except ImportError:
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize / (1024 * 1024)
    except Exception:
        pass
    return None


def read_sentences(path: Path) -> list[str]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def summarize(rows: list[dict]) -> dict:
    """rows: one per sentence with synth_s (best of the repeats) and audio_s."""
    if not rows:
        return {"sentences": 0}
    ratios = sorted(r["synth_s"] / r["audio_s"] for r in rows if r["audio_s"] > 0)
    return {
        "sentences": len(rows),
        "synth_total_s": sum(r["synth_s"] for r in rows),
        "audio_total_s": sum(r["audio_s"] for r in rows),
        "ratio_overall": sum(r["synth_s"] for r in rows) / max(sum(r["audio_s"] for r in rows), 1e-9),
        "ratio_worst": ratios[-1] if ratios else None,
        "synth_longest_s": max(r["synth_s"] for r in rows),
    }


def show(text: str) -> str:
    return text if len(text) <= 28 else text[:27] + "~"


def say_line(line: str) -> None:
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "backslashreplace").decode(), flush=True)


def run_one(args: argparse.Namespace, threads: int) -> dict:
    from humanoid_behavior.speech.player import write_wav
    from humanoid_behavior.speech.voice import Voice, load_settings, pick_language

    settings = load_settings(args.config)
    if args.model_dir:
        settings = type(settings)(**{**settings.__dict__, "model_dir": Path(args.model_dir).resolve()})
    sentences = read_sentences(Path(args.sentences))
    wav_dir = Path(args.wav_dir).resolve() if args.wav_dir else None
    if wav_dir:
        wav_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    voice = Voice(settings, threads=threads)
    load_s = time.perf_counter() - t0
    memory_loaded = peak_memory_mb()

    t0 = time.perf_counter()
    voice.say(sentences[0])
    first_s = time.perf_counter() - t0

    say_line(f"\nthreads {threads}: model loaded in {load_s:.2f} s, first sentence {first_s:.2f} s")
    say_line(f"{'#':>2} {'lang':4} {'chars':>5} {'synth_s':>8} {'audio_s':>8} {'ratio':>6}  text")
    rows = []
    for i, text in enumerate(sentences):
        best, audio_s = None, 0.0
        for _ in range(args.repeat):
            t0 = time.perf_counter()
            samples, rate = voice.say(text)
            elapsed = time.perf_counter() - t0
            best = elapsed if best is None else min(best, elapsed)
            audio_s = len(samples) / rate
        if wav_dir:
            write_wav(wav_dir / f"bench_{threads}_{i:02d}.wav", samples, rate)
        row = {"text": text, "language": pick_language(text, settings.languages), "chars": len(text),
               "synth_s": best, "audio_s": audio_s}
        rows.append(row)
        ratio = best / audio_s if audio_s > 0 else float("nan")
        say_line(f"{i:>2} {row['language']:4} {len(text):>5} {best:>8.2f} {audio_s:>8.2f} {ratio:>6.2f}  {show(text)}")

    result = {"threads": threads, "load_s": load_s, "first_s": first_s, "memory_loaded_mb": memory_loaded,
              "memory_peak_mb": peak_memory_mb(), "steps": settings.steps, "voice": settings.voice,
              "summary": summarize(rows), "rows": rows}
    s = result["summary"]
    peak = result["memory_peak_mb"]
    say_line(f"threads {threads}: ratio overall {s['ratio_overall']:.2f}, worst {s['ratio_worst']:.2f}, "
             f"longest synthesis {s['synth_longest_s']:.2f} s, peak memory "
             f"{'unknown' if peak is None else f'{peak:.0f} MB'}")

    if args.loop > 0:
        say_line(f"threads {threads}: synthesising for {args.loop:.0f} s more (load for other tests)")
        end, i = time.perf_counter() + args.loop, 0
        while time.perf_counter() < end:
            voice.say(sentences[i % len(sentences)])
            i += 1
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(ROOT / "config" / "speech.yaml"))
    ap.add_argument("--model_dir", default=None, help="overrides model_dir of the config")
    ap.add_argument("--sentences", default=str(Path(__file__).with_name("speech_bench_sentences.txt")))
    ap.add_argument("--threads", default="4", help="thread counts to try, e.g. 1,2,4 (the speaker program uses 4)")
    ap.add_argument("--repeat", type=int, default=3, help="synthesise each sentence this often; the best time counts")
    ap.add_argument("--loop", type=float, default=0.0, help="keep synthesising this many seconds after the table")
    ap.add_argument("--wav_dir", default=None, help="keep the sounds here")
    ap.add_argument("--out", default=None, help="write the numbers here (json)")
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    threads = [int(t) for t in str(args.threads).split(",") if t.strip()]
    if not threads or min(threads) < 1 or args.repeat < 1:
        ap.error("--threads needs counts >= 1 and --repeat >= 1")

    if args.child:
        print("RESULT " + json.dumps(run_one(args, threads[0]), ensure_ascii=True), flush=True)
        return 0

    if len(threads) == 1:
        results = [run_one(args, threads[0])]
    else:
        # one fresh process per thread count, so that each has its own peak memory
        results = []
        for t in threads:
            # the last --threads wins in argparse, so ours goes after the user's arguments
            cmd = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:], "--child", "--threads", str(t)]
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                    env=env)
            for line in proc.stdout:
                if line.startswith("RESULT "):
                    results.append(json.loads(line[len("RESULT "):]))
                else:
                    say_line(line.rstrip("\n"))
            if proc.wait() != 0:
                return proc.returncode

    if args.out:
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        say_line(f"numbers: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
