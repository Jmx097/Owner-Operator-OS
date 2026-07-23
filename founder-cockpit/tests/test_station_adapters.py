"""Contract tests for permanently queue-only governed station adapters."""
from __future__ import annotations
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from src.station_adapters import StationAdapters
from src.review_links import review_reference

VALID_ROW={"source":"free_site_seed","locality_bucket":"sf_primary","technical_sale_score":70,"operational_drag_score":35,"data_confidence_score":60,"priority_score":65,"source_url":"https://example.test/acme"}
class StationAdapterTests(unittest.TestCase):
 def test_queue_only_adapter_has_no_runner_or_live_execution_switch(self):
  adapters=StationAdapters()
  result=adapters.execute({"job_id":"job-001","action":"proposal_packet.request","inputs":{"transcript":"x","founder_notes":"y","offer_framing":"z","client_name":"Acme"}})
  self.assertEqual(result["state"],"waiting_for_founder"); self.assertIn("Queue-only",result["hudText"])
  self.assertFalse(hasattr(adapters,"runner")); self.assertFalse(hasattr(adapters,"allow_live_execution"))
 def test_instances_reject_runner_and_executor_injection_without_affecting_class_worker(self):
  adapters=StationAdapters()
  with self.assertRaises(AttributeError): adapters.runner=object()
  with self.assertRaises(AttributeError): adapters.execute_queue_only=lambda job: {"state":"executed"}
  result=StationAdapters.execute_queue_only({"job_id":"job-001","action":"proposal_packet.request","inputs":{"transcript":"x","founder_notes":"y","offer_framing":"z","client_name":"Acme"}})
  self.assertEqual(result["state"],"waiting_for_founder")
 def test_structured_input_missing_is_hud_safe(self):
  result=StationAdapters().execute({"job_id":"job-001","action":"proposal_packet.request","inputs":{"client_name":"Acme"}})
  self.assertEqual(result["state"],"waiting_for_founder"); self.assertEqual(result["missingPrerequisites"],["founder_notes","offer_framing","transcript"]); self.assertLessEqual(len(result["hudText"]),400)
 def test_station1_requires_bounded_qualified_nonempty_evidence_and_never_runs_retrieval(self):
  good=StationAdapters().execute({"job_id":"job-001","action":"station1.run.request","inputs":{"bounded":True,"evidence_count":1,"evidence_rows":[VALID_ROW]}})
  self.assertEqual(good["state"],"waiting_for_founder"); self.assertIn("free-only",good["hudText"])
  bad=StationAdapters().execute({"job_id":"job-001","action":"station1.run.request","inputs":{"bounded":True,"evidence_count":0,"evidence_rows":[]}})
  self.assertEqual(bad["state"],"rejected")
 def test_hermes_is_only_deferred(self):
  result=StationAdapters().execute({"job_id":"job-001","action":"hermes_escalation.request","inputs":{}})
  self.assertEqual(result["state"],"waiting_for_founder")
 def test_review_reference_is_relative_only_for_safe_ids(self):
  self.assertEqual(review_reference("job-001"),"reviews/jobs/job-001"); self.assertIsNone(review_reference("../job"))
if __name__ == "__main__": unittest.main()
