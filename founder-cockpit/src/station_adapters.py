"""Queue-only station adapters.

This release has no execution component, runner injection, subprocess path, or
live-execution flag. A separately approved capability-bearing component would be
required before any station retrieval or script execution can exist.
"""
from __future__ import annotations
from collections.abc import Mapping
from typing import Any
from .review_links import review_reference

MAX_STATION1_EVIDENCE_ROWS = 50
_ALLOWED = frozenset((
    "station1.run.request", "discovery_brief.request", "proposal_packet.request",
    "onboard_packet.request", "delivery_qa.request", "report.refresh.request",
    "hermes_escalation.request",
))
_REQUIRED = {
 "discovery_brief.request": ("opportunity_context",),
 "proposal_packet.request": ("transcript", "founder_notes", "offer_framing", "client_name"),
 "onboard_packet.request": ("station2_context", "founder_notes", "client_name"),
 "delivery_qa.request": ("delivery_input", "strategic_context", "client_name"),
 "report.refresh.request": ("station2_context", "station3_context", "station4_context"),
}

def _score(row: Mapping[str, Any], key: str) -> int:
    try:
        return int(float(row.get(key) or 0))
    except (TypeError, ValueError):
        return 0

def _qualified_find_row(row: Mapping[str, Any]) -> tuple[bool, list[str]]:
    """Local copy of the Station 1 runtime evidence gate; no script is imported."""
    reasons: list[str] = []
    if str(row.get("source") or "").strip().lower() != "free_site_seed": reasons.append("source_not_direct_seed")
    if row.get("locality_bucket") not in {"sf_primary", "bay_area_secondary"}: reasons.append("outside_locality_policy")
    if _score(row, "technical_sale_score") < 70: reasons.append("technical_sales_evidence_below_70")
    if _score(row, "operational_drag_score") < 35: reasons.append("operational_drag_evidence_below_35")
    if _score(row, "data_confidence_score") < 60: reasons.append("data_confidence_below_60")
    if _score(row, "priority_score") < 65: reasons.append("priority_below_65")
    if not str(row.get("source_url") or "").strip(): reasons.append("missing_source_url")
    return not reasons, reasons

class StationAdapters:
    """Validate requests through a fixed, review-only queue implementation."""

    __slots__ = ()

    @staticmethod
    def execute_queue_only(job: dict[str, Any]) -> dict[str, Any]:
        """Return only queue-review states; accepts no caller-provided executor."""
        action, job_id = job.get("action"), str(job.get("job_id", ""))
        if action not in _ALLOWED:
            return {"state":"rejected", "hudText":"Unsafe or unrecognized station action rejected."}
        if action == "hermes_escalation.request":
            return {"state":"waiting_for_founder", "hudText":"Hermes escalation remains queue-only for a future governed worker.", "queuedFor":"future_hermes_worker"}
        inputs = job.get("inputs")
        if not isinstance(inputs, Mapping):
            return {"state":"waiting_for_founder", "hudText":"Waiting for founder: missing inputs.", "missingPrerequisites":["inputs"]}
        if action == "station1.run.request":
            gate = StationAdapters._station1_gate(inputs)
            if gate is not None: return gate
            return {"state":"waiting_for_founder", "hudText":"Station 1 is free-only by structure and queue-only: validated evidence awaits founder review.", "reviewReference":review_reference(job_id)}
        missing = sorted(key for key in _REQUIRED.get(action, ()) if key not in inputs or not inputs[key])
        if missing:
            return {"state":"waiting_for_founder", "hudText":"Waiting for founder: missing " + ", ".join(missing) + ".", "missingPrerequisites":missing}
        return {"state":"waiting_for_founder", "hudText":"Queue-only release: execution unavailable; founder review required.", "reviewReference":review_reference(job_id)}

    @staticmethod
    def execute(job: dict[str, Any]) -> dict[str, Any]:
        """Compatibility entry point for the same fixed queue-only implementation."""
        return StationAdapters.execute_queue_only(job)

    @staticmethod
    def _station1_gate(inputs: Mapping[str, Any]) -> dict[str, Any] | None:
        missing = [key for key in ("bounded", "evidence_count", "evidence_rows") if key not in inputs]
        if missing:
            return {"state":"waiting_for_founder", "hudText":"Waiting for founder: missing " + ", ".join(missing) + ".", "missingPrerequisites":missing}
        rows, declared = inputs["evidence_rows"], inputs["evidence_count"]
        if inputs["bounded"] is not True:
            return {"state":"rejected", "hudText":"Station 1 evidence must be explicitly bounded."}
        if not isinstance(rows, list) or not rows:
            return {"state":"rejected", "hudText":"Station 1 requires a non-empty evidence row list."}
        if not isinstance(declared, int) or isinstance(declared, bool) or declared != len(rows) or declared > MAX_STATION1_EVIDENCE_ROWS:
            return {"state":"rejected", "hudText":"Station 1 evidence count is invalid or exceeds the 50-row bound."}
        required_row_fields = ("source", "locality_bucket", "technical_sale_score", "operational_drag_score", "data_confidence_score", "priority_score", "source_url")
        for row in rows:
            if not isinstance(row, Mapping):
                return {"state":"rejected", "hudText":"Station 1 evidence rows must be mappings."}
            absent = [field for field in required_row_fields if field not in row]
            if absent:
                return {"state":"waiting_for_founder", "hudText":"Waiting for founder: missing " + ", ".join(absent) + ".", "missingPrerequisites": absent}
            accepted, _ = _qualified_find_row(row)
            if not accepted:
                return {"state":"rejected", "hudText":"Station 1 evidence does not meet the qualification gate."}
        return None
