# Engineering & Product Approach (RailPilot — Agentic Payment Control Plane)

- **Problem Identified:** Bridging the Authorization-Time Context Gap where Visa TAP/VTS verifies single-request identity and Juspay-style routers optimize acquirer acceptance, yet concurrent multi-agent spend and timeout retries still risk budget overspend and double-charges.
- **Architectural Decisions & Rejected Alternatives:** Chose deterministic `RLock` + SQLite `BEGIN IMMEDIATE` reservations for reproducible local ACID proof (explicitly documenting PostgreSQL `SELECT ... FOR UPDATE` / Kafka for multi-region production); rejected placing an LLM in the money path; separated real-time `pacs.002` status reports from end-of-day `camt.053` bank settlement reconciliation.
- **Verification:** Reviewed every FastAPI route, fixed CI `sys.path` test execution (`python -m pytest`), verified all 14/14 integration & 8-thread concurrency tests in CI, and published `v1.0.0`.
- **Known Limitations Before Production:** Synthetic acquirer simulator with static demo HMAC key (production requires JWKS/mTLS key rotation, certified gateway sandboxes, and distributed PostgreSQL/Kafka).
