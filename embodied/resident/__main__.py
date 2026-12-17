"""Local Unix socket control plane for a single simulated Panda."""

import argparse
import asyncio
import fcntl
import json
import os
import re
import signal
import stat
from pathlib import Path

from .memory import Memory
from .review import ACTIONS
from .runtime import Resident


def valid_tag(tag):
    return isinstance(tag, str) and re.fullmatch(r"[\w-]{1,48}", tag) is not None


async def dispatch(agent, request, closing):
    invalid = {"status": "invalid"}
    if not isinstance(request, dict):
        return invalid
    op = request.get("op")
    if closing.is_set():
        return {"status": "closing"}
    if op == "run":
        args = {k: v for k, v in request.items() if k != "op"}
        if (
            set(args)
            - {"action", "tag", "save", "seed", "fault", "challenge", "text", "preview"}
            or args.get("action") not in ACTIONS
        ):
            return invalid
        if any(k in args and not valid_tag(args[k]) for k in ("save", "tag")):
            return invalid
        if "tag" in args and args["action"] not in ("repeat", "opposite"):
            return invalid
        if type(args.get("fault", False)) is not bool:
            return invalid
        if args.get("challenge") not in (
            None,
            "cascade",
            "dropout",
            "blind",
            "repeat",
        ) or (args.get("challenge") and args.get("fault")):
            return invalid
        if type(args.get("preview", False)) is not bool:
            return invalid
        if args["action"] == "language":
            phrase = args.get("text")
            if (
                not isinstance(phrase, str)
                or not phrase.strip()
                or len(phrase) > 180
                or not phrase.isprintable()
            ):
                return invalid
        elif "text" in args or args.get("preview"):
            return invalid
        if args.get("preview") and any(
            args.get(k) is not None for k in ("seed", "save", "challenge")
        ):
            return invalid
        if args.get("preview") and args.get("fault"):
            return invalid
        seed = args.get("seed", 0)
        if type(seed) is not int or not 0 <= seed < 2**32:
            return invalid
        return await agent.run(**args)
    if op == "forget-id" and set(request) == {"op", "key"}:
        if type(request["key"]) is not int or not 0 < request["key"] < 2**63:
            return invalid
        if agent.busy:
            return {"status": "busy"}
        return {"status": "forgotten", "rows": agent.memory.forget_id(request["key"])}
    if op == "forget" and set(request) == {"op", "tag"} and valid_tag(request["tag"]):
        if agent.busy:
            return {"status": "busy"}
        return {"status": "forgotten", "rows": agent.memory.forget(request["tag"])}
    if len(request) != 1:
        return invalid
    if op == "status":
        return agent.status()
    if op == "history":
        return {"status": "ok", "history": agent.memory.history()}
    if op == "stop":
        return agent.stop()
    if op == "shutdown":
        closing.set()
        agent.stop()
        return {"status": "closing"}
    return invalid


async def serve(options, path):
    closing = asyncio.Event()
    clients = set()
    loop = asyncio.get_running_loop()
    memory = Memory(path.parent, options.keep)
    agent = Resident(options, memory)

    async def handle(reader, writer):
        clients.add(asyncio.current_task())
        try:
            try:
                data = await asyncio.wait_for(reader.readline(), 3)
                result = await dispatch(agent, json.loads(data), closing)
            except (TimeoutError, ValueError, RecursionError):
                result = {"status": "invalid"}
            writer.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()
            clients.discard(asyncio.current_task())

    try:
        server = await asyncio.start_unix_server(handle, path=path, limit=4096)
        os.chmod(path, 0o600)
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, closing.set)
        async with server:
            await closing.wait()
        agent.stop()
        if clients:
            await asyncio.gather(*list(clients), return_exceptions=True)
    finally:
        await agent.close()
        memory.close()
        if path.is_socket():
            path.unlink(missing_ok=True)


async def client(path, args):
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        request = {k: v for k, v in vars(args).items() if k != "home" and v is not None}
        writer.write(json.dumps(request).encode() + b"\n")
        await writer.drain()
        result = json.loads(await reader.readline())
        print(json.dumps(result, ensure_ascii=False))
        if args.op == "run" and result["status"] not in ("verified", "preview"):
            raise SystemExit(1)
    finally:
        writer.close()


def main():
    parser = argparse.ArgumentParser(prog="./run.sh resident", description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(".state/resident"))
    commands = parser.add_subparsers(dest="op", required=True)
    host = commands.add_parser("serve")
    host.add_argument("--backend", choices=("local", "bailian"), default="local")
    host.add_argument("--fast", action="store_true")
    host.add_argument("--diagnostics", action="store_true")
    host.add_argument("--keep", type=int, default=128)
    host.add_argument("--timeout", type=int, default=160)
    host.add_argument("--max-requests", type=int, default=10)
    host.add_argument(
        "--repairs",
        type=int,
        choices=(0, 1, 2),
        default=2,
        help="Maximum safe regrasp attempts per command",
    )
    run = commands.add_parser("run")
    run.add_argument(
        "--text", help="Instruction for language mode, sent to the cloud model"
    )
    run.add_argument(
        "--preview",
        action="store_true",
        help="Resolve language only, without moving or writing history",
    )
    run.add_argument(
        "--challenge",
        choices=("cascade", "dropout", "blind", "repeat"),
        help="Simulation fixture requiring serve --diagnostics",
    )
    commands.add_parser("forget-id").add_argument("key", type=int)
    run.add_argument("action", choices=ACTIONS)
    run.add_argument("--from", dest="tag")
    run.add_argument("--save")
    run.add_argument("--seed", type=int)
    run.add_argument("--misplace", dest="fault", action="store_true")
    commands.add_parser("forget").add_argument("tag")
    for name in ("status", "stop", "history", "shutdown"):
        commands.add_parser(name)
    args = parser.parse_args()
    path = args.home / "agent.sock"
    try:
        if args.op != "serve":
            asyncio.run(client(path, args))
            return
        if args.fast and args.backend != "local":
            parser.error("--fast requires local mode")
        if (
            not 1 <= args.keep <= 10000
            or not 1 <= args.timeout <= 600
            or not 1 <= args.max_requests <= 32
        ):
            parser.error("invalid retention, timeout or request limit")
        os.umask(0o077)
        args.home.mkdir(0o700, parents=True, exist_ok=True)
        info = args.home.lstat()
        if (
            info.st_uid != os.getuid()
            or not stat.S_ISDIR(info.st_mode)
            or info.st_mode & 0o077
        ):
            parser.error("choose a private state directory (mode 0700)")
        with (args.home / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if path.is_symlink() or (path.exists() and not path.is_socket()):
                parser.error("unexpected file at socket path")
            path.unlink(missing_ok=True)
            asyncio.run(serve(args, path))
    except OSError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
