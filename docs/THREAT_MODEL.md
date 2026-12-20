# Security Threat Model (STRIDE) — Agentic Payment Control Plane

| STRIDE Category | Concrete Attack Scenario | Deterministic Mitigation in Control Plane | Automated CI Verification |
| --- | --- | --- | --- |
| **Spoofing** | Malicious bot impersonates an authorized AI procurement agent. | HMAC-SHA256 Trusted Agent Protocol (TAP) signature verified with `hmac.compare_digest` prior to ledger access. | `test_03_invalid_tap_signature_blocked` (`401`) |
| **Tampering** | Prompt injection alters `amount_minor` after the mandate/request was signed. | `amount_minor`, `agent_id`, `mandate_id`, and `tap_nonce` are bound into the HMAC-SHA256 payload; any mutation invalidates the signature. | `test_14_prompt_tampering_amount_breaks_tap_signature` (`401`) |
| **Replay / Double-Spend** | Captured valid TAP request is replayed, or acquirer timeout triggers duplicate retry. | Single-use `nonces` primary key inside `BEGIN IMMEDIATE` blocks replays (`409`); `Idempotency-Key` returns cached authorization without recharging budget. | `test_02`, `test_04` |
| **Repudiation** | Disputed autonomous payment or tampered internal ledger history. | Every payment commits to an append-only SHA-256 hash chain (`prev_hash -> entry_hash`) aligned with EU AI Act Art. 12 & 14; verified via `/health` and `/v1/reconciliation/camt053`. | `test_10`, `test_12` |
| **Information Disclosure** | Leakage of raw Primary Account Numbers (PANs) in logs or database. | Zero real PAN storage (100% synthetic scope); soft-decline router upgrades `RAW_PAN -> VTS_NETWORK_TOKEN` before secondary failover. | `test_06` |
| **Denial of Service / Budget Exhaustion** | Concurrent swarm of 8+ agents races to drain a shared corporate fleet budget past its cap. | Thread-safe `RLock` + SQLite `BEGIN IMMEDIATE` write-lock serializes budget checks and reservations atomically. | `test_11_true_multithreaded_concurrency_prevents_fleet_overspend` (`6x 200, 2x 402`) |
| **Elevation of Privilege** | Compromised or hallucinating agent executes an unauthorized high-value transfer (`>= 1,000.00`). | Deterministic Tier-3 gate blocks execution (`403 TIER3_HUMAN_APPROVAL_REQUIRED`) unless a valid `human_approval_id` is supplied. | `test_08` |

## Known Limitations (Synthetic Reference Scope)
- Uses a static demo HMAC secret (`TAP_SHARED_SECRET`) instead of asymmetric public-key rotation (JWKS / FAPI 2.0 mTLS), which would be required in production.
- Uses single-node SQLite (`BEGIN IMMEDIATE`); multi-region production deployment would map the same reservation invariant to PostgreSQL `SELECT ... FOR UPDATE` or Spanner serializable transactions.
