"""Read-only deterministic briefing snapshot built from local authoritative artifacts.

This module never calls a service and intentionally does not consume rendered visualizer HTML.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .models import FounderAction, SourceFreshness
from .policy import BriefPolicy, filter_external, parse_policy

STATIONS = (
    ("station-1-find", "Find"), ("station-2-propose", "Propose"),
    ("station-3-onboard", "Onboard"), ("station-4-deliver", "Deliver"),
    ("station-5-report", "Report"),
)
STATION_LABELS = dict(STATIONS)
METRICS = "stations/station-1-find/generated/latest-metrics.json"
LEDGER = "station-runtime/handoff-ledger.jsonl"
CONTEXT = "strategic-context/examples/plinko-default-context.json"


class ArtifactReadError(ValueError):
    """An artifact exists but cannot be used as trustworthy structured evidence."""


def rfc3339(value: object) -> datetime:
    if not isinstance(value, str) or not value:
        raise ArtifactReadError("missing RFC3339 timestamp")
    # datetime.fromisoformat accepts useful-but-non-RFC3339 forms (space/X
    # separators and ISO week dates), so validate the wire format first.
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value):
        raise ArtifactReadError("invalid RFC3339 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ArtifactReadError("invalid RFC3339 timestamp") from exc
    if parsed.tzinfo is None:
        raise ArtifactReadError("RFC3339 timestamp requires timezone")
    return parsed.astimezone(timezone.utc)


def _stamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str]:
    if not path.is_file():
        return None, "unknown"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, "invalid"
    return (value, "available") if isinstance(value, dict) else (None, "invalid")


def _freshness(source: str, timestamp: object, as_of: datetime, threshold: int, source_state: str) -> SourceFreshness:
    if source_state != "available":
        detail = "source evidence unavailable" if source_state == "unknown" else "source evidence is invalid"
        return SourceFreshness(source, "unknown", None, None, detail)
    try:
        observed = rfc3339(timestamp)
    except ArtifactReadError:
        return SourceFreshness(source, "unknown", None, None, "source timestamp unavailable")
    if observed > as_of:
        return SourceFreshness(source, "unknown", _stamp(observed), None, "source timestamp is in the future")
    age = (as_of - observed).total_seconds() / 3600
    state = "fresh" if age <= threshold else "stale"
    return SourceFreshness(source, state, _stamp(observed), round(age, 3), f"evidence is {state}")


def _read_ledger(path: Path) -> tuple[list[dict[str, Any]], str]:
    if not path.is_file():
        return [], "unknown"
    entries: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ArtifactReadError("ledger record is not an object")
            entries.append(value)
    except (OSError, json.JSONDecodeError, ArtifactReadError):
        return [], "invalid"
    return entries, "available"


def rank_actions(actions: Iterable[Any], hierarchy: tuple[str, ...] = ("strategic_fit", "quality", "cost", "speed")) -> list[Any]:
    """Rank lexicographically by policy values, using id as a deterministic tie-breaker."""
    return sorted(actions, key=lambda action: tuple([-int(action.get(key, 0)) for key in hierarchy] + [str(action.get("id", ""))]))


def _action_sort(policy: BriefPolicy, actions: list[FounderAction]) -> list[FounderAction]:
    return sorted(actions, key=lambda action: tuple([-getattr(action, key, 0) for key in policy.hierarchy] + [action.id]))


def _health(station: str, title: str, freshness: SourceFreshness | None) -> dict[str, Any]:
    if freshness is None:
        return {"station": station, "name": title, "state": "unknown", "summary": "Unknown — no authoritative source evidence is configured.", "sourceFreshness": None}
    if freshness.state == "fresh":
        summary = "Fresh source evidence is available; this is not an execution-health claim."
    elif freshness.state == "stale":
        summary = "Stale source evidence requires review; current operational state is unknown."
    else:
        summary = "Unknown — source evidence is unavailable or invalid."
    return {"station": station, "name": title, "state": freshness.state, "summary": summary, "sourceFreshness": freshness.to_dict()}


def build_snapshot(root: str | Path, *, as_of: datetime | None = None) -> dict[str, Any]:
    """Build a pure snapshot. `as_of` makes tests/replays deterministic."""
    base = Path(root).resolve()
    now = (as_of or datetime.now(timezone.utc)).astimezone(timezone.utc)
    context_path, metrics_path, ledger_path = base / CONTEXT, base / METRICS, base / LEDGER
    context, context_state = _read_json(context_path)
    policy = parse_policy(context, _relative(base, context_path), context_state)
    metrics, metrics_state = _read_json(metrics_path)
    metrics_time = metrics.get("generatedAt") if metrics else None
    metrics_freshness = _freshness(_relative(base, metrics_path), metrics_time, now, policy.freshness_hours, metrics_state)
    ledger, ledger_state = _read_ledger(ledger_path)

    actions: list[FounderAction] = []
    if metrics_freshness.state in {"stale", "unknown"}:
        actions.append(FounderAction("verify-find-evidence", "Verify Find evidence freshness", metrics_freshness.state,
            "Find evidence is stale or unknown; do not infer review or approval state.", _stamp(now), metrics_freshness, strategic_fit=4))
    elif metrics:
        rollup = metrics.get("rollup")
        runtime = metrics.get("runtime")
        latest = runtime.get("latestRun") if isinstance(runtime, Mapping) else None
        stage = latest.get("promotion_stage") if isinstance(latest, Mapping) else None
        high_fit = rollup.get("highFitRows") if isinstance(rollup, Mapping) else None
        if stage == "manual_account_review" and isinstance(high_fit, int) and high_fit > 0:
            actions.append(FounderAction("review-find-packet", "Review generated Find packet", "pending_review",
                "Generated evidence indicates manual account review before contact research.", _stamp(now), metrics_freshness, strategic_fit=4, quality=2))

    for entry in ledger:
        station = entry.get("station")
        status = str(entry.get("status", entry.get("state", ""))).lower()
        timestamp = entry.get("updatedAt", entry.get("timestamp", entry.get("occurredAt")))
        if not isinstance(station, str) or status not in {"pending", "blocked"}:
            continue
        freshness = _freshness(_relative(base, ledger_path), timestamp, now, policy.freshness_hours, ledger_state)
        if freshness.state == "unknown":
            continue
        station_label = STATION_LABELS.get(station)
        if station_label is None:
            action_id = f"{status}-handoff-unknown-station"
            title = "Resolve blocked handoff" if status == "blocked" else "Review pending handoff"
            summary = f"A ledger handoff is {status}; the source station is unrecognized."
        else:
            action_id = f"{status}-handoff-{station}"
            title = f"Resolve blocked {station_label} handoff" if status == "blocked" else f"Review pending {station_label} handoff"
            summary = f"The {station_label} handoff is {status} according to the ledger."
        actions.append(FounderAction(action_id, title, status, summary, _stamp(now), freshness,
            strategic_fit=3 if status == "blocked" else 2, quality=3 if status == "blocked" else 2, speed=1))

    ordered = _action_sort(policy, actions)[:3]
    health = []
    for station, name in STATIONS:
        health.append(_health(station, name, metrics_freshness if station == "station-1-find" else None))
    result = {
        "asOf": _stamp(now),
        "policy": {"hierarchy": list(policy.hierarchy), "source": policy.source, "state": policy.source_state,
                   "defaultUsed": policy.source_state != "available"},
        "topFounderActions": [action.to_dict(rank) for rank, action in enumerate(ordered, 1)],
        "stationHealth": health,
    }
    return filter_external(result, policy)
