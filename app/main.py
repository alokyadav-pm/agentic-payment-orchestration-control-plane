"""FastAPI Agentic & Multi-Bank Payment Orchestration Control Plane (OpenAPI 3.1)."""
import hashlib, hmac, json, uuid
from typing import Optional
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from app.ledger import PaymentLedger
from app.router import route_and_execute
from app.iso20022 import build_pacs002_status_report, run_three_way_reconciliation, reconcile_camt053_statement

TAP_SHARED_SECRET = "synthetic-tap-demo-secret-key-2026"
TIER3_HUMAN_APPROVAL_THRESHOLD_MINOR = 100000  # 1,000.00 major units

def sign_tap_request(agent_id: str, mandate_id: str, nonce: str, amount_minor: int) -> str:
    msg = f"{agent_id}:{mandate_id}:{nonce}:{amount_minor}".encode("utf-8")
    return hmac.new(TAP_SHARED_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()

class PaymentRequest(BaseModel):
    fleet_id: str = Field(..., examples=["FLEET-CORP-EU-01"])
    agent_id: str = Field(..., examples=["agent-flight-booker-01"])
    mandate_id: str = Field(..., examples=["AP2-MND-99102"])
    tap_nonce: str = Field(..., examples=["nonce-unique-001"])
    tap_signature: str = Field(..., description="HMAC-SHA256 Trusted Agent Protocol signature")
    amount_minor: int = Field(..., gt=0, examples=[42000])
    currency: str = Field(default="EUR", pattern="^(EUR|INR|USD)$")
    corridor: str = Field(default="EU", pattern="^(EU|IN|US|CROSS_BORDER)$")
    token_type: str = Field(default="VTS_NETWORK_TOKEN", pattern="^(VTS_NETWORK_TOKEN|MDES_NETWORK_TOKEN|RAW_PAN)$")
    optimize_for: str = Field(default="AUTH_RATE", pattern="^(AUTH_RATE|COST)$")
    human_approval_id: Optional[str] = Field(default=None, description="Required for Tier-3 high-value payments >= 1000.00")
    simulated_fault: str = Field(default="NONE", description="Optional synthetic fault injection for CI testing")

class RefundRequest(BaseModel):
    amount_minor: int = Field(..., gt=0)

class Camt053Entry(BaseModel):
    end_to_end_id: str
    settled_amount_minor: int = Field(..., gt=0)
    currency: str = Field(default="EUR", pattern="^(EUR|INR|USD)$")
    bank_ref: str = Field(default="BNK-STMT-001")

class Camt053StatementRequest(BaseModel):
    statement_id: str = Field(..., examples=["CAMT053-2026-12-20-EOD"])
    entries: list[Camt053Entry]

def create_app(db_path: str = ":memory:") -> FastAPI:
    app = FastAPI(
        title="Agentic & Multi-Bank Payment Orchestration Control Plane",
        version="1.0.0",
        description="ACID Multi-Bank Orchestrator bridging Visa Intelligent Commerce (TAP/VTS), AP2 Mandates, Juspay-style Smart Routing, Soft-Decline Cascading & ISO 20022 (pacs.002 + camt.053) Reconciliation (100% synthetic).",
    )
    ledger = PaymentLedger(db_path)

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "1.0.0", "audit_chain_intact": ledger.verify_hash_chain()}

    @app.get("/v1/budgets/{fleet_id}")
    def get_budget(fleet_id: str):
        b = ledger.get_budget(fleet_id)
        if not b:
            raise HTTPException(status_code=404, detail="Fleet budget not found")
        return b

    @app.post("/v1/payments/authorize")
    def authorize_payment(req: PaymentRequest, idempotency_key: str = Header(..., alias="Idempotency-Key")):
        # 1. Strict Idempotency Check (prevents retry double-spend under timeouts)
        existing = ledger.get_by_idempotency(idempotency_key)
        if existing:
            return {
                "idempotent_replay": True,
                "payment": existing,
                "iso20022_pacs002": build_pacs002_status_report(existing),
            }

        # 2. Verify Trusted Agent Protocol (TAP) Cryptographic Signature
        expected_sig = sign_tap_request(req.agent_id, req.mandate_id, req.tap_nonce, req.amount_minor)
        if not hmac.compare_digest(req.tap_signature, expected_sig):
            raise HTTPException(status_code=401, detail="INVALID_TAP_SIGNATURE")

        # 3. EU AI Act Art. 14 / Tier-3 Irreversibility Human-Approval Gate
        if req.amount_minor >= TIER3_HUMAN_APPROVAL_THRESHOLD_MINOR and not req.human_approval_id:
            raise HTTPException(status_code=403, detail="TIER3_HUMAN_APPROVAL_REQUIRED")

        # 4. Atomic ACID Fleet Budget Reservation + Single-Use Nonce Replay Guard
        ok, reason = ledger.reserve_atomic(req.fleet_id, req.amount_minor, req.tap_nonce, req.agent_id)
        if not ok:
            status_code = 409 if "REPLAY" in reason else 402
            raise HTTPException(status_code=status_code, detail=reason)

        # 5. Juspay-Style Multi-Bank Smart Routing + Visa VTS Soft-Decline Cascading
        routed = route_and_execute(req.corridor, req.optimize_for, req.token_type, req.simulated_fault)
        if routed["status"] != "AUTHORIZED":
            ledger.release_reservation(req.fleet_id, req.amount_minor)

        pid = f"PAY-{uuid.uuid4().hex[:10].upper()}"
        e2e = f"E2E-{req.corridor}-{uuid.uuid4().hex[:8].upper()}"
        saved = ledger.record_payment({
            "payment_id": pid,
            "idempotency_key": idempotency_key,
            "fleet_id": req.fleet_id,
            "agent_id": req.agent_id,
            "mandate_id": req.mandate_id,
            "amount_minor": req.amount_minor,
            "currency": req.currency,
            "corridor": req.corridor,
            "status": routed["status"],
            "selected_acquirer": routed["selected_acquirer"],
            "token_type": routed["token_type"],
            "attempts": routed["attempts"],
            "mdr_bps": routed["mdr_bps"],
            "iso_end_to_end_id": e2e,
            "human_approval_id": req.human_approval_id,
        })
        return {
            "idempotent_replay": False,
            "payment": saved,
            "iso20022_pacs002": build_pacs002_status_report(saved),
        }

    @app.post("/v1/payments/{payment_id}/refund")
    def refund_payment(payment_id: str, req: RefundRequest):
        pay = ledger.get_payment(payment_id)
        if not pay:
            raise HTTPException(status_code=404, detail="Payment not found")
        if pay["status"] != "AUTHORIZED":
            raise HTTPException(status_code=400, detail="Only AUTHORIZED payments can be refunded")
        if req.amount_minor > pay["amount_minor"]:
            raise HTTPException(status_code=400, detail="Refund exceeds original payment amount")
        ledger.release_reservation(pay["fleet_id"], req.amount_minor)
        return ledger.record_refund(f"RFD-{uuid.uuid4().hex[:8].upper()}", payment_id, req.amount_minor)

    @app.get("/v1/reconciliation/iso20022")
    def reconciliation():
        return run_three_way_reconciliation(ledger.list_payments(), ledger.verify_hash_chain())

    @app.post("/v1/reconciliation/camt053")
    def reconcile_camt053(req: Camt053StatementRequest):
        entries = [e.model_dump() for e in req.entries]
        report = reconcile_camt053_statement(ledger.list_payments(), entries, ledger.verify_hash_chain())
        report["statement_id"] = req.statement_id
        return report

    return app

app = create_app()
