# ADR-001: ACID Ledger Reservations, Deterministic Smart Routing & TAP Nonce Enforcement

- **Status:** Accepted
- **Owner:** Alok Kumar Yadav (Product & Architecture)

## Context
Agentic commerce introduces concurrent multi-agent spend and automated timeout retries. Relying solely on network-side token limits (Visa VIC / Mastercard Agent Pay) or async analytics tables creates race conditions and duplicate charges.

## Decisions
1. **ACID `BEGIN IMMEDIATE` Reservations Before Routing:** Budget checks and single-use TAP nonce insertion execute inside a single atomic database transaction *before* calling any downstream acquirer. If the acquirer returns a hard decline, the reservation is atomically released.
2. **Deterministic Routing + Policy Gates (Zero LLM in the Money Path):** Acquirer scoring (local acquiring lift + VTS token lift - MDR bps) and Tier-3 human-approval checks (`>= 1,000.00`) are strictly deterministic for sub-10ms decision latency and 100% auditability.
3. **SHA-256 Hash-Chained ISO 20022 Audit Trail:** Every authorized/declined transaction emits a `pacs.002.001.14`-aligned payload chained via `prev_hash -> entry_hash` to satisfy EU AI Act Articles 12 & 14 traceability.
