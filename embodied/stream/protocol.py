"""Validated incremental robot commands. No partial JSON reaches the gripper."""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    verb: str
    pad: str | None = None
    seq: int | None = None


def unique_fields(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON field")
    return obj


class Decoder:
    """One JSON object per line. Accept a final unterminated record on EOF."""

    def __init__(self):
        self.buf = ""
        self.count = 0

    def _line(self, line):
        if len(line) > 192 or self.count >= 2:
            raise ValueError("plan too large")
        obj = json.loads(line, object_pairs_hook=unique_fields)
        if not isinstance(obj, dict):
            raise ValueError("object required")  # noqa: TRY004 - invalid wire data
        self.count += 1
        verb = obj.get("verb")
        if verb in ("pick", "ask") and len(obj) == 1:
            return Command(verb)
        if (
            verb == "place"
            and set(obj) == {"verb", "pad"}
            and obj["pad"] in ("A", "B", "C")
        ):
            return Command(verb, pad=obj["pad"])
        if (
            verb == "recall"
            and set(obj) == {"verb", "seq"}
            and type(obj["seq"]) is int
            and obj["seq"] > 0
        ):
            return Command(verb, seq=obj["seq"])
        raise ValueError("out-of-schema command")

    def feed(self, chunk):
        self.buf += chunk
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                yield self._line(line)
        if len(self.buf) > 192:
            raise ValueError("oversize command")

    def close(self):
        if self.buf.strip():
            yield self._line(self.buf)
        self.buf = ""
        if not self.count:
            raise ValueError("empty response")


class Schedule:
    """All actuation passes this gate, also when a response arrives late."""

    def __init__(self, target, held, candidates=()):
        self.target = target
        self.held = held
        self.candidates = candidates
        self.finished = False

    def accept(self, cmd):
        if self.finished:
            raise ValueError("extra command after terminal verb")
        if cmd.verb == "pick" and not self.held and self.target in ("A", "B", "C"):
            self.held = True
            return
        if cmd.verb == "ask":
            self.finished = True
            return
        if cmd.verb == "place" and self.held and self.target == cmd.pad:
            self.finished = True
            return
        if (
            cmd.verb == "recall"
            and self.target == "return"
            and cmd.seq in self.candidates
        ):
            self.finished = True
            return
        raise ValueError("command contradicts current goal or evidence")
