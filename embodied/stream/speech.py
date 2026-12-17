"""20 ms, mono 16 kHz s16le. Audio and recognition hypotheses stay local."""

import asyncio
import json
import sys
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

MODEL = Path(".deps/live/vosk-model-small-cn-0.22")
CHUNK = 640


def intent(words, partial=False):
    text = "".join(words.split())
    if any(
        x in text
        for x in (
            "停",
            "别动",
            "等一下",
            "不要",
            "取消",
            "别放",
            "别去",
            "别往",
            "不要动",
            "别",
            "不",
        )
    ):
        return "stop"
    options = {
        "A": ("左边", "左侧", "左面"),
        "B": ("右边", "右侧", "右面"),
        "C": ("后面", "后边", "后方"),
        "return": ("原位", "原来", "放回去", "放回原"),
    }
    found = [k for k, variants in options.items() if any(x in text for x in variants)]
    if len(found) == 1 and (
        partial or any(x in text for x in ("放", "移", "送", "去", "拿到", "回原"))
    ):
        return found[0]
    return None


class Recognizer:
    def __init__(self, model):
        from vosk import KaldiRecognizer, Model, SetLogLevel

        SetLogLevel(-1)
        self.engine = KaldiRecognizer(Model(str(model)), 16000)

    def observe(self, data):
        if not data:
            return json.loads(self.engine.FinalResult())["text"], True
        if self.engine.AcceptWaveform(data):
            return json.loads(self.engine.Result())["text"], True
        return json.loads(self.engine.PartialResult())["partial"], False


async def chunks(source):
    if source == "pcm":
        reader = asyncio.StreamReader(limit=CHUNK * 10)
        await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
        )
        while True:
            try:
                yield await reader.readexactly(CHUNK)
            except asyncio.IncompleteReadError as end:
                if len(end.partial) % 2:
                    raise ValueError("truncated PCM sample")
                if end.partial:
                    yield end.partial
                return
    elif source == "mic":
        import sounddevice as sd

        with sd.RawInputStream(
            samplerate=16000, blocksize=320, channels=1, dtype="int16"
        ) as mic:
            while True:
                block, overflow = await asyncio.to_thread(mic.read, 320)
                if overflow:
                    raise RuntimeError("microphone overrun")
                yield bytes(block)
    else:
        with wave.open(str(source), "rb") as fp:
            if (fp.getnchannels(), fp.getsampwidth(), fp.getframerate()) != (
                1,
                2,
                16000,
            ):
                raise ValueError("expected 16k mono s16 WAV")
            due = time.monotonic()
            while data := fp.readframes(320):
                yield data
                due += 0.02
                await asyncio.sleep(max(0, due - time.monotonic()))


class EnergyGate:
    """Use recent trailing noise to avoid hearing one utterance twice."""

    def __init__(self, threshold, adaptive):
        self.minimum = self.current = threshold
        self.adaptive = adaptive
        self.levels = deque(maxlen=15)

    def observe(self, rms):
        self.levels.append(rms)
        return rms >= self.current

    def endpoint(self):
        if self.adaptive and len(self.levels) >= 5:
            self.current = max(self.minimum, 1.6 * float(np.median(self.levels)))


async def listen(session, source, decoder, threshold):
    if session.args.cue:
        await session.travel.wait()
    active = False
    prev = None
    gate = EnergyGate(threshold, not getattr(session.args, "fixed_threshold", True))
    stream = chunks(source)
    try:
        async for data in stream:
            rms = float(np.sqrt(np.mean(np.frombuffer(data, "<i2").astype(float) ** 2)))
            heard = gate.observe(rms)
            if heard:
                session.log("energy")
            if not active and heard:
                session.speech_start()
                active = True
            text, final = await asyncio.to_thread(decoder.observe, data)
            if text and not active:
                session.speech_start()
                active = True
            if not active:
                continue
            if final:
                gate.endpoint()
                session.speech_end(intent(text))
                active = False
                prev = None
            elif text and prev != text:
                prev = text
                session.partial(intent(text, True))
        if active:
            text, _ = await asyncio.to_thread(decoder.observe, b"")
            session.speech_end(intent(text))
        elif session.args.listen and not session.spoken:
            session.speech_end(None)
    finally:
        await stream.aclose()


async def keyboard(session):
    reader = asyncio.StreamReader(limit=256)
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer
    )
    try:
        print("A / B / C / return / stop", file=sys.stderr, flush=True)
        while not session.end.is_set():
            line = await reader.readline()
            if not line:
                session.redirect("stop", "keyboard")
                return
            target = line.decode().strip()
            if target in ("A", "B", "C", "return", "stop"):
                session.redirect(target, "keyboard")
    finally:
        transport.close()
