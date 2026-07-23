"""Bounded command policy. Structured contracts only; never executes station work."""
from __future__ import annotations

import hmac
from datetime import datetime, timezone
import re
from types import MappingProxyType
from typing import Any, Collection, Mapping
from uuid import uuid4

from contracts.validation import ContractValidationError, validate
from .store import CockpitStore, IdempotencyConflict, JobConflict, digest

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,127}$")
_READ_ACTIONS = {"brief.get", "station.status.get", "candidate.explain"}


class CockpitRouter:
    def __init__(self, store: CockpitStore, *, token: str, bridge_token: str | None = None, claims: Mapping[str, str], snapshot_root: str, review_url_hosts: Collection[str] | None = None, review_url_base: str | None = None):
        if not token:
            raise ValueError("a non-empty local authenticator token is required")
        if bridge_token is not None and not bridge_token:
            raise ValueError("bridge token must be non-empty when configured")
        required = {"actor_id", "device_id", "actor_class", "source"}
        if set(claims) != required or claims["actor_class"] != "internal_founder" or claims["source"] != "glasses":
            raise ValueError("immutable founder glasses claims required")
        self.store = store
        self._token = token
        # This distinct secret authenticates only the loopback bridge endpoint.
        # It is deliberately not interchangeable with the local API credential.
        self._bridge_token = bridge_token
        self._claims = MappingProxyType(dict(claims))
        self.snapshot_root = snapshot_root
        self.review_url_hosts = set(review_url_hosts or ())
        self.review_url_base = review_url_base.rstrip("/") if review_url_base else None

    def _audit(self, outcome: str, action: str, command_id: str | None, body: Any) -> None:
        self.store.audit(outcome, action, command_id, {"payloadHash": digest(body) if isinstance(body, dict) else None})

    def _response(self, command_id: Any, status: str, hud: str, **extra: Any) -> dict[str, Any]:
        result = {"contractVersion": "1.0.0", "commandId": command_id if isinstance(command_id, str) and _ID.fullmatch(command_id) else "cmd-rejected", "status": status, "hudText": hud}
        result.update(extra)
        validate("response", result, review_url_hosts=self.review_url_hosts)
        return result

    def is_authorized(self, authorization: str | None) -> bool:
        return isinstance(authorization, str) and authorization.startswith("Bearer ") and hmac.compare_digest(authorization[7:], self._token)

    def is_bridge_authorized(self, authorization: str | None) -> bool:
        return self._bridge_token is not None and isinstance(authorization, str) and authorization.startswith("Bearer ") and hmac.compare_digest(authorization[7:], self._bridge_token)

    def bridge_command(self, payload: Any, authorization: str | None) -> tuple[int, dict[str, Any]]:
        """Internal-only adapter; bridge claims are trusted *after* bridge auth."""
        if not self.is_bridge_authorized(authorization):
            return 401, {"error": "authentication_required"}
        if not isinstance(payload, dict) or set(payload) != {"action", "claims"}:
            return 400, {"error": "malformed_bridge_command"}
        claims = payload["claims"]
        required = {"actorId", "deviceId", "actorClass", "source"}
        if (not isinstance(claims, dict) or set(claims) != required or
                not isinstance(claims.get("actorId"), str) or not _ID.fullmatch(claims["actorId"]) or
                not isinstance(claims.get("deviceId"), str) or not _ID.fullmatch(claims["deviceId"]) or
                claims.get("actorClass") != "internal_founder" or claims.get("source") != "glasses"):
            return 403, {"error": "invalid_bridge_claims"}
        if payload["action"] != "brief.get":
            return 403, {"error": "action_not_permitted"}
        # Generate identifiers server-side, then validate the exact closed envelope.
        generated = f"cmd-{uuid4()}"
        envelope = {"contractVersion": "1.0.0", "commandId": generated,
                    "idempotencyKey": f"idem-{uuid4()}", **claims,
                    "action": "brief.get", "submittedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        validate("command", envelope)
        self._audit("accepted", "brief.get", generated, envelope)
        # The HTTP handler builds a redacted snapshot and turns it into HUD text.
        return 200, {"_bridgeBrief": True}

    def command(self, payload: Any, authorization: str | None) -> tuple[int, dict[str, Any]]:
        action = payload.get("action", "unknown") if isinstance(payload, dict) else "unknown"
        command_id = payload.get("commandId") if isinstance(payload, dict) else None
        if not self.is_authorized(authorization):
            self._audit("denied", action, command_id, payload)
            return 401, self._response(command_id, "rejected", "Authentication required.")
        if not isinstance(payload, dict):
            self._audit("denied", action, command_id, payload)
            return 400, self._response(command_id, "rejected", "Malformed command.")
        expected = {"actorId": self._claims["actor_id"], "deviceId": self._claims["device_id"], "actorClass": self._claims["actor_class"], "source": self._claims["source"]}
        if any(payload.get(key) != value for key, value in expected.items()):
            self._audit("denied", action, command_id, payload)
            return 403, self._response(command_id, "rejected", "Authenticated identity mismatch.")
        bound = dict(payload)
        bound.update(expected)
        try:
            validate("command", bound)
        except ContractValidationError as exc:
            extra: dict[str, str] = {}
            if str(exc).startswith("unsafe_action") and self.review_url_base and self.review_url_hosts:
                url = f"{self.review_url_base}/{command_id}"
                try:
                    self._response(command_id, "rejected", "Action requires review.", reviewUrl=url)
                    extra["reviewUrl"] = url
                except ContractValidationError:
                    pass
            self._audit("denied", action, command_id, bound)
            return 403, self._response(command_id, "rejected", "Action not permitted.", **extra)
        if action in _READ_ACTIONS:
            self._audit("accepted", action, command_id, bound)
            # The command response remains exactly the published response contract.
            return 200, self._response(command_id, "complete", "Brief ready." if action == "brief.get" else "Read-only result ready.")
        if action == "founder_note.record":
            response = self._response(command_id, "accepted", "Founder note recorded.")
            kind = "note"
        else:
            # Never use an untrusted caller requestId as the permanent job id.
            response = self._response(command_id, "queued", "Station request queued; no execution started.", jobId=f"job-{uuid4()}", riskClass="medium")
            kind = "request"
        try:
            duplicate, saved = self.store.save_queued(bound, response, kind)
        except IdempotencyConflict:
            self._audit("denied", action, command_id, bound)
            return 409, self._response(command_id, "rejected", "Idempotency key conflicts with another command.")
        except JobConflict:
            self._audit("denied", action, command_id, bound)
            return 409, self._response(command_id, "rejected", "Station request conflicts with an existing job.")
        return (200 if duplicate else 202), saved
