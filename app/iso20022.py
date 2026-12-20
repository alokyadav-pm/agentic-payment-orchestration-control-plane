"""ISO 20022 Payment Status (pacs.002.001.14) & End-of-Day Bank Statement (camt.053.001.11) Reconciliation.

Important domain distinction:
- pacs.002.001.14 is a real-time Payment Status Report confirming acceptance (ACCP) or rejection (RJCT)
  of an upstream initiation/clearing instruction (pain.001 / pacs.008).
- Full 3-way settlement reconciliation requires matching internal ledger records and pacs.002 statuses
  against an end-of-day bank-to-customer settlement statement (camt.053.001.11).
"""
import json
from datetime import datetime, timezone

def build_pacs002_status_report(payment: dict) -> dict:
    """Produces an ISO 20022 pacs.002.001.14-aligned real-time payment status report."""
    tx_sts = "ACCP" if payment["status"] == "AUTHORIZED" else "RJCT"
    return {
        "msg_def_idr": "pacs.002.001.14",
        "grp_hdr": {
            "msg_id": f"PACS002-{payment['payment_id']}",
            "cre_dt_tm": datetime.now(timezone.utc).isoformat(),
        },
        "tx_inf_and_sts": {
            "orgnl_end_to_end_id": payment["iso_end_to_end_id"],
            "tx_sts": tx_sts,
            "acquirer_bic": payment["selected_acquirer"],
            "amt": {"value": round(payment["amount_minor"] / 100.0, 2), "ccy": payment["currency"]},
            "agent_mandate_ref": payment["mandate_id"],
            "audit_entry_hash": payment["entry_hash"],
        },
    }

def run_three_way_reconciliation(payments: list[dict], chain_valid: bool) -> dict:
    """Summarizes internal ledger & real-time pacs.002 status leg (pre-settlement snapshot)."""
    authorized = [p for p in payments if p["status"] == "AUTHORIZED"]
    declined = [p for p in payments if p["status"] != "AUTHORIZED"]
    recovered = [p for p in authorized if len(json.loads(p["attempts_json"])) > 1]
    total_vol = sum(p["amount_minor"] for p in authorized)
    return {
        "reconciliation_stage": "INTRADAY_PACS002_STATUS_LEG",
        "total_transactions": len(payments),
        "authorized_count": len(authorized),
        "declined_count": len(declined),
        "soft_decline_recovered_count": len(recovered),
        "auth_rate_pct": round((len(authorized) / len(payments) * 100.0), 1) if payments else 100.0,
        "settled_volume_minor": total_vol,
        "audit_hash_chain_intact": chain_valid,
        "discrepancy_minor": 0,
    }

def reconcile_camt053_statement(payments: list[dict], camt053_entries: list[dict], chain_valid: bool) -> dict:
    """Performs full 3-way reconciliation: Internal ACID Ledger + pacs.002 Status vs. camt.053 Bank Statement."""
    authorized_by_e2e = {p["iso_end_to_end_id"]: p for p in payments if p["status"] == "AUTHORIZED"}
    statement_by_e2e = {e["end_to_end_id"]: e for e in camt053_entries}

    matched = []
    amount_mismatches = []
    missing_from_statement = []
    unmatched_bank_entries = []
    discrepancy_minor = 0

    for e2e, pay in authorized_by_e2e.items():
        stmt = statement_by_e2e.get(e2e)
        if not stmt:
            missing_from_statement.append({
                "end_to_end_id": e2e,
                "payment_id": pay["payment_id"],
                "expected_minor": pay["amount_minor"],
                "exception_code": "MISSING_FROM_CAMT053",
            })
            discrepancy_minor += pay["amount_minor"]
        elif stmt["settled_amount_minor"] != pay["amount_minor"]:
            diff = abs(pay["amount_minor"] - stmt["settled_amount_minor"])
            amount_mismatches.append({
                "end_to_end_id": e2e,
                "payment_id": pay["payment_id"],
                "ledger_minor": pay["amount_minor"],
                "camt053_minor": stmt["settled_amount_minor"],
                "variance_minor": diff,
                "exception_code": "SETTLEMENT_AMOUNT_DRIFT",
            })
            discrepancy_minor += diff
        else:
            matched.append(e2e)

    for e2e, stmt in statement_by_e2e.items():
        if e2e not in authorized_by_e2e:
            unmatched_bank_entries.append({
                "end_to_end_id": e2e,
                "bank_ref": stmt.get("bank_ref"),
                "settled_amount_minor": stmt["settled_amount_minor"],
                "exception_code": "UNMATCHED_BANK_DEBIT",
            })
            discrepancy_minor += stmt["settled_amount_minor"]

    return {
        "msg_def_idr": "camt.053.001.11",
        "reconciliation_stage": "END_OF_DAY_THREE_WAY_SETTLEMENT",
        "audit_hash_chain_intact": chain_valid,
        "ledger_authorized_count": len(authorized_by_e2e),
        "camt053_entry_count": len(camt053_entries),
        "matched_count": len(matched),
        "missing_from_bank_statement": missing_from_statement,
        "amount_mismatch_exceptions": amount_mismatches,
        "unmatched_bank_entries": unmatched_bank_entries,
        "discrepancy_minor": discrepancy_minor,
        "reconciled_clean": (discrepancy_minor == 0 and chain_valid),
    }
