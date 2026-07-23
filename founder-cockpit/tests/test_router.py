"""TDD coverage for bounded Founder Cockpit routing and persistence."""
from __future__ import annotations
import json, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from src.router import CockpitRouter
from src.store import CockpitStore

CLAIMS = {"actor_id":"founder-001", "device_id":"glasses-001", "actor_class":"internal_founder", "source":"glasses"}
def command(action="founder_note.record", key="idem-001"):
    d={"contractVersion":"1.0.0","commandId":"cmd-001","idempotencyKey":key,"actorId":"founder-001","actorClass":"internal_founder","source":"glasses","deviceId":"glasses-001","action":action,"submittedAt":"2026-07-18T12:00:00Z","target":{"resourceType":"candidate","resourceId":"candidate-001"}}
    if action == "founder_note.record": d["founderNote"]={"noteId":"note-001","recordedAt":"2026-07-18T12:00:00Z","text":"private note must never be echoed"}
    if action == "discovery_brief.request": d.update(station="discovery", target={"resourceType":"opportunity","resourceId":"opp-001"}, stationRequest={"requestId":"request-001","requestedAt":"2026-07-18T12:00:00Z"})
    return d
class RouterTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.db=Path(self.tmp.name)/"cockpit.sqlite3"
  self.router=CockpitRouter(CockpitStore(self.db), token="test-token", claims=CLAIMS, snapshot_root=self.tmp.name, review_url_hosts={"review.example"}, review_url_base="https://review.example/reviews")
 def tearDown(self): self.tmp.cleanup()
 def post(self, data, auth="Bearer test-token"): return self.router.command(data, auth)
 def test_bound_auth_and_note_append_idempotency_across_reopen(self):
  status, body=self.post(command()); self.assertEqual(status, 202); self.assertEqual(body["status"],"accepted"); self.assertNotIn("private note",json.dumps(body))
  status, duplicate=self.post(command()); self.assertEqual(status,200); self.assertEqual(duplicate,body)
  self.router=CockpitRouter(CockpitStore(self.db), token="test-token", claims=CLAIMS, snapshot_root=self.tmp.name)
  status, duplicate=self.post(command()); self.assertEqual(status,200); self.assertEqual(duplicate,body)
  self.assertEqual(self.router.store.count("founder_notes"),1); self.assertNotIn("private note", self.router.store.audit_json())
 def test_auth_and_claim_mismatch_rejected_and_audited(self):
  status,_=self.post(command(), "Bearer wrong"); self.assertEqual(status,401)
  bad=command(); bad["deviceId"]="other-device"; status, body=self.post(bad); self.assertEqual(status,403); self.assertEqual(body["status"],"rejected")
  self.assertGreaterEqual(self.router.store.count("audit_events"),2)
 def test_collision_and_unsafe_review_url_allowlist(self):
  self.assertEqual(self.post(command())[0],202)
  changed=command(); changed["founderNote"]["text"]="other"; status,_=self.post(changed); self.assertEqual(status,409)
  unsafe=command("outreach.send", "idem-unsafe"); status, body=self.post(unsafe); self.assertEqual(status,403); self.assertEqual(body["reviewUrl"],"https://review.example/reviews/cmd-001")
  r=CockpitRouter(CockpitStore(Path(self.tmp.name)/"b.db"), token="test-token", claims=CLAIMS, snapshot_root=self.tmp.name)
  status,body=r.command(unsafe,"Bearer test-token"); self.assertEqual(status,403); self.assertNotIn("reviewUrl",body)
 def test_station_queue_no_execution_and_read_only_actions(self):
  status,body=self.post(command("discovery_brief.request")); self.assertEqual(status,202); self.assertEqual(body["status"],"queued"); self.assertIn("jobId",body)
  self.assertEqual(self.router.store.count("station_requests"),1); self.assertEqual(self.router.store.get_job(body["jobId"])["status"],"queued")
  # Station 1 carries only explicitly bounded typed evidence and remains queue-only.
  station1=command("station1.run.request","idem-station1"); station1["station"]="station1"; station1["target"]["resourceType"]="station_run"; station1["stationRequest"]={"requestId":"request-station1","requestedAt":"2026-07-18T12:00:00Z","inputs":{"bounded":True,"evidence_count":1,"evidence_rows":[{"source":"free_site_seed","locality_bucket":"sf_primary","technical_sale_score":70,"operational_drag_score":35,"data_confidence_score":60,"priority_score":65,"source_url":"https://example.test/acme"}]}}
  status, station1_body=self.post(station1); self.assertEqual(status,202); self.assertEqual(station1_body["status"],"queued")
  read=command("brief.get","idem-read"); read.pop("target"); status, body=self.post(read); self.assertEqual(status,200); self.assertEqual(body["status"],"complete"); self.assertNotIn("brief", body); self.assertEqual(self.router.store.count("commands"),2)
 def test_claims_are_private_immutable_and_continue_to_bind_payloads(self):
  with self.assertRaises(AttributeError): _=self.router.claims
  with self.assertRaises(TypeError): self.router._claims["actor_id"]="attacker"
  bad=command(); bad["actorId"]="attacker"
  self.assertEqual(self.post(bad)[0],403)
 def test_concurrent_idempotency_is_atomic_and_diverse_notes_are_consistent(self):
  def same(_): return self.post(command())
  with ThreadPoolExecutor(max_workers=40) as workers:
   outcomes=list(workers.map(same, range(40)))
  self.assertTrue(all(status in {200,202} for status,_ in outcomes))
  self.assertEqual(self.router.store.count("commands"),1)
  self.assertEqual(self.router.store.count("founder_notes"),1)
  def distinct(index):
   payload=command(key=f"idem-many-{index:03d}"); payload["commandId"]=f"cmd-{index:03d}"; payload["founderNote"]["noteId"]=f"note-{index:03d}"
   return self.post(payload)
  with ThreadPoolExecutor(max_workers=40) as workers:
   outcomes=list(workers.map(distinct, range(40)))
  self.assertTrue(all(status==202 for status,_ in outcomes))
  self.assertEqual(self.router.store.count("commands"),41)
  self.assertEqual(self.router.store.count("founder_notes"),41)
 def test_station_request_id_conflict_is_controlled_without_partial_state(self):
  first_status,first_body=self.post(command("discovery_brief.request", "idem-one")); self.assertEqual(first_status,202)
  self.assertNotEqual(first_body["jobId"], "request-001")
  status,body=self.post(command("discovery_brief.request", "idem-two"))
  self.assertEqual(status,409); self.assertEqual(body["status"],"rejected")
  self.assertEqual(self.router.store.count("commands"),1)
  self.assertEqual(self.router.store.count("station_requests"),1)
