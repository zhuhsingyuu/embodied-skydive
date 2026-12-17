"""Exercise the real socket, lock, process restart and abnormal exit without EGL."""

import signal
import subprocess
import tempfile
import time
from pathlib import Path

from embodied.resident.memory import Memory
from scripts.resident_check import command


def test_lifecycle():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        path = home / "agent.sock"
        cli = ["./run.sh", "resident", "--home", tmp, "serve"]
        db = Memory(home)
        first = db.begin("left", "left", "verified", None)
        db.finish(first, {"status": "verified"}, b"evidence")
        db.close()

        def start():
            proc = subprocess.Popen(cli, stdin=subprocess.DEVNULL)
            for _ in range(200):
                if proc.poll() is not None:
                    raise AssertionError("startup failure")
                if path.is_socket():
                    try:
                        if command(home, "status")["pid"] == proc.pid:
                            return proc
                    except ConnectionError:
                        pass
                time.sleep(0.025)
            proc.kill()
            proc.wait()
            raise AssertionError("service startup timeout")

        proc = start()
        try:
            assert path.stat().st_mode & 0o777 == 0o600
            assert command(home, "stop")["status"] == "idle"
            assert (
                command(home, "run", action="repeat", tag="missing")["status"]
                == "no_reference"
            )
            assert command(home, "history")["history"][0]["id"] == first
            assert (
                subprocess.run(
                    cli, check=False, capture_output=True, timeout=10
                ).returncode
                != 0
            )
            assert command(home, "status")["pid"] == proc.pid
            proc.kill()
            proc.wait(timeout=10)
            assert path.is_socket()
            proc = start()
            assert command(home, "history")["history"][0]["tag"] == "verified"
            assert command(home, "forget", tag="verified")["rows"] == 1
            assert command(home, "history")["history"] == []
            proc.send_signal(signal.SIGTERM)
            assert proc.wait(timeout=10) == 0
            assert not path.exists()
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)


def test_unexpected_files_are_preserved(tmp_path):
    tmp_path.chmod(0o700)
    path = tmp_path / "agent.sock"
    path.write_text("keep")
    result = subprocess.run(
        ["./run.sh", "resident", "--home", str(tmp_path), "serve"],
        check=False,
        capture_output=True,
        timeout=10,
    )
    assert result.returncode != 0 and path.read_text() == "keep"
