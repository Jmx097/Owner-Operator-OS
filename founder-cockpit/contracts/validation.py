"""Closed, portable validation for Founder Cockpit contract payloads.

This module deliberately contains no network, persistence, station, or Mission Control API
integration. It classifies forbidden action attempts before schema validation so callers can
safely distinguish a known unsafe request from an unknown protocol action.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Collection
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker, RefResolver


class ContractValidationError(ValueError):
    """A validation failure whose message starts with a stable error category."""


_ROOT = Path(__file__).resolve().parent
_SCHEMA_FILES = {
    "command": "founder-cockpit-command.schema.json",
    "response": "founder-cockpit-response.schema.json",
    "brief": "founder-cockpit-brief.schema.json",
    "founder_note": "founder-note.schema.json",
    "station_request": "station-request.schema.json",
}
_UNSAFE_ACTIONS = frozenset({
    "outreach.send", "approval.decide", "policy.update", "paid_action.run",
})
_ALLOWED_ACTIONS = frozenset({
    "brief.get", "station.status.get", "candidate.explain", "founder_note.record",
    "station1.run.request", "discovery_brief.request", "proposal_packet.request",
    "onboard_packet.request", "delivery_qa.request", "report.refresh.request",
    "hermes_escalation.request",
})
_ACTION_PAYLOADS = {
    "brief.get": frozenset(),
    "station.status.get": frozenset({"station"}),
    "candidate.explain": frozenset({"target"}),
    "founder_note.record": frozenset({"target", "founderNote"}),
    "station1.run.request": frozenset({"station", "target", "stationRequest"}),
    "discovery_brief.request": frozenset({"station", "target", "stationRequest"}),
    "proposal_packet.request": frozenset({"station", "target", "stationRequest"}),
    "onboard_packet.request": frozenset({"station", "target", "stationRequest"}),
    "delivery_qa.request": frozenset({"station", "target", "stationRequest"}),
    "report.refresh.request": frozenset({"station", "target", "stationRequest"}),
    "hermes_escalation.request": frozenset({"station", "target", "stationRequest"}),
}
_ACTION_STATIONS = {
    "station1.run.request": "station1",
    "discovery_brief.request": "discovery",
    "proposal_packet.request": "proposal",
    "onboard_packet.request": "onboard",
    "delivery_qa.request": "delivery",
    "report.refresh.request": "report",
    "hermes_escalation.request": "hermes",
}
_ACTION_TARGET_TYPES = {
    "candidate.explain": "candidate",
    "station1.run.request": "station_run",
    "discovery_brief.request": "opportunity",
    "proposal_packet.request": "proposal",
    "onboard_packet.request": "client",
    "delivery_qa.request": "delivery",
    "report.refresh.request": "report",
    "hermes_escalation.request": "escalation",
}
_ACTION_FIELDS = frozenset({"station", "target", "founderNote", "stationRequest"})
_STATION_INPUT_FIELDS = {
    "station1.run.request": frozenset({"bounded", "evidence_count", "evidence_rows"}),
    "discovery_brief.request": frozenset({"opportunity_context"}),
    "proposal_packet.request": frozenset({"transcript", "founder_notes", "offer_framing", "client_name"}),
    "onboard_packet.request": frozenset({"station2_context", "founder_notes", "client_name"}),
    "delivery_qa.request": frozenset({"delivery_input", "strategic_context", "client_name"}),
    "report.refresh.request": frozenset({"station2_context", "station3_context", "station4_context"}),
    "hermes_escalation.request": frozenset(),
}


def _validate_station_inputs(action: str, value: dict[str, Any]) -> None:
    """Bind optional structured data to exactly one queue-only action shape."""
    if action not in _STATION_INPUT_FIELDS:
        return
    request = value.get("stationRequest")
    if not isinstance(request, dict) or "inputs" not in request:
        if action == "station1.run.request":
            raise ContractValidationError("invalid_command: station1.run.request requires stationRequest inputs")
        return
    inputs = request["inputs"]
    expected = _STATION_INPUT_FIELDS[action]
    if not isinstance(inputs, dict) or set(inputs) != expected:
        raise ContractValidationError(f"invalid_command: {action} inputs must use its typed allowlist")


def _validate_command_payload(action: str, value: dict[str, Any]) -> None:
    """Make action-to-payload mapping closed before downstream consumers use it."""
    expected_fields = _ACTION_PAYLOADS[action]
    present_fields = _ACTION_FIELDS.intersection(value)
    unexpected = present_fields - expected_fields
    missing = expected_fields - present_fields
    if unexpected:
        raise ContractValidationError(
            f"invalid_command: {action} cannot include {sorted(unexpected)[0]}"
        )
    if missing:
        raise ContractValidationError(
            f"invalid_command: {action} requires {sorted(missing)[0]}"
        )
    expected_station = _ACTION_STATIONS.get(action)
    if expected_station is not None and value.get("station") != expected_station:
        raise ContractValidationError(
            f"invalid_command: {action} requires station {expected_station}"
        )
    expected_target_type = _ACTION_TARGET_TYPES.get(action)
    if expected_target_type is not None:
        target = value.get("target")
        if not isinstance(target, dict) or target.get("resourceType") != expected_target_type:
            raise ContractValidationError(
                f"invalid_command: {action} requires target resourceType {expected_target_type}"
            )
    _validate_station_inputs(action, value)


def _validate_review_url(value: Any, allowed_hosts: Collection[str] | None) -> None:
    """Require a render-safe HTTPS review URL bound to a configured hostname."""
    if not isinstance(value, str):
        return
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
        invalid_port = parsed.port  # Access validates malformed ports.
    except ValueError as error:
        raise ContractValidationError("invalid_review_url: malformed URL") from error
    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise ContractValidationError(
            "invalid_review_url: must be HTTPS without credentials or fragment"
        )
    if invalid_port is not None and not 0 < invalid_port <= 65535:
        raise ContractValidationError("invalid_review_url: malformed URL")
    normalized_hosts = {
        host.lower() for host in allowed_hosts or ()
        if isinstance(host, str) and host
    }
    if not normalized_hosts:
        raise ContractValidationError("invalid_review_url: hostname allowlist is required")
    if hostname.lower() not in normalized_hosts:
        raise ContractValidationError("invalid_review_url: hostname is not allowed")


def _schemas() -> dict[str, dict[str, Any]]:
    return {
        name: json.loads((_ROOT / filename).read_text(encoding="utf-8"))
        for name, filename in _SCHEMA_FILES.items()
    }


_SCHEMAS = _schemas()
_SCHEMA_STORE = {schema["$id"]: schema for schema in _SCHEMAS.values()}


def _validator(name: str) -> Draft202012Validator:
    schema = _SCHEMAS[name]
    resolver = RefResolver(base_uri=schema["$id"], referrer=schema, store=_SCHEMA_STORE)
    return Draft202012Validator(schema, resolver=resolver, format_checker=FormatChecker())


def _validate_timestamps(value: Any) -> None:
    """Enforce RFC 3339-style timestamps even on jsonschema versions treating format as annotation."""
    if not isinstance(value, dict):
        return
    for key, timestamp in value.items():
        if key.endswith("At") and isinstance(timestamp, str):
            normalized = timestamp.replace("Z", "+00:00")
            if "T" not in timestamp or not (timestamp.endswith("Z") or "+" in timestamp[10:] or "-" in timestamp[10:]):
                raise ContractValidationError(f"invalid_timestamp: {key} must be an RFC 3339 date-time")
            try:
                datetime.fromisoformat(normalized)
            except ValueError as error:
                raise ContractValidationError(f"invalid_timestamp: {key} must be an RFC 3339 date-time") from error


def validate(
    name: str,
    value: Any,
    *,
    review_url_hosts: Collection[str] | None = None,
) -> None:
    """Validate one closed payload and raise a categorized portable error on failure.

    ``review_url_hosts`` is required and must be a non-empty configured hostname
    allowlist when a response includes ``reviewUrl``. Responses without ``reviewUrl``
    need no allowlist; the portable schema deliberately does not embed a deployment hostname.
    """
    if name not in _SCHEMAS:
        raise ContractValidationError("invalid_contract: unknown contract name")
    if name == "command":
        if not isinstance(value, dict):
            raise ContractValidationError("invalid_command: command must be an object")
        action = value.get("action")
        if action in _UNSAFE_ACTIONS:
            raise ContractValidationError(f"unsafe_action: {action} is explicitly prohibited")
        if action not in _ALLOWED_ACTIONS:
            raise ContractValidationError(f"invalid_action: {action!r} is not in the closed action registry")
        _validate_command_payload(action, value)
    if name == "response" and isinstance(value, dict) and "reviewUrl" in value:
        _validate_review_url(value["reviewUrl"], review_url_hosts)
    _validate_timestamps(value)
    errors = sorted(_validator(name).iter_errors(value), key=lambda error: (list(error.absolute_path), error.message))
    if errors:
        error = errors[0]
        location = ".".join(str(part) for part in error.absolute_path)
        suffix = f" at {location}" if location else ""
        raise ContractValidationError(f"invalid_{name}: {error.message}{suffix}")
