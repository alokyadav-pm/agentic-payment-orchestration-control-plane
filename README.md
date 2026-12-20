# Agentic & Multi-Bank Payment Orchestration Control Plane

[![Agentic Payment Control Plane CI](https://github.com/alokyadav-pm/agentic-payment-orchestration-control-plane/actions/workflows/payment-ci.yml/badge.svg)](https://github.com/alokyadav-pm/agentic-payment-orchestration-control-plane/actions/workflows/payment-ci.yml)

**Live Interactive Control Plane (GitHub Pages):** [Launch Simulator ↗](https://alokyadav-pm.github.io/agentic-payment-orchestration-control-plane/)

## 1. The Unsolved 2026 Industry Problem: The Authorization-Time Context Gap
Network protocols like **Visa Intelligent Commerce (VIC)**, **Visa Trusted Agent Protocol (TAP)**, **Google AP2**, and **Mastercard Agent Pay** authenticate individual AI-agent payment instructions—while **multi-bank payment orchestrators** (inspired by Juspay/Hyperswitch) optimize acquirer routing and soft-decline cascading.

In production, however, **three failure modes still leak revenue and break compliance**:
1. **Cross-Agent Fleet Budget Race Conditions:** Multiple AI agents spend against one shared budget across card/bank rails while async reporting tables lag.
2. **Retry Double-Spends Under Acquirer Timeouts:** An agent signs a fresh TAP request on timeout and double-charges the customer.
3. **Uncontrolled Soft-Decline Retries & Unreconciled Settlement:** Static gateways fail on soft declines instead of cascading with a Visa Token Service (VTS) upgrade, or lack end-of-day `camt.053` bank-statement exception matching.

## 2. System Architecture
```mermaid
flowchart LR
    A["AI Agent Checkout (TAP HMAC + AP2 Mandate + Idempotency-Key)"] --> B["FastAPI Control Plane (OpenAPI 3.1)"]
    B --> C["ACID SQLite Ledger (RLock + BEGIN IMMEDIATE + Nonce Guard)"]
    C --> D["EU AI Act Art. 14 Gate (Tier-3 Human Approval >= 1,000)"]
    D --> E["Multi-Bank Smart Router (Local Acquiring + VTS Token Lift + Soft-Decline Cascade)"]
    E --> F["ISO 20022 pacs.002 Status + camt.053 EOD 3-Way Recon + SHA-256 Chain"]
```

## 3. What This Working FastAPI Application Proves (14/14 CI-Verified Tests)
- **True Multi-Threaded Concurrency Guard (`test_11`):** Fires 8 simultaneous €300 agent charges against a €1,800 fleet cap via `ThreadPoolExecutor`—proving **exactly 6 authorize (`200`), 2 block (`402`), and 0% budget overspend**.
- **Strict Idempotency (`Idempotency-Key`):** Duplicate timeout retries return the cached authorization and charge the fleet budget **once**.
- **TAP Signature, Tampering & Replay Defense:** Forged or prompt-tampered amounts return `401`; replayed single-use nonces return `409`.
- **Juspay-Style Multi-Bank Routing + Visa VTS Soft-Decline Cascading:** Automatically upgrades `RAW_PAN -> VTS_NETWORK_TOKEN` and fails over to a secondary acquirer on soft declines (`DO_NOT_HONOR`, `NETWORK_TOKEN_REQUIRED`), while halting retries and releasing budget on hard declines (`INSUFFICIENT_FUNDS`).
- **ISO 20022 `pacs.002` + `camt.053` 3-Way Reconciliation (`test_10`, `test_12`, `test_13`):** Emits real-time `pacs.002.001.14` payment status reports and reconciles end-of-day `camt.053.001.11` bank statements to flag missing settlements, amount drift, and unmatched bank debits.
- **EU AI Act Art. 12 & 14 Governance:** Enforces mandatory `human_approval_id` on Tier-3 amounts (`>= 1,000.00`) and chains every ledger entry via SHA-256.

## 4. Product, Architecture & Security Artifacts
- [`docs/PRD.md`](docs/PRD.md) — Executive PRD, cited benchmarks vs. illustrative simulation assumptions, ISO 20022 lifecycle, and clean-room scope.
- [`docs/ADR-001-acid-routing-and-tap.md`](docs/ADR-001-acid-routing-and-tap.md) — Why ACID reservations and deterministic routing beat async tables and LLM-in-the-money-path designs.
- [`docs/THREAT_MODEL.md`](docs/THREAT_MODEL.md) — STRIDE security threat model mapped 1-to-1 to automated CI tests and known production limitations.

## 5. Quick Example (API Request & Response)
```bash
curl -X POST http://127.0.0.1:8000/v1/payments/authorize \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: idem-demo-01" \
  -d '{"fleet_id":"FLEET-CORP-EU-01","agent_id":"agent-flight-01","mandate_id":"AP2-MND-1001","tap_nonce":"nonce-001","tap_signature":"<hmac-sha256>","amount_minor":42000,"currency":"EUR","corridor":"EU","token_type":"VTS_NETWORK_TOKEN"}'
```

## 6. Run Locally or via Docker
```bash
pip install -r requirements.txt
python -m pytest -v tests/test_control_plane.py
uvicorn app.main:app --reload
# Interactive OpenAPI 3.1 Swagger UI -> http://127.0.0.1:8000/docs
```

*Disclaimer: 100% synthetic personal financial-infrastructure reference lab built on personal hardware outside working hours. Models Visa TAP/VTS and Juspay-inspired orchestration concepts without live certified gateway credentials or real cardholder data (PCI-safe), and does not represent any current or former employer.*
