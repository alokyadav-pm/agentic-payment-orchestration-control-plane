# Product Case Study: Agentic & Multi-Bank Payment Orchestration Control Plane (v1.0.0)

## 1. Business Problem & Market Context
In 2026, two major payment waves collided without a shared control plane:
- **Agentic Commerce Protocols** (Visa Intelligent Commerce / TAP, Google AP2, OpenAI/Stripe ACP, Mastercard Agent Pay) authenticate single AI-agent requests, but leave **cross-agent fleet budget races** and **timeout retry double-spends** exposed when analytics tables lag.
- **Multi-Bank Orchestration** (Juspay / Hyperswitch) mitigates ~65–70% baseline authorization rates in emerging corridors and drives an average **14.8% acceptance lift** via payment cascading (Solidgate 2026), while failed payments cost subscription businesses ~9% of annual revenue (PYMNTS)—yet traditional routers lack agentic mandate enforcement and EU AI Act Art. 14 irreversibility gates.

## 2. Target Users & Jobs-to-be-Done
- **Head of Payments / Acquiring PM:** Maximize authorization rate via local acquiring, VTS token upgrades, and smart soft-decline failover without retrying hard declines.
- **Corporate Treasury / FinOps Controller:** Guarantee `0.0%` budget overspend across concurrent autonomous procurement/travel agents and catch T+1 bank settlement discrepancies.
- **Risk & Compliance Lead:** Enforce human approval on Tier-3 transfers (`>= 1,000.00`) and maintain a tamper-evident audit chain.

## 3. Product & Architectural Trade-Offs
| Decision | Choice in v1.0.0 Reference Lab | Production Scale Evolution (v2 Roadmap) |
| :--- | :--- | :--- |
| **ACID Budget Locking** | Thread-safe `RLock` + SQLite `BEGIN IMMEDIATE` (zero-ops local reproducibility) | PostgreSQL `SELECT ... FOR UPDATE` or Spanner serializable transactions |
| **Idempotency vs. Nonce** | Separate `Idempotency-Key` (safe timeout retry) from single-use `tap_nonce` (blocks replay) | Distributed Redis + PostgreSQL unique constraint with 24h TTL |
| **ISO 20022 Reconciliation** | Real-time `pacs.002.001.14` status leg + separate `POST /v1/reconciliation/camt053` EOD matcher | Kafka event stream + automated T+1 `camt.053` XML ingestion & dispute ticketing |
| **LLM-in-the-Money-Path** | **Explicitly rejected**—100% deterministic financial math & routing rules | Offline ML/LLM scoring for routing weights only; deterministic execution gate |

## 4. Verified Outcomes & Provenance (`14/14` CI-Passing Tests)
- **8-Thread Concurrency Stress Test (`test_11`):** 8 simultaneous €300 agent charges against a €1,800 cap -> **6 authorized (`200`), 2 blocked (`402`), `0` minor units overspend**.
- **Soft-Decline Cascade + VTS Lift (`test_06`):** `RAW_PAN` soft-decline automatically upgrades to `VTS_NETWORK_TOKEN` on secondary acquirer failover.
- **3-Way `camt.053` Exception Detection (`test_12`, `test_13`):** Accurately isolates missing bank entries, amount drift, and unmatched debits (`discrepancy_minor` exact).
- **Prompt Tampering & Replay Defense (`test_03`, `test_04`, `test_14`):** Mutated amounts return `401`; replayed nonces return `409`.

## 5. Known Limitations & Roadmap (`v1.1.0`)
- Synthetic reference lab only (not certified against live Visa/Juspay production gateways; static demo HMAC key instead of JWKS/mTLS).
- **Next (`v1.1.0`):** PostgreSQL Docker Compose profile, OpenTelemetry latency metrics, and XML schema validation for `pain.001` / `camt.053`.
