# PRD: Agentic & Multi-Bank Payment Orchestration Control Plane

## 1. Executive Summary & The Unsolved Industry Gap
In 2026, **Visa Intelligent Commerce (VIC)**, **Visa Trusted Agent Protocol (TAP)**, **Google AP2**, and **Mastercard Agent Pay** authenticate individual AI-agent payment requests, while **multi-bank orchestrators** (inspired by Juspay/Hyperswitch) optimize acquirer routing and soft-decline cascading.

Yet a critical **Authorization-Time Context Gap** remains unsolved in production:
1. **Cross-Agent Fleet Budget Races:** Multiple autonomous agents (e.g., travel, procurement, SaaS ops) spend against one shared budget across card & bank rails; eventually-consistent reporting tables allow overspend before settlement.
2. **Timeout Retry Double-Spends:** When an acquirer times out, an agent signs a fresh TAP request and retries—creating duplicate charges even though every cryptographic signature is valid.
3. **Blind Soft-Decline Retries:** Static gateways fail on soft declines (`DO_NOT_HONOR`, `NETWORK_TOKEN_REQUIRED`) instead of cascading to a secondary acquirer with a Visa Token Service (VTS) upgrade—or wastefully retry hard declines (`INSUFFICIENT_FUNDS`).

## 2. Product Goals & Target KPIs
| KPI | Baseline (Single Acquirer) | Target (Control Plane) |
| --- | --- | --- |
| Authorization Rate | 88.5% | >= 95.5% (+700 bps via local acquiring + VTS + cascading) |
| Soft-Decline Recovery Rate | 0% | >= 14.8% recovered via automated acquirer failover |
| Fleet Budget Overspend / Double-Spend | Non-zero under concurrent retries | **0.0%** (enforced via ACID `BEGIN IMMEDIATE` ledger) |
| Tier-3 Unapproved Agentic Writes | Unbounded | **0.0%** (EU AI Act Art. 14 mandatory `human_approval_id`) |
| 3-Way Reconciliation Discrepancy | Manual T+2 investigation | **0 minor units** (ISO 20022 `pacs.002` + SHA-256 chain) |

## 3. Non-Goals (Explicit Clean-Room Scope)
- Never stores real PANs, CVVs, or live PCI-DSS cardholder data (100% synthetic sandbox payloads).
- Never delegates financial math, idempotency, or budget enforcement to an LLM (kept 100% deterministic).
