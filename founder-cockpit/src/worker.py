"""Explicit one-shot governed worker; deliberately no polling loop or startup hook."""
from __future__ import annotations
import hashlib, re
from typing import Any
from .station_adapters import StationAdapters
from .store import ALLOWED_QUEUE_ACTIONS, CockpitStore

_FINAL = frozenset(("succeeded", "no_qualified_results", "waiting_for_founder", "failed", "rejected"))
_HASH = re.compile(r"^[0-9a-f]{64}$")

class GovernedWorker:
 __slots__=("store",)
 def __init__(self, store: CockpitStore):
  """Use the fixed queue-only adapter path; callers cannot inject executors."""
  self.store=store
 def run_once(self, job_id: str) -> dict[str, Any]:
  """Claim exactly one queued job; no daemon, retry, subprocess, or external execution."""
  claimed=self.store.claim_queued_job(job_id)
  if not claimed:
   existing=self.store.get_internal_job(job_id)
   if existing and existing["status"] in _FINAL and existing["result"] is not None: return existing["result"]
   return {"state":"waiting_for_founder","hudText":"Job is not queued for execution."}
  if claimed["action"] not in ALLOWED_QUEUE_ACTIONS:
   result={"state":"rejected","hudText":"Unsafe or unrecognized station action rejected."}
  else:
   request=claimed["request"]; job={"job_id":claimed["job_id"],"action":claimed["action"],"station":claimed["station"],"inputs":request.get("inputs",{})}
   try: result=StationAdapters.execute_queue_only(job)
   except Exception: result={"state":"failed","hudText":"Adapter failed without external dispatch."}
  result=self._validated_result(result)
  if not self.store.transition_job(job_id,"running",result["state"],result,claimed["claim_token"]):
   # The store is the integrity authority.  This second, conditional transition
   # cannot overwrite another worker's claim and never carries a rejected artifact.
   safe_failure={"state":"failed","hudText":"Result persistence validation failed; founder review required."}
   if self.store.transition_job(job_id,"running","failed",safe_failure,claimed["claim_token"]):
    return safe_failure
   return {"state":"waiting_for_founder","hudText":"Job claim changed; founder review required."}
  return result
 @staticmethod
 def _validated_result(result: Any) -> dict[str, Any]:
  if not isinstance(result,dict) or result.get("state") not in _FINAL:
   return {"state":"failed","hudText":"Adapter returned an invalid lifecycle state."}
  state=result["state"]
  if state in {"succeeded","no_qualified_results"}:
   artifact, content_hash=result.get("artifact"),result.get("contentHash")
   if not isinstance(artifact,str) or not isinstance(content_hash,str) or not _HASH.fullmatch(content_hash) or hashlib.sha256(artifact.encode()).hexdigest()!=content_hash:
    return {"state":"failed","hudText":"Artifact integrity validation failed."}
  return result
