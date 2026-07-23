"""Internal bridge contract: separate bearer, exact claims, bounded brief only."""
from __future__ import annotations
import http.client, json, sys, tempfile, threading, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from src.router import CockpitRouter
from src.server import make_server
from src.store import CockpitStore

CLAIMS={"actor_id":"founder-001","device_id":"glasses-001","actor_class":"internal_founder","source":"glasses"}
BRIDGE_CLAIMS={"actorId":"founder-bridge","deviceId":"glasses-bridge","actorClass":"internal_founder","source":"glasses"}

class BridgeContractTests(unittest.TestCase):
 def test_bridge_endpoint_is_separate_authenticated_and_bounded(self):
  with tempfile.TemporaryDirectory() as d:
   router=CockpitRouter(CockpitStore(Path(d)/"db.sqlite"), token="local-token", bridge_token="bridge-token", claims=CLAIMS, snapshot_root=d)
   server=make_server(router, port=0); thread=threading.Thread(target=server.serve_forever); thread.start()
   try:
    conn=http.client.HTTPConnection("127.0.0.1",server.server_address[1],timeout=3)
    def post(token, payload):
     raw=json.dumps(payload).encode(); conn.request("POST","/v1/glasses/commands",raw,{"Authorization":f"Bearer {token}","Content-Length":str(len(raw))}); response=conn.getresponse(); return response.status,json.loads(response.read())
    status,body=post("local-token",{"action":"brief.get","claims":BRIDGE_CLAIMS}); self.assertEqual(status,401); self.assertEqual(body,{"error":"authentication_required"})
    status,body=post("bridge-token",{"action":"station.status.get","claims":BRIDGE_CLAIMS}); self.assertEqual(status,403); self.assertEqual(body,{"error":"action_not_permitted"})
    status,body=post("bridge-token",{"action":"brief.get","claims":{**BRIDGE_CLAIMS,"actorClass":"founder"}}); self.assertEqual(status,403); self.assertEqual(body,{"error":"invalid_bridge_claims"})
    status,body=post("bridge-token",{"action":"brief.get","claims":BRIDGE_CLAIMS}); self.assertEqual(status,200); self.assertEqual(set(body),{"reply"}); self.assertTrue(body["reply"]); self.assertLessEqual(len(body["reply"]),2000)
    self.assertNotIn("/",body["reply"])
   finally:
    server.shutdown(); server.server_close(); thread.join(3)
    self.assertFalse(thread.is_alive())

 def test_external_bind_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   router=CockpitRouter(CockpitStore(Path(d)/"db.sqlite"), token="local", bridge_token="bridge", claims=CLAIMS, snapshot_root=d)
   with self.assertRaises(ValueError): make_server(router, host="0.0.0.0")
