"""HTTP boundary tests, including a short-lived local foreground server."""
from __future__ import annotations
import http.client, json, socket, sys, tempfile, threading, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.router import CockpitRouter
from src.server import make_server
from src.store import CockpitStore
CLAIMS={"actor_id":"founder-001","device_id":"glasses-001","actor_class":"internal_founder","source":"glasses"}
def request_payload(key):
 return {"contractVersion":"1.0.0","commandId":f"cmd-{key}","idempotencyKey":key,"actorId":"founder-001","actorClass":"internal_founder","source":"glasses","deviceId":"glasses-001","action":"discovery_brief.request","submittedAt":"2026-07-18T12:00:00Z","station":"discovery","target":{"resourceType":"opportunity","resourceId":"opp-001"},"stationRequest":{"requestId":"request-shared","requestedAt":"2026-07-18T12:00:00Z"}}
class ServerTests(unittest.TestCase):
 def test_job_status_reads_do_not_leak_station_request_reason(self):
  sentinel="SENTINEL_PRIVATE_STATION_REASON_DO_NOT_EXPOSE"
  with tempfile.TemporaryDirectory() as d:
   router=CockpitRouter(CockpitStore(Path(d)/"db.sqlite"),token="token",claims=CLAIMS,snapshot_root=d)
   server=make_server(router,host="127.0.0.1",port=0); thread=threading.Thread(target=server.serve_forever); thread.start()
   try:
    payload=request_payload("idem-reason"); payload["stationRequest"]["requestId"]="request-reason"; payload["stationRequest"]["reason"]=sentinel
    encoded=json.dumps(payload).encode(); conn=http.client.HTTPConnection("127.0.0.1",server.server_address[1],timeout=3)
    conn.request("POST","/v1/commands",body=encoded,headers={"Authorization":"Bearer token","Content-Length":str(len(encoded))})
    queued=conn.getresponse(); self.assertEqual(queued.status,202); job_id=json.loads(queued.read())["jobId"]
    public_store_view=router.store.get_job(job_id)
    self.assertNotIn(sentinel,json.dumps(public_store_view))
    conn.request("GET",f"/v1/jobs/{job_id}",headers={"Authorization":"Bearer token"})
    job=conn.getresponse(); self.assertEqual(job.status,200); body=json.loads(job.read())
    self.assertNotIn(sentinel,json.dumps(body)); self.assertEqual(body,{"jobId":job_id,"status":"queued"})
   finally:
    server.shutdown(); server.server_close(); thread.join(3)
   self.assertFalse(thread.is_alive())
 def test_paths_health_brief_json_limits_and_termination(self):
  with tempfile.TemporaryDirectory() as d:
   router=CockpitRouter(CockpitStore(Path(d)/"db.sqlite"),token="token",claims=CLAIMS,snapshot_root=d)
   server=make_server(router,host="127.0.0.1",port=0); thread=threading.Thread(target=server.serve_forever); thread.start()
   try:
    port=server.server_address[1]; conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
    conn.request("GET","/healthz"); res=conn.getresponse(); self.assertEqual(res.status,200); self.assertEqual(json.loads(res.read())["status"],"ok")
    conn.request("GET","/v1/brief",headers={"Authorization":"Bearer token"}); brief=conn.getresponse(); self.assertEqual(brief.status,200); self.assertEqual(set(json.loads(brief.read())), {"asOf","topFounderActions","stationHealth"})
    conn.request("GET","/v1/jobs/nope",headers={"Authorization":"Bearer token"}); missing=conn.getresponse(); self.assertEqual(missing.status,404); missing.read()
    conn.request("POST","/v1/commands",body=b"{bad",headers={"Authorization":"Bearer token","Content-Length":"4"}); malformed=conn.getresponse(); self.assertEqual(malformed.status,400); malformed.read()
    conn.request("POST","/v1/commands",body=b"x"*70000,headers={"Authorization":"Bearer token","Content-Length":"70000"}); oversized=conn.getresponse(); self.assertEqual(oversized.status,413); oversized.read()
    first=json.dumps(request_payload("idem-http-one")).encode(); conn.request("POST","/v1/commands",body=first,headers={"Authorization":"Bearer token","Content-Length":str(len(first))}); queued=conn.getresponse(); self.assertEqual(queued.status,202); queued.read()
    second=json.dumps(request_payload("idem-http-two")).encode(); conn.request("POST","/v1/commands",body=second,headers={"Authorization":"Bearer token","Content-Length":str(len(second))}); conflict=conn.getresponse(); self.assertEqual(conflict.status,409); self.assertEqual(json.loads(conflict.read())["status"],"rejected")
    raw=socket.create_connection(("127.0.0.1",port),timeout=3)
    raw.sendall(b"POST /v1/commands HTTP/1.1\r\nHost: localhost\r\nContent-Length: 2\r\n\r\n{}GET /healthz HTTP/1.1\r\nHost: localhost\r\n\r\n")
    chunks=[]
    while True:
     part=raw.recv(4096)
     if not part: break
     chunks.append(part)
    raw.close(); wire=b"".join(chunks)
    self.assertTrue(wire.startswith(b"HTTP/")); self.assertNotIn(b"\r\n\r\nHTTP/",wire); self.assertIn(b"Connection: close",wire)
    no_length=socket.create_connection(("127.0.0.1",port),timeout=3)
    no_length.sendall(b"POST /v1/commands HTTP/1.1\r\nHost: localhost\r\n\r\n{}")
    no_length_wire=no_length.recv(4096); no_length.close(); self.assertIn(b" 411 ", no_length_wire)
    conn.request("GET","/nope"); self.assertEqual(conn.getresponse().status,404)
   finally:
    server.shutdown(); server.server_close(); thread.join(3)
   self.assertFalse(thread.is_alive())
