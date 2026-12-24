"""Offline, synthetic MT5-inspired execution model. No broker or network calls."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
import json
import sqlite3

D = Decimal


@dataclass(frozen=True)
class Contract:
    tick_size: Decimal = D("0.01")
    tick_value: Decimal = D("1")
    step: Decimal = D("0.01")
    minimum: Decimal = D("0.01")
    maximum: Decimal = D("10")


@dataclass(frozen=True)
class Account:
    name: str
    risk_budget: Decimal
    risk_used: Decimal
    positions: int
    max_positions: int
    frozen: bool = False


def size_order(account, side, entry, stop, requested, contract=Contract(), cap=None):
    """Example risk model: do not round up to a broker minimum."""
    if side not in ("BUY", "SELL"):
        raise ValueError("invalid side")
    values = [entry, stop, requested, account.risk_budget, account.risk_used,
              contract.tick_size, contract.tick_value, contract.step,
              contract.minimum, contract.maximum]
    if cap is not None:
        values.append(cap)
    if not all(v.is_finite() for v in values):
        raise ValueError("non-finite input")
    if min(entry, stop, requested, contract.tick_size, contract.tick_value,
           contract.step, contract.minimum, contract.maximum) <= 0:
        raise ValueError("non-positive input")
    if (account.risk_budget < 0 or account.risk_used < 0 or
            account.positions < 0 or account.max_positions < 0 or
            contract.maximum < contract.minimum or (cap is not None and cap <= 0)):
        raise ValueError("invalid limits")
    if (side == "BUY" and stop >= entry) or (side == "SELL" and stop <= entry):
        raise ValueError("stop on wrong side")
    if account.frozen:
        return {"status": "blocked", "reason": "account_frozen"}
    if account.positions >= account.max_positions:
        return {"status": "blocked", "reason": "position_limit"}
    budget = min(requested, account.risk_budget - account.risk_used)
    if budget <= 0:
        return {"status": "blocked", "reason": "risk_budget_exhausted"}
    loss_per_lot = abs(entry - stop) / contract.tick_size * contract.tick_value
    raw = min(budget / loss_per_lot, contract.maximum)
    if cap is not None:
        raw = min(raw, cap)
    volume = (raw / contract.step).to_integral_value(rounding=ROUND_FLOOR) * contract.step
    if volume < contract.minimum:
        return {"status": "blocked", "reason": "minimum_volume_exceeds_budget_or_cap"}
    return {"status": "eligible", "volume": str(volume),
            "approved_budget": str(budget), "estimated_loss": str(volume * loss_per_lot)}


class Journal:
    """Single-process SQLite illustration. Account name stands in for verified identity."""
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE instructions (
                id INTEGER PRIMARY KEY, account TEXT NOT NULL, intent TEXT NOT NULL,
                kind TEXT NOT NULL, payload TEXT NOT NULL, expires INTEGER NOT NULL,
                state TEXT NOT NULL DEFAULT 'queued', result TEXT,
                UNIQUE(account, intent)
            );
        """)

    def close(self):
        self.db.close()

    def enqueue(self, account, intent, kind, payload, expires):
        if kind not in ("order", "management"):
            raise ValueError("unknown kind")
        encoded = json.dumps(payload, sort_keys=True)
        with self.db:
            self.db.execute(
                "INSERT INTO instructions(account,intent,kind,payload,expires) "
                "VALUES(?,?,?,?,?) ON CONFLICT(account,intent) DO NOTHING",
                (account, intent, kind, encoded, expires))
            row = self.db.execute(
                "SELECT * FROM instructions WHERE account=? AND intent=?",
                (account, intent)).fetchone()
            if (row["kind"], row["payload"], row["expires"]) != (kind, encoded, expires):
                raise ValueError("intent reused with different content")
            return row["id"]

    def claim(self, account, kind, now):
        # Transactional claim in this local example; not a distributed-broker guarantee.
        with self.db:
            self.db.execute(
                "UPDATE instructions SET state='expired' WHERE account=? AND kind=? "
                "AND state='queued' AND expires<=?", (account, kind, now))
            row = self.db.execute(
                "SELECT id,payload FROM instructions WHERE account=? AND kind=? "
                "AND state='queued' ORDER BY id LIMIT 1", (account, kind)).fetchone()
            if row is None:
                return None
            updated = self.db.execute(
                "UPDATE instructions SET state='claimed' WHERE id=? AND state='queued'",
                (row["id"],))
            if updated.rowcount != 1:
                return None
            return {"id": row["id"], "payload": json.loads(row["payload"])}

    def report(self, account, instruction, state, evidence):
        encoded = json.dumps(evidence, sort_keys=True)
        with self.db:
            row = self.db.execute(
                "SELECT * FROM instructions WHERE account=? AND id=?",
                (account, instruction)).fetchone()
            if row is None:
                raise PermissionError("instruction not found for account")
            if row["kind"] == "order":
                transitions = {"claimed": {"pending", "filled", "rejected", "skipped"},
                               "pending": {"filled", "cancelled"}}
                if state in ("pending", "filled") and not evidence.get("ticket"):
                    raise ValueError("broker ticket required")
                if row["state"] == "pending" and state == "filled":
                    if json.loads(row["result"])["ticket"] != evidence.get("ticket"):
                        raise ValueError("fill evidence has different ticket")
            else:
                transitions = {"claimed": {"done", "failed"}}
            if row["state"] == state and row["result"] == encoded:
                return False
            if state not in transitions.get(row["state"], set()):
                raise ValueError("invalid state transition")
            self.db.execute("UPDATE instructions SET state=?,result=? WHERE id=?",
                            (state, encoded, instruction))
            return True

    def states(self):
        return [dict(r) for r in self.db.execute(
            "SELECT account,intent,kind,state FROM instructions ORDER BY id")]


def run_demo():
    accounts = [
        Account("DEMO-A", D("100"), D("20"), 1, 3),
        Account("DEMO-B", D("50"), D("0"), 3, 3),
        Account("DEMO-C", D("50"), D("0"), 0, 3),
    ]
    journal = Journal()
    results = []
    try:
        for account in accounts:
            decision = size_order(account, "BUY", D("2000"), D("1995"), D("100"))
            results.append({"account": account.name, **decision})
            if decision["status"] == "eligible":
                journal.enqueue(account.name, "example-01", "order",
                                {"symbol": "DEMO", "side": "BUY", **decision}, 60)

        a = journal.claim("DEMO-A", "order", 10)
        no_repeat = journal.claim("DEMO-A", "order", 11) is None
        journal.report("DEMO-A", a["id"], "filled", {"ticket": "DEMO-A-T1"})
        duplicate_ignored = not journal.report("DEMO-A", a["id"], "filled",
                                               {"ticket": "DEMO-A-T1"})
        c = journal.claim("DEMO-C", "order", 12)
        journal.report("DEMO-C", c["id"], "pending", {"ticket": "DEMO-C-T1"})
        pending_states = journal.states()
        journal.report("DEMO-C", c["id"], "filled", {"ticket": "DEMO-C-T1"})
        command = journal.enqueue("DEMO-A", "close-01", "management",
                                  {"action": "close", "ticket": "DEMO-A-T1"}, 90)
        journal.claim("DEMO-A", "management", 20)
        journal.report("DEMO-A", command, "done", {"simulated": True})
        return {"mode": "offline synthetic illustration", "decisions": results,
                "second_poll_empty": no_repeat, "duplicate_result_ignored": duplicate_ignored,
                "before_pending_fill": pending_states, "final_states": journal.states()}
    finally:
        journal.close()


if __name__ == "__main__":
    print(json.dumps(run_demo(), indent=2))
