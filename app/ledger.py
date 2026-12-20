"""ACID SQLite Ledger solving the Authorization-Time Context Gap for Agentic & Multi-Bank Payments.
Enforces:
- Thread-safe atomic fleet-budget reservations (RLock + BEGIN IMMEDIATE prevents cross-agent race conditions)
- Strict Idempotency-Key deduplication (prevents duplicate charges under acquirer timeouts)
- Single-use TAP / AP2 cryptographic nonce replay protection
- SHA-256 tamper-evident audit hash chain (EU AI Act Art. 12 & 14 compatible)
"""
import hashlib, json, sqlite3, threading
from datetime import datetime, timezone
from typing import Optional

class PaymentLedger:
    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        with self._lock:
            cur = self.conn.cursor()
            cur.executescript("""
                CREATE TABLE IF NOT EXISTS fleet_budgets (
                    fleet_id TEXT PRIMARY KEY,
                    currency TEXT NOT NULL,
                    limit_minor INTEGER NOT NULL,
                    committed_minor INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS nonces (
                    nonce TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS payments (
                    payment_id TEXT PRIMARY KEY,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    fleet_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    mandate_id TEXT NOT NULL,
                    amount_minor INTEGER NOT NULL,
                    currency TEXT NOT NULL,
                    corridor TEXT NOT NULL,
                    status TEXT NOT NULL,
                    selected_acquirer TEXT NOT NULL,
                    token_type TEXT NOT NULL,
                    attempts_json TEXT NOT NULL,
                    mdr_bps INTEGER NOT NULL,
                    iso_end_to_end_id TEXT NOT NULL,
                    human_approval_id TEXT,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS refunds (
                    refund_id TEXT PRIMARY KEY,
                    payment_id TEXT NOT NULL,
                    amount_minor INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)
            cur.execute(
                "INSERT OR IGNORE INTO fleet_budgets (fleet_id, currency, limit_minor, committed_minor) VALUES (?, ?, ?, ?)",
                ("FLEET-CORP-EU-01", "EUR", 180000, 0),  # EUR 1,800.00
            )
            cur.execute(
                "INSERT OR IGNORE INTO fleet_budgets (fleet_id, currency, limit_minor, committed_minor) VALUES (?, ?, ?, ?)",
                ("FLEET-CORP-IN-01", "INR", 50000000, 0),  # INR 500,000.00
            )

    def get_budget(self, fleet_id: str) -> Optional[dict]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM fleet_budgets WHERE fleet_id = ?", (fleet_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["remaining_minor"] = d["limit_minor"] - d["committed_minor"]
            return d

    def get_by_idempotency(self, idempotency_key: str) -> Optional[dict]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM payments WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
            return dict(row) if row else None

    def get_payment(self, payment_id: str) -> Optional[dict]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM payments WHERE payment_id = ?", (payment_id,)).fetchone()
            return dict(row) if row else None

    def _last_hash(self) -> str:
        row = self.conn.execute("SELECT entry_hash FROM payments ORDER BY rowid DESC LIMIT 1").fetchone()
        return row["entry_hash"] if row else "GENESIS"

    @staticmethod
    def compute_entry_hash(payload: dict) -> str:
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    def reserve_atomic(self, fleet_id: str, amount_minor: int, nonce: str, agent_id: str) -> tuple[bool, str]:
        """Atomically checks single-use TAP nonce AND reserves fleet budget inside RLock + BEGIN IMMEDIATE."""
        with self._lock:
            cur = self.conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE")
                if cur.execute("SELECT 1 FROM nonces WHERE nonce = ?", (nonce,)).fetchone():
                    cur.execute("ROLLBACK")
                    return False, "TAP_NONCE_REPLAY_DETECTED"

                budget = cur.execute("SELECT limit_minor, committed_minor FROM fleet_budgets WHERE fleet_id = ?", (fleet_id,)).fetchone()
                if not budget:
                    cur.execute("ROLLBACK")
                    return False, "FLEET_BUDGET_NOT_FOUND"

                if budget["committed_minor"] + amount_minor > budget["limit_minor"]:
                    cur.execute("ROLLBACK")
                    return False, "FLEET_BUDGET_EXCEEDED"

                now = datetime.now(timezone.utc).isoformat()
                cur.execute("INSERT INTO nonces (nonce, agent_id, created_at) VALUES (?, ?, ?)", (nonce, agent_id, now))
                cur.execute("UPDATE fleet_budgets SET committed_minor = committed_minor + ? WHERE fleet_id = ?", (amount_minor, fleet_id))
                cur.execute("COMMIT")
                return True, "RESERVED"
            except Exception as exc:
                try:
                    cur.execute("ROLLBACK")
                except Exception:
                    pass
                return False, f"LEDGER_ERROR:{exc}"

    def release_reservation(self, fleet_id: str, amount_minor: int):
        with self._lock:
            cur = self.conn.cursor()
            cur.execute("BEGIN IMMEDIATE")
            cur.execute("UPDATE fleet_budgets SET committed_minor = MAX(0, committed_minor - ?) WHERE fleet_id = ?", (amount_minor, fleet_id))
            cur.execute("COMMIT")

    def record_payment(self, record: dict) -> dict:
        with self._lock:
            prev_hash = self._last_hash()
            now = datetime.now(timezone.utc).isoformat()
            hash_body = {
                "payment_id": record["payment_id"],
                "idempotency_key": record["idempotency_key"],
                "fleet_id": record["fleet_id"],
                "agent_id": record["agent_id"],
                "amount_minor": record["amount_minor"],
                "status": record["status"],
                "selected_acquirer": record["selected_acquirer"],
                "iso_end_to_end_id": record["iso_end_to_end_id"],
                "prev_hash": prev_hash,
            }
            entry_hash = self.compute_entry_hash(hash_body)
            self.conn.execute("""
                INSERT INTO payments (
                    payment_id, idempotency_key, fleet_id, agent_id, mandate_id,
                    amount_minor, currency, corridor, status, selected_acquirer,
                    token_type, attempts_json, mdr_bps, iso_end_to_end_id,
                    human_approval_id, prev_hash, entry_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record["payment_id"], record["idempotency_key"], record["fleet_id"],
                record["agent_id"], record["mandate_id"], record["amount_minor"],
                record["currency"], record["corridor"], record["status"],
                record["selected_acquirer"], record["token_type"],
                json.dumps(record["attempts"]), record["mdr_bps"],
                record["iso_end_to_end_id"], record.get("human_approval_id"),
                prev_hash, entry_hash, now
            ))
            return self.get_payment(record["payment_id"])

    def record_refund(self, refund_id: str, payment_id: str, amount_minor: int) -> dict:
        with self._lock:
            now = datetime.now(timezone.utc).isoformat()
            self.conn.execute(
                "INSERT INTO refunds (refund_id, payment_id, amount_minor, status, created_at) VALUES (?, ?, ?, ?, ?)",
                (refund_id, payment_id, amount_minor, "REFUNDED", now),
            )
            return {"refund_id": refund_id, "payment_id": payment_id, "amount_minor": amount_minor, "status": "REFUNDED", "created_at": now}

    def list_payments(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM payments ORDER BY rowid ASC").fetchall()
            return [dict(r) for r in rows]

    def verify_hash_chain(self) -> bool:
        with self._lock:
            rows = self.list_payments()
            expected_prev = "GENESIS"
            for r in rows:
                if r["prev_hash"] != expected_prev:
                    return False
                body = {
                    "payment_id": r["payment_id"],
                    "idempotency_key": r["idempotency_key"],
                    "fleet_id": r["fleet_id"],
                    "agent_id": r["agent_id"],
                    "amount_minor": r["amount_minor"],
                    "status": r["status"],
                    "selected_acquirer": r["selected_acquirer"],
                    "iso_end_to_end_id": r["iso_end_to_end_id"],
                    "prev_hash": r["prev_hash"],
                }
                if r["entry_hash"] != self.compute_entry_hash(body):
                    return False
                expected_prev = r["entry_hash"]
            return True
