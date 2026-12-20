"""Juspay-style Multi-Bank Eligibility, Dynamic Smart Routing & Visa VTS Soft-Decline Cascading Engine."""
from dataclasses import dataclass

@dataclass(frozen=True)
class AcquirerProfile:
    id: str
    name: str
    corridors: tuple[str, ...]
    base_auth_rate: float
    mdr_bps: int
    supports_vts_token: bool
    latency_ms: int

ACQUIRERS = [
    AcquirerProfile("ACQ-EU-LOCAL", "EuroPay Local Acquirer (SEPA/Visa Direct)", ("EU", "CROSS_BORDER"), 0.962, 115, True, 180),
    AcquirerProfile("ACQ-GLOBAL-A", "GlobalSwitch Processor A", ("EU", "IN", "US", "CROSS_BORDER"), 0.928, 145, True, 260),
    AcquirerProfile("ACQ-IN-LOCAL", "IndiSwitch Multi-Bank Acquirer (UPI/Cards)", ("IN", "CROSS_BORDER"), 0.955, 95, True, 150),
    AcquirerProfile("ACQ-LEGACY-B", "Legacy Bank Gateway B (No Network Token)", ("EU", "IN", "US"), 0.875, 105, False, 420),
]

HARD_DECLINE_CODES = {"INSUFFICIENT_FUNDS", "STOLEN_CARD", "EXPIRED_MANDATE", "FRAUD_BLOCK"}
SOFT_DECLINE_CODES = {"DO_NOT_HONOR", "ISSUER_TIMEOUT", "NETWORK_TOKEN_REQUIRED"}

def score_acquirer(acq: AcquirerProfile, corridor: str, optimize_for: str, use_network_token: bool) -> float:
    local_lift = 0.045 if corridor in acq.corridors[:1] else 0.0
    vts_lift = 0.025 if (use_network_token and acq.supports_vts_token) else 0.0
    effective_auth = min(0.995, acq.base_auth_rate + local_lift + vts_lift)
    cost_penalty = acq.mdr_bps / 10000.0
    if optimize_for == "COST":
        return effective_auth * 0.55 - cost_penalty * 8.0
    return effective_auth * 0.85 - cost_penalty * 2.0

def route_and_execute(corridor: str, optimize_for: str, token_type: str, simulated_fault: str = "NONE") -> dict:
    """Runs Juspay-style Eligibility -> Dynamic Ranking -> Soft-Decline Cascading & VTS Token Upgrade."""
    eligible = [a for a in ACQUIRERS if corridor in a.corridors]
    use_vts = token_type in ("VTS_NETWORK_TOKEN", "MDES_NETWORK_TOKEN")
    ranked = sorted(eligible, key=lambda a: score_acquirer(a, corridor, optimize_for, use_vts), reverse=True)

    attempts = []
    for idx, acq in enumerate(ranked[:3]):
        # Simulate real-world decline scenarios on attempt #1 to prove cascading & circuit-breaking
        if idx == 0 and simulated_fault in HARD_DECLINE_CODES:
            attempts.append({"attempt": 1, "acquirer": acq.id, "token_type": token_type, "outcome": "DECLINED", "code": simulated_fault, "cascade": "STOPPED_HARD_DECLINE"})
            return {"status": "DECLINED", "selected_acquirer": acq.id, "token_type": token_type, "mdr_bps": acq.mdr_bps, "attempts": attempts}

        if idx == 0 and simulated_fault in SOFT_DECLINE_CODES:
            next_token = "VTS_NETWORK_TOKEN" if (simulated_fault == "NETWORK_TOKEN_REQUIRED" or token_type == "RAW_PAN") else token_type
            attempts.append({
                "attempt": 1, "acquirer": acq.id, "token_type": token_type,
                "outcome": "SOFT_DECLINED", "code": simulated_fault,
                "cascade": f"RETRY_NEXT_ACQUIRER_WITH_{next_token}"
            })
            token_type = next_token
            continue

        attempts.append({"attempt": idx + 1, "acquirer": acq.id, "token_type": token_type, "outcome": "AUTHORIZED", "code": "00_APPROVED", "cascade": "NONE"})
        return {"status": "AUTHORIZED", "selected_acquirer": acq.id, "token_type": token_type, "mdr_bps": acq.mdr_bps, "attempts": attempts}

    return {"status": "DECLINED", "selected_acquirer": ranked[0].id, "token_type": token_type, "mdr_bps": ranked[0].mdr_bps, "attempts": attempts}
