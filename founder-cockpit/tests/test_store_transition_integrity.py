"""Store-bound terminal result integrity tests (written before implementation)."""
from __future__ import annotations
import hashlib, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from src.store import CockpitStore


def queue(store: CockpitStore, job_id="job-001"):
    payload = {"idempotencyKey":"idem-" + job_id, "action":"proposal_packet.request", "commandId":"cmd-" + job_id,
               "station":"proposal", "target":{"resourceType":"proposal", "resourceId":"proposal-001"},
               "stationRequest":{"requestId":"request-" + job_id, "requestedAt":"2026-07-18T12:00:00Z",
                                 "inputs":{"transcript":"t", "founder_notes":"n", "offer_framing":"o", "client_name":"Acme"}}}
    store.save_queued(payload, {"jobId":job_id}, "request")


class StoreTransitionIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = CockpitStore(Path(self.tmp.name) / "cockpit.sqlite")
    def tearDown(self): self.tmp.cleanup()
    def claim(self):
        queue(self.store)
        return self.store.claim_queued_job("job-001")

    def test_forged_success_result_is_rejected_without_terminal_update_or_audit(self):
        claim = self.claim()
        forged = {"state":"succeeded", "artifact":"forged packet", "contentHash":"A" * 64}
        self.assertFalse(self.store.transition_job("job-001", "running", "succeeded", forged, claim["claim_token"]))
        job = self.store.get_internal_job("job-001")
        self.assertEqual(job["status"], "running")
        self.assertIsNone(job["result"])
        self.assertNotIn('"to":"succeeded"', self.store.audit_json())
        self.assertNotIn("forged packet", self.store.audit_json())

    def test_result_state_must_match_every_terminal_target(self):
        claim = self.claim()
        self.assertFalse(self.store.transition_job("job-001", "running", "waiting_for_founder", {"state":"failed"}, claim["claim_token"]))
        job = self.store.get_internal_job("job-001")
        self.assertEqual(job["status"], "running")
        self.assertIsNone(job["result"])
        self.assertNotIn('"to":"waiting_for_founder"', self.store.audit_json())

    def test_exact_lowercase_sha256_artifact_is_persisted_for_terminal_success(self):
        claim = self.claim()
        artifact = "validated packet"
        result = {"state":"succeeded", "artifact":artifact, "contentHash":hashlib.sha256(artifact.encode()).hexdigest()}
        self.assertTrue(self.store.transition_job("job-001", "running", "succeeded", result, claim["claim_token"]))
        job = self.store.get_internal_job("job-001")
        self.assertEqual(job["status"], "succeeded")
        self.assertEqual(job["result"], result)
        self.assertIn('"to":"succeeded"', self.store.audit_json())

    def test_no_qualified_results_requires_the_same_artifact_integrity(self):
        claim = self.claim()
        forged = {"state":"no_qualified_results", "artifact":"empty report", "contentHash":"0" * 64}
        self.assertFalse(self.store.transition_job("job-001", "running", "no_qualified_results", forged, claim["claim_token"]))
        self.assertEqual(self.store.get_internal_job("job-001")["status"], "running")

if __name__ == "__main__": unittest.main()
