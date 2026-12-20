# PRD: Agentic & Multi-Bank Payment Orchestration Control Plane (v1.0.0)

## 1. Executive Summary & The Unsolved Industry Gap
In 2026, network protocols such as **Visa Intelligent Commerce (VIC)**, **Visa Trusted Agent Protocol (TAP)**, **Google AP2**, and **Mastercard Agent Pay** authenticate individual AI-agent payment requests, while **multi-bank payment orchestrators** (inspired by Juspay/Hyperswitch) optimize acquirer routing and soft-decline cascading.

Yet a critical **Authorization-Time Context Gap** remains unsolved in production:
1. **Cross-Agent Fleet Budget Races:** Multiple autonomous agents (travel, procurement, cloud ops) spend against one shared budget across card and bank rails; eventually-consistent reporting tables allow overspend before settlement.
2. **Timeout Retry Double-Spends:** When an acquirer times out, an agent signs a fresh TAP request and retries—creating duplicate charges even though every cryptographic signature is valid.
3. **Blind Soft-Decline Retries & Unreconciled Settlement:** Static gateways fail on soft declines (`DO_NOT_HONOR`, `NETWORK_TOKEN_REQUIRED`) instead of cascading to a secondary acquirer with a Visa Token Service (VTS) upgrade, and lack structured end-of-day `camt.053` exception matching.

## 2. Simulated vs. Certified Production Scope (Transparency Note)
- **What this repository implements:** A working, CI-verified FastAPI + ACID SQLite reference implementation modeling Visa TAP/VTS concepts, Juspay-style multi-bank routing, EU AI Act Art. 14 gates, and ISO 20022 (`pacs.002` + `camt.053`) messaging.
- **What it is NOT:** A certified live Visa, Mastercard, or Juspay production gateway integration. All acquirer responses, tokens, and bank statements are 100% synthetic and PCI-safe (zero real PANs or cardholder data).

## 3. Product Goals, Benchmarks & Simulation Assumptions
| Metric | Baseline | Target | Provenance & Evidence Status |
| --- | --- | --- | --- |
| Authorization Rate | 88.5% | >= 95.5% | **Illustrative simulation assumption** modeling local acquiring (+~5% lift) + network token + cascading recovery. |
| Soft-Decline Recovery Lift | 0% | ~14.8% | **Published industry benchmark** (Solidgate 2026 Payment Optimization Guide: average 14.8% acceptance lift from payment cascading; PYMNTS estimates ~9% subscription revenue lost to failed payments). |
| Fleet Budget Overspend / Double-Spend | Non-zero under concurrent retries | **0.0%** | **Verified in CI** (`test_02`, `test_05`, `test_11` 8-thread concurrency stress test). |
| Tier-3 Unapproved Agentic Writes | Unbounded | **0.0%** | **Verified in CI** (`test_08`: mandatory `human_approval_id` for amounts >= 1,000.00). |
| 3-Way Settlement Reconciliation | Manual T+2 investigation | **100% exception detection** | **Verified in CI** (`test_10`, `test_12`, `test_13`: `pacs.002` intraday status + `camt.053` EOD matching). |

## 4. ISO 20022 Lifecycle & Reconciliation Mapping
1. **Initiation / Clearing (`pain.001` / `pacs.008`):** Modeled by `/v1/payments/authorize` assigning a unique `iso_end_to_end_id`.
2. **Intraday Status Report (`pacs.002.001.14`):** Returned immediately on every authorization (`ACCP` or `RJCT`). *Note: `pacs.002` is a real-time status leg, not final bank settlement.*
3. **End-of-Day Bank Statement (`camt.053.001.11`):** Ingested via `POST /v1/reconciliation/camt053` to match ledger authorizations against settled bank debits and isolate `MISSING_FROM_CAMT053`, `SETTLEMENT_AMOUNT_DRIFT`, and `UNMATCHED_BANK_DEBIT` exceptions.

## 5. Tier-3 Human-in-the-Loop Approval Flow (EU AI Act Art. 14)
When an AI agent initiates an irreversible payment `>= 1,000.00` major units without a signed `human_approval_id`, the control plane returns `403 TIER3_HUMAN_APPROVAL_REQUIRED` **before** reserving funds or calling any acquirer. Only after an authorized human approver (e.g., CFO/Finance controller) issues a traceable approval ID does the agent re-submit and commit to the SHA-256 hash-chained ledger.

## 6. Explicit Clean-Room Non-Goals
- Never stores real PANs, CVVs, or live PCI-DSS cardholder data.
- Never delegates financial math, idempotency, or budget enforcement to an LLM (100% deterministic control plane).
