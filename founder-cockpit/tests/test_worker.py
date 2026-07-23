"""TDD contracts for explicit, atomic, side-effect-free queue-only worker runs."""
from __future__ import annotations
import inspect, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.station_adapters import StationAdapters
from src.store import CockpitStore
from src.worker import GovernedWorker

def queued(store, job_id="job-001", action="proposal_packet.request", inputs=None):
 payload={"idempotencyKey":"idem-"+job_id,"action":action,"commandId":"cmd-"+job_id,"station":"proposal","target":{"resourceType":"proposal","resourceId":"proposal-001"},"stationRequest":{"requestId":"request-"+job_id,"requestedAt":"2026-07-18T12:00:00Z","inputs":inputs or {"transcript":"t","founder_notes":"n","offer_framing":"o","client_name":"Acme"}}}
 store.save_queued(payload,{"jobId":job_id},"request")

class CapabilityBearingFake:
 def execute(self, job):
  raise AssertionError("an externally injected adapter must never execute")

class WorkerTests(unittest.TestCase):
 def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.store=CockpitStore(Path(self.tmp.name)/"cockpit.sqlite"); self.worker=GovernedWorker(self.store)
 def tearDown(self): self.tmp.cleanup()
 def test_public_constructor_accepts_only_store_and_uses_internal_queue_adapter(self):
  self.assertEqual(list(inspect.signature(GovernedWorker).parameters), ["store"])
  self.assertFalse(hasattr(self.worker, "adapters"))
  with self.assertRaises(TypeError): GovernedWorker(self.store, CapabilityBearingFake())
 def test_public_adapter_assignment_is_rejected_and_never_executes_fake(self):
  fake=CapabilityBearingFake()
  with self.assertRaises(AttributeError): self.worker.adapters=fake
  queued(self.store)
  result=self.worker.run_once("job-001")
  self.assertEqual(result["state"], "waiting_for_founder")
 def test_queued_job_transitions_queue_only_without_external_capability(self):
  queued(self.store); result=self.worker.run_once("job-001"); self.assertEqual(result["state"],"waiting_for_founder"); job=self.store.get_internal_job("job-001")
  self.assertEqual(job["status"],"waiting_for_founder"); self.assertIn("Queue-only",result["hudText"]); self.assertIn("\"to\":\"running\"",self.store.audit_json()); self.assertIn("\"to\":\"waiting_for_founder\"",self.store.audit_json())
 def test_store_creates_private_state_directory_and_database(self):
  state=Path(self.tmp.name)/"state"; database=state/"cockpit.sqlite"
  CockpitStore(database)
  self.assertEqual(state.stat().st_mode & 0o777,0o700)
  self.assertEqual(database.stat().st_mode & 0o777,0o600)
 def test_job_reads_redact_typed_inputs_while_claims_retain_them_for_queue_validation(self):
  queued(self.store, inputs={"transcript":"secret", "founder_notes":"private", "offer_framing":"draft", "client_name":"Acme"})
  job=self.store.get_internal_job("job-001")
  self.assertEqual(job["request"]["inputs"], {"redacted": True})
  claimed=self.store.claim_queued_job("job-001")
  self.assertEqual(claimed["request"]["inputs"]["transcript"], "secret")
 def test_duplicate_run_is_idempotent_without_second_execution(self):
  queued(self.store); first=self.worker.run_once("job-001"); second=self.worker.run_once("job-001"); self.assertEqual(second,first)
 def test_store_blocks_unsafe_queue_before_worker(self):
  with self.assertRaises(ValueError): queued(self.store,action="outreach.send")
  self.assertEqual(self.store.count("station_requests"),0)
 def test_only_queued_job_can_be_claimed(self):
  queued(self.store); claim=self.store.claim_queued_job("job-001"); self.store.transition_job("job-001","running","waiting_for_founder",{"state":"waiting_for_founder"},claim["claim_token"])
  result=self.worker.run_once("job-001"); self.assertEqual(result["state"],"waiting_for_founder")
if __name__ == "__main__": unittest.main()
