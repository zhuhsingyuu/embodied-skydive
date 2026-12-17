"""Repeat five synthesized commands in quiet and seeded white noise during transfer."""

import argparse
import hashlib
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

COMMANDS = {
    "left": "left",
    "right": "right",
    "long": "right",
    "back": "return",
    "stop": "stopped",
}


def augment(wav, output, db, seed):
    with wave.open(str(wav), "rb") as f:
        if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
            raise ValueError("expected mono 16-bit 16 kHz")
        sig = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
    if db is not None:
        rms = np.sqrt(np.mean(sig[:-16000] ** 2))
        noise = np.random.default_rng(seed).normal(size=len(sig))
        sig += rms * 10 ** (-db / 20) * noise
    with wave.open(str(output), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes(sig.clip(-32768, 32767).astype("<i2").tobytes())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--fixtures", type=Path, default=Path(".deps/live/fixtures"))
    p.add_argument("--lane", type=int, choices=range(5))
    p.add_argument("--fixed-threshold", action="store_true")
    p.add_argument("--noise-seed", type=int, default=1700)
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    for i, (name, expect) in enumerate(COMMANDS.items()):
        if a.lane is not None and i != a.lane:
            continue
        for db in (None, 20, 5):
            key = f"{name}-{db or 'clean'}"
            wav = a.out / (key + ".wav")
            target = wav.with_suffix(".json")
            if target.exists() or wav.exists():
                raise FileExistsError(key)
            augment(a.fixtures / (name + ".wav"), wav, db, a.noise_seed + i)
            cmd = [
                "./run.sh",
                "panda",
                "--seed",
                "604",
                "--wav",
                str(wav),
                "--cue",
                "--expect",
                expect,
                "--out",
                str(target),
            ]
            if a.fixed_threshold:
                cmd.append("--fixed-threshold")
            run = subprocess.run(cmd, stdout=subprocess.DEVNULL, check=False)
            if run.returncode not in (0, 1):
                raise RuntimeError(key)
            data = json.loads(target.read_text())
            data["input_sha256"] = hashlib.sha256(wav.read_bytes()).hexdigest()
            target.write_text(json.dumps(data))
            print(key, data["result"]["status"], data["result"]["passed"], flush=True)


if __name__ == "__main__":
    main()
