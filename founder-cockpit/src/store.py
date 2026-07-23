"""SQLite persistence for the local Founder Cockpit boundary; no dispatch capability."""
from __future__ import annotations
import json, os, re, sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

ALLOWED_QUEUE_ACTIONS = frozenset(("station1.run.request", "discovery_brief.request", "proposal_packet.request", "onboard_packet.request", "delivery_qa.request", "report.refresh.request", "hermes_escalation.request"))
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")

class IdempotencyConflict(ValueError): pass
class JobConflict(ValueError): """An external station request identifier is already bound to another command."""
def canonical(value: dict[str, Any]) -> str: return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
def digest(value: object) -> str: return sha256((value if isinstance(value, str) else canonical(value)).encode()).hexdigest()

class CockpitStore:
    """Connection-per-operation SQLite store with claimed job leases, never dispatch."""
    def __init__(self, path: str | Path):
        self.path = str(path)
        state_dir = Path(self.path).parent
        # A database belongs in a dedicated state directory.  Explicit modes avoid
        # depending on an ambient shell/systemd umask; directory privacy also covers
        # SQLite's WAL and shared-memory sidecars.
        state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(state_dir, 0o700)
        with self._connection() as db:
            os.chmod(self.path, 0o600)
            db.executescript("""
            CREATE TABLE IF NOT EXISTS commands (id INTEGER PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, payload_hash TEXT NOT NULL, command_id TEXT NOT NULL, response_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS founder_notes (id INTEGER PRIMARY KEY, command_id TEXT NOT NULL, note_id TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, note_text TEXT NOT NULL, recorded_at TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS station_requests (id INTEGER PRIMARY KEY, job_id TEXT NOT NULL UNIQUE, request_id TEXT UNIQUE, command_id TEXT NOT NULL, action TEXT NOT NULL DEFAULT 'legacy.unrecognized', station TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, request_json TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','no_qualified_results','waiting_for_founder','failed','rejected','draft')), result_json TEXT, claim_token TEXT, claimed_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS audit_events (id INTEGER PRIMARY KEY, outcome TEXT NOT NULL, action TEXT NOT NULL, command_id TEXT, metadata_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            """)
            # SQLite cannot relax an existing CHECK constraint in place. Preserve old
            # Task 3 rows before adding worker terminal states and lease columns.
            table_sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='station_requests'").fetchone()[0]
            if "succeeded" not in table_sql:
                db.execute("DROP INDEX IF EXISTS station_requests_request_id_unique")
                db.execute("ALTER TABLE station_requests RENAME TO station_requests_task3")
                db.execute("CREATE TABLE station_requests (id INTEGER PRIMARY KEY, job_id TEXT NOT NULL UNIQUE, request_id TEXT UNIQUE, command_id TEXT NOT NULL, action TEXT NOT NULL DEFAULT 'legacy.unrecognized', station TEXT NOT NULL, target_type TEXT NOT NULL, target_id TEXT NOT NULL, request_json TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','no_qualified_results','waiting_for_founder','failed','rejected','draft')), result_json TEXT, claim_token TEXT, claimed_at TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
                db.execute("INSERT INTO station_requests(id,job_id,request_id,command_id,action,station,target_type,target_id,request_json,status,result_json,created_at) SELECT id,job_id,request_id,command_id,CASE station WHEN 'station1' THEN 'station1.run.request' WHEN 'discovery' THEN 'discovery_brief.request' WHEN 'proposal' THEN 'proposal_packet.request' WHEN 'onboard' THEN 'onboard_packet.request' WHEN 'delivery' THEN 'delivery_qa.request' WHEN 'report' THEN 'report.refresh.request' WHEN 'hermes' THEN 'hermes_escalation.request' ELSE 'legacy.unrecognized' END,station,target_type,target_id,request_json,status,NULL,created_at FROM station_requests_task3")
                db.execute("DROP TABLE station_requests_task3")
            columns = {row[1] for row in db.execute("PRAGMA table_info(station_requests)")}
            for name, sql in (("request_id", "ALTER TABLE station_requests ADD COLUMN request_id TEXT"), ("action", "ALTER TABLE station_requests ADD COLUMN action TEXT NOT NULL DEFAULT 'legacy.unrecognized'"), ("result_json", "ALTER TABLE station_requests ADD COLUMN result_json TEXT"), ("claim_token", "ALTER TABLE station_requests ADD COLUMN claim_token TEXT"), ("claimed_at", "ALTER TABLE station_requests ADD COLUMN claimed_at TEXT")):
                if name not in columns: db.execute(sql)
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS station_requests_request_id_unique ON station_requests(request_id)")
    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db=sqlite3.connect(self.path, isolation_level=None, timeout=10); db.row_factory=sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL"); db.execute("PRAGMA busy_timeout=10000")
        try: yield db
        finally: db.close()
    def close(self) -> None: pass
    @staticmethod
    def _audit_in_transaction(db: sqlite3.Connection, outcome: str, action: str, command_id: str | None, metadata: dict[str, Any]) -> None:
        db.execute("INSERT INTO audit_events(outcome,action,command_id,metadata_json) VALUES(?,?,?,?)", (outcome, action, command_id, canonical(metadata)))
    def audit(self, outcome: str, action: str, command_id: str | None, metadata: dict[str, Any]) -> None:
        with self._connection() as db: self._audit_in_transaction(db, outcome, action, command_id, metadata)
    def save_queued(self, payload: dict[str, Any], response: dict[str, Any], kind: str) -> tuple[bool, dict[str, Any]]:
        if kind == "request" and payload.get("action") not in ALLOWED_QUEUE_ACTIONS: raise ValueError("unsafe queue action")
        key, hashed = payload["idempotencyKey"], digest(payload)
        with self._connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE"); row=db.execute("SELECT payload_hash,response_json FROM commands WHERE idempotency_key=?", (key,)).fetchone()
                if row:
                    if row["payload_hash"] != hashed: raise IdempotencyConflict()
                    self._audit_in_transaction(db, "duplicate", payload["action"], payload["commandId"], {"payloadHash":hashed}); db.execute("COMMIT"); return True, json.loads(row["response_json"])
                db.execute("INSERT INTO commands(idempotency_key,payload_hash,command_id,response_json) VALUES(?,?,?,?)", (key,hashed,payload["commandId"],canonical(response)))
                target=payload["target"]
                if kind == "note":
                    note=payload["founderNote"]; db.execute("INSERT INTO founder_notes(command_id,note_id,target_type,target_id,note_text,recorded_at) VALUES(?,?,?,?,?,?)", (payload["commandId"],note["noteId"],target["resourceType"],target["resourceId"],note["text"],note["recordedAt"]))
                else:
                    request=payload.get("stationRequest", {}); db.execute("INSERT INTO station_requests(job_id,request_id,command_id,action,station,target_type,target_id,request_json,status) VALUES(?,?,?,?,?,?,?,?,?)", (response["jobId"],request.get("requestId"),payload["commandId"],payload["action"],payload["station"],target["resourceType"],target["resourceId"],canonical(request),"queued"))
                self._audit_in_transaction(db,"accepted",payload["action"],payload["commandId"],{"payloadHash":hashed,"recordType":kind}); db.execute("COMMIT"); return False,response
            except sqlite3.IntegrityError as error:
                if db.in_transaction: db.execute("ROLLBACK")
                raise JobConflict() from error
            except Exception:
                if db.in_transaction: db.execute("ROLLBACK")
                raise
    @staticmethod
    def _redacted_request(request: dict[str, Any]) -> dict[str, Any]:
        """Prevent typed founder inputs from crossing a status/read API boundary."""
        public = dict(request)
        if "inputs" in public:
            public["inputs"] = {"redacted": True}
        return public
    def get_internal_job(self, job_id: str) -> dict[str, Any] | None:
        """Return a private worker record; never use this for an outward read."""
        with self._connection() as db:
            row=db.execute("SELECT job_id,command_id,action,station,status,request_json,result_json,claim_token,claimed_at,created_at FROM station_requests WHERE job_id=?", (job_id,)).fetchone()
            if not row: return None
            result=dict(row); result["request"]=self._redacted_request(json.loads(result.pop("request_json"))); result["result"]=json.loads(result.pop("result_json")) if result.get("result_json") else None; result.pop("result_json",None); return result
    def get_job(self, job_id: str) -> dict[str, Any] | None:
        """Return the allowlisted outward status projection, never stored request/result data.

        Job requests and worker results can contain founder-supplied free text.  This
        separate read path deliberately selects only lifecycle metadata required by
        job-status consumers so future request fields cannot be exposed by omission.
        """
        with self._connection() as db:
            row=db.execute("SELECT job_id,status FROM station_requests WHERE job_id=?", (job_id,)).fetchone()
            return {"jobId": row["job_id"], "status": row["status"]} if row else None
    def claim_queued_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE"); row=db.execute("SELECT job_id,command_id,action,station,request_json FROM station_requests WHERE job_id=? AND status='queued'", (job_id,)).fetchone()
            if not row: db.execute("COMMIT"); return None
            token, claimed_at=str(uuid4()),datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            if db.execute("UPDATE station_requests SET status='running',claim_token=?,claimed_at=? WHERE job_id=? AND status='queued'", (token,claimed_at,job_id)).rowcount != 1: db.execute("COMMIT"); return None
            self._audit_in_transaction(db,"job_transition","worker.lifecycle",row["command_id"],{"jobId":job_id,"from":"queued","to":"running","claimTokenHash":digest(token)}); db.execute("COMMIT")
            result=dict(row); result["request"]=json.loads(result.pop("request_json")); result.update(claim_token=token,claimed_at=claimed_at); return result
    def transition_job(self, job_id: str, expected: str, state: str, result: dict[str, Any], claim_token: str) -> bool:
        allowed={"succeeded","no_qualified_results","waiting_for_founder","failed","rejected"}
        if expected != "running" or state not in allowed: raise ValueError("invalid job transition")
        # This is a persistence boundary, not merely a worker safeguard: every
        # stored terminal result must truthfully describe the status being written.
        if not isinstance(result, dict) or result.get("state") != state:
            return False
        if state in {"succeeded", "no_qualified_results"}:
            artifact, content_hash = result.get("artifact"), result.get("contentHash")
            if (not isinstance(artifact, str) or not isinstance(content_hash, str)
                    or not _SHA256_HEX.fullmatch(content_hash)
                    or sha256(artifact.encode()).hexdigest() != content_hash):
                return False
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE"); row=db.execute("SELECT command_id FROM station_requests WHERE job_id=? AND status=? AND claim_token=?", (job_id,expected,claim_token)).fetchone()
            if not row: db.execute("COMMIT"); return False
            db.execute("UPDATE station_requests SET status=?,result_json=?,claim_token=NULL WHERE job_id=? AND status=? AND claim_token=?", (state,canonical(result),job_id,expected,claim_token)); self._audit_in_transaction(db,"job_transition","worker.lifecycle",row["command_id"],{"jobId":job_id,"from":expected,"to":state,"resultHash":digest(result)}); db.execute("COMMIT"); return True
    def recover_expired_jobs(self, lease_seconds: int = 900) -> int:
        if not isinstance(lease_seconds,int) or lease_seconds < 0: raise ValueError("lease_seconds must be a non-negative integer")
        cutoff=(datetime.now(timezone.utc)-timedelta(seconds=lease_seconds)).replace(microsecond=0).isoformat(); result={"state":"waiting_for_founder","hudText":"Worker lease expired; founder review required.","reason":"lease_expired"}
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE"); rows=db.execute("SELECT job_id,command_id FROM station_requests WHERE status='running' AND claimed_at <= ?", (cutoff,)).fetchall()
            for row in rows:
                db.execute("UPDATE station_requests SET status='waiting_for_founder',result_json=?,claim_token=NULL WHERE job_id=? AND status='running'", (canonical(result),row["job_id"])); self._audit_in_transaction(db,"lease_expired","worker.lifecycle",row["command_id"],{"jobId":row["job_id"],"from":"running","to":"waiting_for_founder","reason":"lease_expired"})
            db.execute("COMMIT"); return len(rows)
    def count(self, table: str) -> int:
        if table not in {"commands","founder_notes","station_requests","audit_events"}: raise ValueError("bad table")
        with self._connection() as db: return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    def audit_json(self) -> str:
        with self._connection() as db: return "\n".join(row[0] for row in db.execute("SELECT metadata_json FROM audit_events"))
