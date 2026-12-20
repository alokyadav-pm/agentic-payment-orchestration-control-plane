# Agentic & Multi-Bank Payment Orchestration Control Plane

<a href="https://github.com/alokyadav-pm/agentic-payment-orchestration-control-plane/actions/workflows/payment-ci.yml"><img src="https://github.com/alokyadav-pm/agentic-payment-orchestration-control-plane/actions/workflows/payment-ci.yml/badge.svg" alt="Agentic Payment Control Plane CI" /></a>

**Live Interactive Control Plane (GitHub Pages):** <a href="https://alokyadav-pm.github.io/agentic-payment-orchestration-control-plane/"><b>Launch Simulator ↗</b></a>

## 1. The Unsolved 2026 Industry Problem: The Authorization-Time Context Gap
Network protocols like **Visa Intelligent Commerce (VIC)**, **Visa Trusted Agent Protocol (TAP)**, **Google AP2**, and **Mastercard Agent Pay** authenticate individual AI-agent payment instructions—while **multi-bank payment orchestrators** (inspired by Juspay/Hyperswitch) optimize acquirer routing and soft-decline cascading.

In production, however, **three failure modes still leak revenue and break compliance**:
1. **Cross-Agent Fleet Budget Race Conditions:** Multiple AI agents spend against one shared budget across card/bank rails while async reporting tables lag.
2. **Retry Double-Spends Under Acquirer Timeouts:** An agent signs a fresh TAP request on timeout and double-charges the customer.
3. **Uncontrolled Soft-Decline Retries & Unaudited Tier-3 Writes:** Static gateways fail on soft declines instead of cascading with a Visa Token Service (VTS) upgrade, or let high-value agentic writes bypass human approval.

## 2. System Architecture
```mermaid
flowchart LR
    A["AI Agent / Merchant Checkout\n(TAP HMAC + AP2 Mandate + Idempotency-Key)"] --> B["FastAPI Control Plane\n(OpenAPI 3.1)"]
    B --> C["ACID SQLite Ledger\n(BEGIN IMMEDIATE Budget + Nonce Replay Guard)"]
    C --> D["EU AI Act Art. 14 Gate\n(Tier-3 Human Approval >= 1,000)"]
    D --> E["Multi-Bank Smart Router\n(Local Acquiring + VTS Token Lift + Soft-Decline Cascade)"]
    E --> F["ISO 20022 pacs.002 & SHA-256\n3-Way Reconciliation Ledger"]
```

## 3. What This Working FastAPI Application Proves (10/10 Integration Tests)
- **Strict Idempotency (`Idempotency-Key`):** Duplicate timeout retries return the cached authorization and charge the fleet budget **once**.
- **TAP Signature & Replay Defense:** Forged signatures return `401`; replayed single-use nonces return `409`.
- **ACID Fleet Budget Guard (`BEGIN IMMEDIATE`):** Concurrent multi-agent spend cannot breach the shared fleet cap (`402`).
- **Juspay-Style Multi-Bank Routing + Visa VTS Soft-Decline Cascading:** Automatically upgrades `RAW_PAN` → `VTS_NETWORK_TOKEN` and fails over to a secondary acquirer on soft declines (`DO_NOT_HONOR`, `NETWORK_TOKEN_REQUIRED`), while immediately halting retries and releasing budget on hard declines (`INSUFFICIENT_FUNDS`).
- **EU AI Act (Art. 12 & 14) + ISO 20022 `pacs.002.001.14`:** Enforces mandatory `human_approval_id` on Tier-3 amounts (`>= 1,000.00`) and chains every ledger entry via SHA-256 for zero-discrepancy 3-way reconciliation.

## 4. Product & Architecture Artifacts
- [`docs/PRD.md`](docs/PRD.md) — Executive PRD, target KPIs, and clean-room non-goals.
- [`docs/ADR-001-acid-routing-and-tap.md`](docs/ADR-001-acid-routing-and-tap.md) — Why ACID reservations and deterministic routing beat async tables and LLM-in-the-money-path designs.

## 5. Run Locally or via Docker
```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
uvicorn app.main:app --reload
# Interactive OpenAPI 3.1 Swagger UI -> http://127.0.0.1:8000/docs
```

---
*Disclaimer: 100% synthetic personal financial-infrastructure lab built on personal hardware outside working hours. Contains zero real cardholder data (PCI-safe) and does not represent any current or former employer.*
