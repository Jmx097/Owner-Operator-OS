"""Governance policy parsing and defensive external-output filtering."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_HIERARCHY = ("strategic_fit", "quality", "cost", "speed")
# Normalize every spelling to alphanumeric characters before comparing.  This
# makes ``raw_prompt``, ``raw-prompt``, and ``RawPrompt`` equivalent.
DENYLIST = frozenset({
    "rawprompt", "rawprompts", "prompt", "prompts", "providercost", "providercosts",
    "costusd", "tokens", "tokencount", "inputtokens", "outputtokens", "apikey",
    "secret", "secrets", "password", "authorization", "internalonly", "private",
    "privatefield", "modeltraces", "prospectingmechanics",
})


@dataclass(frozen=True)
class BriefPolicy:
    hierarchy: tuple[str, ...]
    freshness_hours: int
    private_fields: frozenset[str]
    source: str
    source_state: str


def _normalise(name: object) -> str:
    return "".join(char for char in str(name).lower() if char.isalnum())


def _default_policy(source: str, private_fields: set[str] | None = None) -> BriefPolicy:
    return BriefPolicy(DEFAULT_HIERARCHY, 168, frozenset(private_fields or DENYLIST), source, "unknown")


def parse_policy(context: object, source: str, source_state: str) -> BriefPolicy:
    """Parse only a complete, typed default hierarchy; otherwise use unknown defaults.

    The briefing's public rank order is intentionally fixed.  A context file can
    supply freshness and governed field names, but malformed hierarchy metadata
    never changes ordering or makes the policy appear authoritative.
    """
    if not isinstance(context, Mapping):
        return _default_policy(source)

    private_fields = set(DENYLIST)
    visibility = context.get("visibilityPolicy", {})
    if isinstance(visibility, Mapping):
        internal = visibility.get("internalOnly", [])
        if isinstance(internal, list):
            private_fields.update(_normalise(value) for value in internal if isinstance(value, str))
        elif internal != []:
            return _default_policy(source, private_fields)
    elif visibility != {}:
        return _default_policy(source, private_fields)

    hierarchy_rows = context.get("valueHierarchy")
    if not isinstance(hierarchy_rows, list) or len(hierarchy_rows) != len(DEFAULT_HIERARCHY):
        return _default_policy(source, private_fields)
    parsed_rows: list[tuple[int, str]] = []
    for row in hierarchy_rows:
        if not isinstance(row, Mapping):
            return _default_policy(source, private_fields)
        priority, dimension = row.get("priority"), row.get("dimension")
        if isinstance(priority, bool) or not isinstance(priority, int) or not isinstance(dimension, str):
            return _default_policy(source, private_fields)
        parsed_rows.append((priority, dimension))
    parsed_rows.sort(key=lambda row: row[0])
    if {priority for priority, _ in parsed_rows} != set(range(1, len(DEFAULT_HIERARCHY) + 1)):
        return _default_policy(source, private_fields)
    if tuple(dimension for _, dimension in parsed_rows) != DEFAULT_HIERARCHY:
        return _default_policy(source, private_fields)

    report = context.get("stationPolicies", {})
    report_policy = report.get("report", {}) if isinstance(report, Mapping) else {}
    freshness = report_policy.get("freshnessHours", 168) if isinstance(report_policy, Mapping) else 168
    freshness_hours = freshness if isinstance(freshness, int) and not isinstance(freshness, bool) and freshness > 0 else 168
    return BriefPolicy(DEFAULT_HIERARCHY, freshness_hours, frozenset(private_fields), source, source_state)


def filter_external(value: Any, policy: BriefPolicy) -> Any:
    """Recursively remove governed/private fields without mutating source objects."""
    if isinstance(value, Mapping):
        return {
            str(key): filter_external(item, policy)
            for key, item in value.items()
            if _normalise(key) not in policy.private_fields
        }
    if isinstance(value, (list, tuple)):
        return [filter_external(item, policy) for item in value]
    return value
