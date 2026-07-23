"""Local-only stdlib HTTP adapter. This module does not auto-start a service."""
from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from contracts.validation import validate
from .router import CockpitRouter
from .snapshot import build_snapshot
from .store import CockpitStore

MAX_BODY_BYTES = 65536


def _compact_brief(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Expose only a bounded projection of the already-redacted snapshot."""
    result = {
        "asOf": snapshot["asOf"],
        "topFounderActions": [
            {key: action[key] for key in ("rank", "id", "title", "state", "summary")}
            for action in snapshot["topFounderActions"]
        ],
        "stationHealth": [
            {key: health[key] for key in ("station", "name", "state", "summary")}
            for health in snapshot["stationHealth"]
        ],
    }
    validate("brief", result)
    return result


def _hud_reply(snapshot: dict[str, Any]) -> dict[str, str]:
    """One bounded field for the strict bridge parser; no source paths are exposed."""
    actions = snapshot.get("topFounderActions", [])
    title = actions[0].get("title", "No founder actions.") if actions else "No founder actions."
    title = " ".join(str(title).replace("/", " ").split())[:300]
    return {"reply": f"Brief: {title}"[:2000]}


def make_server(router: CockpitRouter, host: str = "127.0.0.1", port: int = 4320) -> ThreadingHTTPServer:
    if host != "127.0.0.1":
        raise ValueError("Founder Cockpit is local-only and must bind 127.0.0.1")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass  # no tokens, bodies, or notes in logs

        def send(self, status: int, body: dict[str, Any], *, close: bool = False) -> None:
            raw = json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if close:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/healthz":
                self.send(200, {"status": "ok"})
                return
            known = self.path == "/v1/brief" or (self.path.startswith("/v1/jobs/") and self.path.count("/") == 3)
            if not known:
                self.send(404, {"error": "not_found"})
                return
            if not router.is_authorized(self.headers.get("Authorization")):
                self.send(401, {"error": "authentication_required"})
                return
            if self.path == "/v1/brief":
                self.send(200, _compact_brief(build_snapshot(router.snapshot_root)))
                return
            # Status is an outward read boundary.  Do not serialize the internal
            # job record because station request reasons/results may contain free text.
            job = router.store.get_job(self.path.rsplit("/", 1)[1])
            self.send(200, job) if job else self.send(404, {"error": "not_found"})

        def do_POST(self) -> None:
            # Closing every POST response prevents unread/trailing bytes from being
            # interpreted as a subsequent pipelined request on this connection.
            if self.path not in {"/v1/commands", "/v1/glasses/commands"}:
                self.send(404, {"error": "not_found"}, close=True)
                return
            if self.headers.get("Transfer-Encoding"):
                self.send(400, {"error": "invalid_framing"}, close=True)
                return
            lengths = self.headers.get_all("Content-Length", [])
            if not lengths:
                self.send(411, {"error": "length_required"}, close=True)
                return
            if len(lengths) != 1 or not lengths[0].isdigit():
                self.send(400, {"error": "invalid_length"}, close=True)
                return
            length = int(lengths[0])
            if length > MAX_BODY_BYTES:
                self.send(413, {"error": "body_too_large"}, close=True)
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                self.send(400, {"error": "incomplete_body"}, close=True)
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.send(400, {"error": "malformed_json"}, close=True)
                return
            if self.path == "/v1/glasses/commands":
                status, body = router.bridge_command(payload, self.headers.get("Authorization"))
                if status == 200:
                    body = _hud_reply(build_snapshot(router.snapshot_root))
            else:
                status, body = router.command(payload, self.headers.get("Authorization"))
            self.send(status, body, close=True)

    return ThreadingHTTPServer((host, port), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-only Founder Cockpit server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4320)
    parser.add_argument("--database-path", default=os.environ.get("FOUNDER_COCKPIT_DATABASE_PATH"))
    parser.add_argument("--bridge-token", default=os.environ.get("FOUNDER_COCKPIT_BRIDGE_TOKEN"))
    parser.add_argument("--local-token", default=os.environ.get("FOUNDER_COCKPIT_LOCAL_TOKEN"))
    parser.add_argument("--actor-id", default=os.environ.get("FOUNDER_COCKPIT_ACTOR_ID", "founder-001"))
    parser.add_argument("--device-id", default=os.environ.get("FOUNDER_COCKPIT_DEVICE_ID", "glasses-001"))
    parser.add_argument("--snapshot-root", default=os.environ.get("FOUNDER_COCKPIT_SNAPSHOT_ROOT", "."))
    args = parser.parse_args(argv)
    if args.host != "127.0.0.1":
        parser.error("--host must be 127.0.0.1")
    if not args.database_path or not args.bridge_token or not args.local_token:
        parser.error("database path, bridge token, and local token are required (use EnvironmentFile variables)")
    router = CockpitRouter(CockpitStore(args.database_path), token=args.local_token, bridge_token=args.bridge_token,
        claims={"actor_id": args.actor_id, "device_id": args.device_id, "actor_class": "internal_founder", "source": "glasses"}, snapshot_root=args.snapshot_root)
    server = make_server(router, args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
