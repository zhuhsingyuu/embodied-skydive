"""Optional, local-only Mandarin synthesis for the WAV interruption trials (Python 3.12)."""

import argparse
import audioop
import hashlib
import subprocess
import tarfile
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice

ROOT = Path(".deps/live")
PACK = "vits-piper-zh_CN-huayan-medium"
URL = (
    f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{PACK}.tar.bz2"
)
HASH = "dbdfec42b91d9cee31cce9ff4b3e9c305eb6fbf60546d071f7e46273554cce6b"
PHRASES = {
    "stop": "请马上停止。",
    "left": "把红色积木放到左边。",
    "right": "把积木放到右边。",
    "back": "请放回原来的位置。",
    "long": "请把红色积木放到右边的那个位置谢谢你。",
}


EXTRA = {
    "left": "请把方块放在左边。",
    "right": "请把红色方块放到右侧。",
    "back": "请把手里的积木放回原位。",
    "stop": "等一下，别动。",
    "long": "麻烦你把这块积木放到右边去，谢谢。",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extra", action="store_true")
    args = parser.parse_args()
    dest = ROOT / ("extra" if args.extra else "fixtures")
    dest.mkdir(exist_ok=True, parents=True)
    archive = ROOT / "voice.tar.bz2"
    if not archive.exists():
        subprocess.run(
            ["curl", "-fL", "--retry", "2", URL, "-o", str(archive)], check=True
        )
    with archive.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != HASH:
            raise ValueError("voice pack checksum mismatch")
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    tts = PiperVoice.load(str(dest / PACK / "zh_CN-huayan-medium.onnx"))
    for name, phrase in (EXTRA if args.extra else PHRASES).items():
        audio = next(tts.synthesize(phrase))
        pcm = (
            (np.asarray(audio.audio_float_array).clip(-1, 1) * 31000)
            .astype("<i2")
            .tobytes()
        )
        raw = audioop.ratecv(pcm, 2, 1, audio.sample_rate, 16000, None)[0]
        with wave.open(str(dest / f"{name}.wav"), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes(raw + b"\0" * 32000)


if __name__ == "__main__":
    main()
