"""Static safety checks for prepare-only deployment artifacts."""
from __future__ import annotations
import ast, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class DeploymentArtifactTests(unittest.TestCase):
 def read(self,p): return (ROOT/p).read_text()
 def test_service_uses_real_local_entrypoint_and_environment_secrets(self):
  t=self.read("deploy/plinko-founder-cockpit.service.example")
  for s in ("EnvironmentFile=<FOUNDER_COCKPIT_ENV_FILE>","-m src.server","--host 127.0.0.1","--port 4320","User=<FOUNDER_COCKPIT_USER>"): self.assertIn(s,t)
  self.assertNotIn("FOUNDER_COCKPIT_BRIDGE_TOKEN=",t)
  for s in ("UMask=0077", "StateDirectory=<FOUNDER_COCKPIT_STATE_DIRECTORY_NAME>", "StateDirectoryMode=0700"): self.assertIn(s,t)
 def test_python_dependencies_are_reproducible(self):
  requirements=self.read("requirements.txt").splitlines()
  self.assertIn("jsonschema==4.10.3",requirements)
 def test_nginx_exposes_bridge_not_cockpit_and_has_http_zones(self):
  t=self.read("deploy/nginx-glasses.conf.example"); z=self.read("deploy/nginx-glasses-zones.conf.example")
  self.assertIn("/v1/health",t); self.assertIn("127.0.0.1:8787",t); self.assertIn("location ^~ /v0/ { return 404; }",t); self.assertNotIn("4320",t); self.assertNotIn("$proxy_add_x_forwarded_for",t)
  self.assertIn("limit_req_zone $binary_remote_addr",z); self.assertIn("limit_conn_zone $binary_remote_addr",z); self.assertIn("http{}",z)
 def test_verifier_is_read_only_and_fails_on_nginx_or_status(self):
  t=self.read("scripts/verify_deployment.sh")
  for s in ("nginx -t", "return \"$failed\"", "8787", "4320", "/v1/health", "/healthz", "--local-contract", "[ \"$status\" = \"$expected\" ]"): self.assertIn(s,t)
  self.assertNotRegex(t,r"systemctl\s+(enable|start|restart|reload|daemon-reload)")
 def test_local_contract_mode_is_offline_and_checks_only_cockpit_loopback_contract(self):
  import subprocess
  result=subprocess.run([str(ROOT/"scripts/verify_deployment.sh"), "--local-contract"],cwd=ROOT,text=True,capture_output=True,check=False)
  self.assertEqual(result.returncode,0, result.stderr)
  self.assertIn("127.0.0.1:4320/healthz",result.stdout)
  self.assertNotIn("8787",result.stdout)
 def test_load_check_is_guarded_and_health_only(self):
  t=self.read("scripts/load_check.py"); ast.parse(t)
  for s in ("--execute","--allowlist-file","--allow-public","glasses.example.com","/v1/health"): self.assertIn(s,t)
 def test_runbook_has_approval_and_secret_identity_prerequisite(self):
  t=self.read("docs/launch-checklist.md")
  for s in ("Operator approval","0600","non-root service identities","daemon-reload","enable","restart","reload nginx"): self.assertIn(s,t)
if __name__=="__main__": unittest.main()
