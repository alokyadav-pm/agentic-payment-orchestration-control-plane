"""10 End-to-End Integration Tests for the Agentic & Multi-Bank Payment Orchestration Control Plane."""
import json, unittest
from fastapi.testclient import TestClient
from app.main import create_app, sign_tap_request

class TestAgenticPaymentControlPlane(unittest.TestCase):
    def setUp(self):
        self.app = create_app(":memory:")
        self.client = TestClient(self.app)

    def _payload(self, **overrides):
        base = {
            "fleet_id": "FLEET-CORP-EU-01",
            "agent_id": "agent-flight-01",
            "mandate_id": "AP2-MND-1001",
            "tap_nonce": "nonce-001",
            "amount_minor": 42000,
            "currency": "EUR",
            "corridor": "EU",
            "token_type": "VTS_NETWORK_TOKEN",
            "optimize_for": "AUTH_RATE",
            "simulated_fault": "NONE",
        }
        base.update(overrides)
        if "tap_signature" not in overrides:
            base["tap_signature"] = sign_tap_request(base["agent_id"], base["mandate_id"], base["tap_nonce"], base["amount_minor"])
        return base

    def test_01_valid_eu_local_acquirer_routing(self):
        r = self.client.post("/v1/payments/authorize", json=self._payload(), headers={"Idempotency-Key": "idem-01"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["payment"]["status"], "AUTHORIZED")
        self.assertEqual(body["payment"]["selected_acquirer"], "ACQ-EU-LOCAL")
        self.assertEqual(body["iso20022_pacs002"]["tx_inf_and_sts"]["tx_sts"], "ACCP")

    def test_02_idempotency_prevents_retry_double_spend(self):
        p = self._payload(tap_nonce="nonce-02", amount_minor=50000)
        r1 = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-02"})
        r2 = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-02"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["idempotent_replay"])
        self.assertEqual(r1.json()["payment"]["payment_id"], r2.json()["payment"]["payment_id"])
        budget = self.client.get("/v1/budgets/FLEET-CORP-EU-01").json()
        self.assertEqual(budget["committed_minor"], 50000)  # Charged ONCE, not twice

    def test_03_invalid_tap_signature_blocked(self):
        p = self._payload(tap_nonce="nonce-03", tap_signature="forged-signature")
        r = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-03"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["detail"], "INVALID_TAP_SIGNATURE")

    def test_04_tap_nonce_replay_attack_blocked(self):
        p = self._payload(tap_nonce="nonce-replay-04", amount_minor=10000)
        r1 = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-04a"})
        r2 = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-04b"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 409)
        self.assertEqual(r2.json()["detail"], "TAP_NONCE_REPLAY_DETECTED")

    def test_05_cross_agent_fleet_budget_overflow_blocked(self):
        # Fleet budget is 180,000 (EUR 1,800.00). Agent 1 spends 950.00, Agent 2 spends 900.00 -> blocked!
        r1 = self.client.post("/v1/payments/authorize", json=self._payload(agent_id="agent-flight", tap_nonce="n-05a", amount_minor=95000), headers={"Idempotency-Key": "idem-05a"})
        r2 = self.client.post("/v1/payments/authorize", json=self._payload(agent_id="agent-hotel", tap_nonce="n-05b", amount_minor=90000), headers={"Idempotency-Key": "idem-05b"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 402)
        self.assertEqual(r2.json()["detail"], "FLEET_BUDGET_EXCEEDED")

    def test_06_soft_decline_cascades_and_upgrades_pan_to_vts_token(self):
        p = self._payload(tap_nonce="n-06", token_type="RAW_PAN", simulated_fault="NETWORK_TOKEN_REQUIRED")
        r = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-06"})
        self.assertEqual(r.status_code, 200)
        pay = r.json()["payment"]
        attempts = json.loads(pay["attempts_json"])
        self.assertEqual(pay["status"], "AUTHORIZED")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(pay["token_type"], "VTS_NETWORK_TOKEN")

    def test_07_hard_decline_stops_retry_and_releases_budget(self):
        p = self._payload(tap_nonce="n-07", amount_minor=30000, simulated_fault="INSUFFICIENT_FUNDS")
        r = self.client.post("/v1/payments/authorize", json=p, headers={"Idempotency-Key": "idem-07"})
        self.assertEqual(r.status_code, 200)
        pay = r.json()["payment"]
        self.assertEqual(pay["status"], "DECLINED")
        self.assertEqual(len(json.loads(pay["attempts_json"])), 1)
        budget = self.client.get("/v1/budgets/FLEET-CORP-EU-01").json()
        self.assertEqual(budget["committed_minor"], 0)  # Reservation cleanly released

    def test_08_tier3_high_value_requires_human_approval_id(self):
        p_no_apr = self._payload(tap_nonce="n-08a", amount_minor=120000)
        r_block = self.client.post("/v1/payments/authorize", json=p_no_apr, headers={"Idempotency-Key": "idem-08a"})
        self.assertEqual(r_block.status_code, 403)
        self.assertEqual(r_block.json()["detail"], "TIER3_HUMAN_APPROVAL_REQUIRED")

        p_ok = self._payload(tap_nonce="n-08b", amount_minor=120000, human_approval_id="APR-EU-CFO-771")
        r_ok = self.client.post("/v1/payments/authorize", json=p_ok, headers={"Idempotency-Key": "idem-08b"})
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.json()["payment"]["human_approval_id"], "APR-EU-CFO-771")

    def test_09_refund_restores_fleet_budget(self):
        r = self.client.post("/v1/payments/authorize", json=self._payload(tap_nonce="n-09", amount_minor=40000), headers={"Idempotency-Key": "idem-09"})
        pid = r.json()["payment"]["payment_id"]
        rf = self.client.post(f"/v1/payments/{pid}/refund", json={"amount_minor": 15000})
        self.assertEqual(rf.status_code, 200)
        budget = self.client.get("/v1/budgets/FLEET-CORP-EU-01").json()
        self.assertEqual(budget["committed_minor"], 25000)

    def test_10_iso20022_reconciliation_and_sha256_hash_chain(self):
        self.client.post("/v1/payments/authorize", json=self._payload(tap_nonce="n-10a", amount_minor=20000), headers={"Idempotency-Key": "idem-10a"})
        self.client.post("/v1/payments/authorize", json=self._payload(tap_nonce="n-10b", amount_minor=25000, simulated_fault="DO_NOT_HONOR"), headers={"Idempotency-Key": "idem-10b"})
        rec = self.client.get("/v1/reconciliation/iso20022").json()
        self.assertEqual(rec["authorized_count"], 2)
        self.assertEqual(rec["soft_decline_recovered_count"], 1)
        self.assertTrue(rec["audit_hash_chain_intact"])
        self.assertEqual(rec["discrepancy_minor"], 0)

if __name__ == "__main__":
    unittest.main()
