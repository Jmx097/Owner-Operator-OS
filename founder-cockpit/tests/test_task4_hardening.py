"""Regression tests for Task 4 queue-only lifecycle and artifact hardening."""
from __future__ import annotations
import hashlib, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from src.review_links import review_reference
from src.station_adapters import StationAdapters
from src.store import CockpitStore
from src.worker import GovernedWorker

VALID_ROW = {"source":"free_site_seed", "locality_bucket":"sf_primary", "technical_sale_score":70,
             "operational_drag_score":35, "data_confidence_score":60, "priority_score":65,
             "source_url":"https://example.test/acme"}

def payload(job_id="job-001", action="proposal_packet.request", inputs=None):
    return {"idempotencyKey":"idem-" + job_id, "action":action, "commandId":"cmd-" + job_id,
      "station":"proposal", "target":{"resourceType":"proposal","resourceId":"proposal-001"},
      "stationRequest":{"requestId":"request-" + job_id, "requestedAt":"2026-07-18T12:00:00Z",
      "inputs": inputs or {"transcript":"t","founder_notes":"n","offer_framing":"o","client_name":"Acme"}}}

def queue(store, job_id="job-001", action="proposal_packet.request", inputs=None):
    store.save_queued(payload(job_id, action, inputs), {"jobId":job_id}, "request")

class Task4HardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CockpitStore(Path(self.tmp.name) / "cockpit.sqlite")
    def tearDown(self): self.tmp.cleanup()

    def test_station1_rejects_empty_unbounded_and_invalid_evidence_without_runner_path(self):
        adapters = StationAdapters()
        for inputs in (
            {"bounded":True, "evidence_count":0, "evidence_rows":[]},
            {"bounded":False, "evidence_count":1, "evidence_rows":[VALID_ROW]},
            {"bounded":True, "evidence_count":51, "evidence_rows":[VALID_ROW] * 51},
            {"bounded":True, "evidence_count":1, "evidence_rows":[{**VALID_ROW, "priority_score":"not-a-number"}]},
            {"bounded":True, "evidence_count":1, "evidence_rows":[{key:value for key,value in VALID_ROW.items() if key != "source_url"}]},
        ):
            result = adapters.execute({"job_id":"job-001", "action":"station1.run.request", "inputs":inputs})
            self.assertIn(result["state"], {"rejected", "waiting_for_founder"})
            self.assertNotEqual(result["state"], "succeeded")
        invalid = adapters.execute({"job_id":"job-001", "action":"station1.run.request", "inputs":{"bounded":True, "evidence_count":1, "evidence_rows":[{**VALID_ROW, "priority_score":"bad"}]}})
        self.assertEqual(invalid["state"], "rejected")
        self.assertNotIn("missingPrerequisites", invalid)
        missing = adapters.execute({"job_id":"job-001", "action":"station1.run.request", "inputs":{"bounded":True, "evidence_count":1, "evidence_rows":[{key:value for key,value in VALID_ROW.items() if key != "source_url"}]}})
        self.assertEqual(missing["missingPrerequisites"], ["source_url"])

    def test_station1_validated_evidence_stays_queue_only_and_structurally_free(self):
        result = StationAdapters().execute({"job_id":"job-001", "action":"station1.run.request", "inputs":{"bounded":True, "evidence_count":1, "evidence_rows":[VALID_ROW]}})
        self.assertEqual(result["state"], "waiting_for_founder")
        self.assertIn("queue-only", result["hudText"])
        self.assertIn("free-only", result["hudText"])
        self.assertNotIn("paidRetrievalUsed", result)
        self.assertFalse(hasattr(StationAdapters(), "runner"))
        self.assertFalse(hasattr(StationAdapters(), "allow_live_execution"))

    def test_review_reference_rejects_dot_segments_and_encoded_dot_forms(self):
        for job_id in ("..", ".", "../x", "x/..", "%2e", "%2E%2E", "job%2e%2e"):
            self.assertIsNone(review_reference(job_id))
        self.assertEqual(review_reference("job-550e8400-e29b-41d4-a716-446655440000"), "reviews/jobs/job-550e8400-e29b-41d4-a716-446655440000")

    def test_store_refuses_unsafe_queue_action_in_depth(self):
        with self.assertRaises(ValueError):
            queue(self.store, action="outreach.send")
        self.assertEqual(self.store.count("commands"), 0)
        self.assertEqual(self.store.count("station_requests"), 0)

    def test_claim_token_is_required_and_stale_claim_cannot_transition(self):
        queue(self.store)
        claim = self.store.claim_queued_job("job-001")
        self.assertRegex(claim["claim_token"], r"^[0-9a-f-]{36}$")
        self.assertFalse(self.store.transition_job("job-001", "running", "waiting_for_founder", {"state":"waiting_for_founder"}, "wrong"))
        self.assertTrue(self.store.transition_job("job-001", "running", "waiting_for_founder", {"state":"waiting_for_founder"}, claim["claim_token"]))

    def test_crashed_claim_is_recovered_once_to_founder_waiting_never_reexecuted(self):
        queue(self.store)
        claim = self.store.claim_queued_job("job-001")  # simulates process crash after claim
        self.assertIsNotNone(claim)
        self.assertEqual(GovernedWorker(self.store).run_once("job-001")["state"], "waiting_for_founder")
        recovered = self.store.recover_expired_jobs(lease_seconds=0)
        self.assertEqual(recovered, 1)
        job = self.store.get_internal_job("job-001")
        self.assertEqual(job["status"], "waiting_for_founder")
        self.assertEqual(job["result"]["reason"], "lease_expired")
        self.assertIn("lease_expired", self.store.audit_json())
        self.assertEqual(GovernedWorker(self.store).run_once("job-001")["state"], "waiting_for_founder")

    def test_success_artifact_hash_is_recomputed_and_mismatch_is_not_persisted(self):
        queue(self.store)
        claim = self.store.claim_queued_job("job-001")
        self.assertFalse(self.store.transition_job("job-001", "running", "succeeded", {"state":"succeeded", "artifact":"packet", "contentHash":"a" * 64}, claim["claim_token"]))
        self.assertIsNone(self.store.get_internal_job("job-001")["result"])

    def test_success_artifact_requires_lower_hex_hash_and_accepts_exact_hash(self):
        queue(self.store)
        artifact = "packet"
        claim = self.store.claim_queued_job("job-001")
        result = {"state":"succeeded", "artifact":artifact, "contentHash":hashlib.sha256(artifact.encode()).hexdigest()}
        self.assertTrue(self.store.transition_job("job-001", "running", "succeeded", result, claim["claim_token"]))
        self.assertEqual(self.store.get_internal_job("job-001")["result"]["artifact"], artifact)

if __name__ == "__main__": unittest.main()
