"""Durable per-worktree spending guard for DeepSeek V4.1 Flash (Beijing peak rates)."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

LIMIT = 200_000_000  # micro-yuan, integer arithmetic
# Full-context allowance, well above the 1M input and 393216 output model limits.
# This is a hold, not a charge. Unconfirmed requests retain their reservation.
HOLD = 1_200_000 * 2 + 450_000 * 8
DEFAULT = Path(__file__).resolve().parents[1] / ".state" / "requests.sqlite3"


class Budget:
    def __init__(self, path=DEFAULT, limit=LIMIT):
        self.path = Path(path)
        self.limit = min(limit, LIMIT)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY, started TEXT DEFAULT CURRENT_TIMESTAMP,
                model TEXT NOT NULL, stage TEXT NOT NULL, prompt INTEGER, completion INTEGER,
                amount INTEGER NOT NULL CHECK(amount >= 0))""")

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def reserve(self, model, stage):
        with self._transaction() as db:
            balance = db.execute(
                "SELECT coalesce(sum(amount),0) FROM requests"
            ).fetchone()[0]
            if balance + HOLD > self.limit:
                raise RuntimeError("Remaining CNY budget too small for another request")
            return db.execute(
                "INSERT INTO requests(model,stage,amount) VALUES(?,?,?)",
                (model, stage, HOLD),
            ).lastrowid

    def settle(self, ticket, usage):
        # No usage, transport error, or process death leaves the reservation intact.
        pin = usage.get("prompt_tokens")
        pout = usage.get("completion_tokens")
        if (
            type(pin) is not int
            or type(pout) is not int
            or pin <= 0
            or pout < 0
            or usage.get("total_tokens", pin + pout) != pin + pout
        ):
            raise RuntimeError(
                "Missing/inconsistent usage; budget reservation retained"
            )
        amount = pin * 2 + pout * 8
        with self._transaction() as db:
            updated = db.execute(
                """UPDATE requests SET prompt=?, completion=?, amount=?
                            WHERE id=? AND prompt IS NULL""",
                (pin, pout, amount, ticket),
            )
            if updated.rowcount != 1:
                raise RuntimeError("Duplicate or invalid request settlement")
        if amount > HOLD:
            raise RuntimeError("Unexpected token count; inspect model pricing")
        return amount

    def summary(self):
        with self._transaction() as db:
            count, prompt, output, settled, pending = (
                db.execute("""SELECT count(*),sum(prompt),
                sum(completion),sum(CASE WHEN prompt IS NOT NULL THEN amount ELSE 0 END),
                sum(CASE WHEN prompt IS NULL THEN amount ELSE 0 END) FROM requests""").fetchone()
            )
        return dict(
            requests=count,
            input_tokens=prompt or 0,
            output_tokens=output or 0,
            peak_cny=(settled or 0) / 1e6,
            held_cny=(pending or 0) / 1e6,
            cap_cny=self.limit / 1e6,
            available_cny=(self.limit - (settled or 0) - (pending or 0)) / 1e6,
        )


if __name__ == "__main__":
    import json

    print(json.dumps(Budget().summary(), indent=2))
