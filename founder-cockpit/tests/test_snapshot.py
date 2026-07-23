"""Deterministic, read-only Founder Cockpit briefing tests."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.policy import DEFAULT_HIERARCHY, filter_external, parse_policy  # noqa: E402
from src.snapshot import ArtifactReadError, build_snapshot, rank_actions, rfc3339  # noqa: E402

NOW = datetime(2026, 7, 18, 12, 0, tzinfo=timezone.utc)


def write_json(root: Path, relative: str, payload: dict) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def context() -> dict:
    return {
        "valueHierarchy": [
            {"priority": 1, "dimension": "strategic_fit"},
            {"priority": 2, "dimension": "quality"},
            {"priority": 3, "dimension": "cost"},
            {"priority": 4, "dimension": "speed"},
        ],
        "visibilityPolicy": {"internalOnly": ["raw_prompts", "provider_costs", "internal_scores"]},
        "stationPolicies": {"report": {"freshnessHours": 168}},
    }


def metrics(generated_at: str = "2026-07-18T11:00:00Z") -> dict:
    return {
        "generatedAt": generated_at,
        "station": "station-1-find",
        "rollup": {"highFitRows": 2, "approvedRows": 0, "readyRows": 0},
        "runtime": {"latestRun": {"promotion_stage": "manual_account_review"}},
    }


class SnapshotTests(unittest.TestCase):
    def test_unittest_discovery_executes_snapshot_module(self) -> None:
        self.assertEqual(__name__, "test_snapshot")

    def test_rank_actions_uses_hierarchy_not_numeric_score(self) -> None:
        actions = [
            {"id": "speed", "strategic_fit": 0, "quality": 0, "cost": 0, "speed": 999},
            {"id": "cost", "strategic_fit": 0, "quality": 0, "cost": 1, "speed": 0},
            {"id": "quality", "strategic_fit": 0, "quality": 1, "cost": 0, "speed": 0},
            {"id": "fit", "strategic_fit": 1, "quality": 0, "cost": 0, "speed": 0},
        ]
        self.assertEqual(
            [action["id"] for action in rank_actions(actions)],
            ["fit", "quality", "cost", "speed"],
        )

    def test_stale_or_missing_evidence_is_honest_not_healthy_or_zero_approvals(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root, "strategic-context/examples/plinko-default-context.json", context())
            write_json(root, "stations/station-1-find/generated/latest-metrics.json", metrics("2026-07-01T00:00:00Z"))

            snapshot = build_snapshot(root, as_of=NOW)
            health = snapshot["stationHealth"][0]
            self.assertEqual(health["state"], "stale")
            self.assertIn("stale", health["summary"].lower())
            self.assertNotIn("approved", health["summary"].lower())
            self.assertEqual(snapshot["topFounderActions"][0]["state"], "stale")

            missing = build_snapshot(root / "does-not-exist", as_of=NOW)
            self.assertTrue(all(item["state"] == "unknown" for item in missing["stationHealth"]))
            self.assertTrue(all("unknown" in item["summary"].lower() for item in missing["stationHealth"]))
            self.assertNotIn("0 approvals", json.dumps(missing).lower())

    def test_serialized_snapshot_recursively_filters_governed_and_sensitive_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            governed = context()
            governed["visibilityPolicy"]["internalOnly"].append("private_field")
            governed["raw_prompts"] = "never render"
            governed["provider_costs"] = {"usd": 19}
            governed["tokenCount"] = 42
            governed["apiKey"] = "secret"
            governed["nested"] = {"internalOnly": "no", "private_field": "no", "safe": "yes"}
            write_json(root, "strategic-context/examples/plinko-default-context.json", governed)
            write_json(root, "stations/station-1-find/generated/latest-metrics.json", metrics())

            rendered = json.dumps(build_snapshot(root, as_of=NOW)).lower()
            for forbidden in ("raw_prompts", "provider_costs", "tokencount", "apikey", "internalonly", "private_field", "secret"):
                with self.subTest(forbidden=forbidden):
                    self.assertNotIn(forbidden, rendered)
            self.assertNotIn("yes", rendered)  # source-only nested data is not surfaced

    def test_actions_are_capped_freshness_annotated_and_stable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root, "strategic-context/examples/plinko-default-context.json", context())
            write_json(root, "stations/station-1-find/generated/latest-metrics.json", metrics())
            ledger = root / "station-runtime/handoff-ledger.jsonl"
            ledger.parent.mkdir(parents=True)
            ledger.write_text("\n".join(json.dumps(row) for row in [
                {"station": "propose", "status": "blocked", "updatedAt": "2026-07-18T11:30:00Z", "artifactId": "p-1"},
                {"station": "deliver", "status": "pending", "updatedAt": "2026-07-18T11:20:00Z", "artifactId": "d-1"},
                {"station": "onboard", "status": "pending", "updatedAt": "2026-07-18T11:10:00Z", "artifactId": "o-1"},
                {"station": "report", "status": "blocked", "updatedAt": "2026-07-18T11:00:00Z", "artifactId": "r-1"},
            ]), encoding="utf-8")

            first = build_snapshot(root, as_of=NOW)
            second = build_snapshot(root, as_of=NOW)
            self.assertEqual(first, second)
            actions = first["topFounderActions"]
            self.assertEqual(len(actions), 3)
            self.assertEqual(actions, sorted(actions, key=lambda item: item["rank"]))
            for action in actions:
                self.assertEqual(action["asOf"], "2026-07-18T12:00:00Z")
                self.assertEqual(action["sourceFreshness"]["state"], "fresh")
                self.assertTrue(action["sourceFreshness"]["source"].endswith(("latest-metrics.json", "handoff-ledger.jsonl")))

    def test_filter_external_redacts_separator_and_case_variants_recursively(self) -> None:
        policy = parse_policy({"visibilityPolicy": {"internalOnly": ["governed_field"]}}, "context.json", "available")
        source = {
            "raw_prompt": "secret", "RAW-PROMPT": "secret", "Provider_Cost": 2,
            "token_count": 3, "input_tokens": 4, "OUTPUT-TOKENS": 5,
            "nested": {"Governed-Field": "secret", "safe": "visible"},
            "records": [{"raw_prompt": "secret", "safe": "visible"}],
        }
        self.assertEqual(filter_external(source, policy), {"nested": {"safe": "visible"}, "records": [{"safe": "visible"}]})

    def test_malformed_policy_hierarchy_uses_unknown_default_without_duplicates(self) -> None:
        malformed = {"valueHierarchy": [
            {"priority": 1, "dimension": "speed"}, {"priority": "second", "dimension": "cost"},
            {"priority": None, "dimension": "quality"}, {"priority": 4, "dimension": "strategic_fit"},
            {"priority": 5, "dimension": "speed"},
        ]}
        policy = parse_policy(malformed, "context.json", "available")
        self.assertEqual(policy.hierarchy, DEFAULT_HIERARCHY)
        self.assertEqual(policy.source_state, "unknown")

    def test_policy_is_available_only_for_complete_canonical_hierarchy(self) -> None:
        invalid_contexts = {
            "missing": {},
            "malformed_list": {"valueHierarchy": "not-a-list"},
            "gapped_priorities": {"valueHierarchy": [
                {"priority": 1, "dimension": "strategic_fit"},
                {"priority": 2, "dimension": "quality"},
                {"priority": 3, "dimension": "cost"},
                {"priority": 5, "dimension": "speed"},
            ]},
            "mixed_priority_types": {"valueHierarchy": [
                {"priority": 1, "dimension": "strategic_fit"},
                {"priority": "2", "dimension": "quality"},
                {"priority": 3, "dimension": "cost"},
                {"priority": 4, "dimension": "speed"},
            ]},
            "noncanonical_priorities": {"valueHierarchy": [
                {"priority": 0, "dimension": "strategic_fit"},
                {"priority": 10, "dimension": "quality"},
                {"priority": 20, "dimension": "cost"},
                {"priority": 30, "dimension": "speed"},
            ]},
            "duplicate_dimension": {"valueHierarchy": [
                {"priority": 1, "dimension": "strategic_fit"},
                {"priority": 2, "dimension": "quality"},
                {"priority": 3, "dimension": "cost"},
                {"priority": 4, "dimension": "cost"},
            ]},
            "noncanonical_dimension": {"valueHierarchy": [
                {"priority": 1, "dimension": "strategic-fit"},
                {"priority": 2, "dimension": "quality"},
                {"priority": 3, "dimension": "cost"},
                {"priority": 4, "dimension": "speed"},
            ]},
        }
        for name, invalid_context in invalid_contexts.items():
            with self.subTest(name=name):
                policy = parse_policy(invalid_context, "context.json", "available")
                self.assertEqual(policy.hierarchy, DEFAULT_HIERARCHY)
                self.assertEqual(policy.source, "context.json")
                self.assertEqual(policy.source_state, "unknown")

        authoritative = parse_policy(context(), "context.json", "available")
        self.assertEqual(authoritative.hierarchy, DEFAULT_HIERARCHY)
        self.assertEqual(authoritative.source, "context.json")
        self.assertEqual(authoritative.source_state, "available")

    def test_rfc3339_rejects_non_rfc3339_datetime_forms(self) -> None:
        for timestamp in ("2026-07-18 11:00:00Z", "2026/07/18T11:00:00Z", "2026-W29-6T11:00:00Z", "2026-07-18X11:00:00Z"):
            with self.subTest(timestamp=timestamp):
                with self.assertRaises(ArtifactReadError):
                    rfc3339(timestamp)

    def test_future_evidence_is_unknown_not_fresh(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root, "strategic-context/examples/plinko-default-context.json", context())
            write_json(root, "stations/station-1-find/generated/latest-metrics.json", metrics("2026-07-18T13:00:00Z"))
            snapshot = build_snapshot(root, as_of=NOW)
            self.assertEqual(snapshot["stationHealth"][0]["state"], "unknown")
            self.assertEqual(snapshot["topFounderActions"][0]["state"], "unknown")
            self.assertIn("future", snapshot["stationHealth"][0]["sourceFreshness"]["detail"])

    def test_untrusted_ledger_station_is_not_reflected_in_external_action(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root, "strategic-context/examples/plinko-default-context.json", context())
            write_json(root, "stations/station-1-find/generated/latest-metrics.json", metrics())
            malicious_station = "<script>steal-private-data</script>"
            ledger = root / "station-runtime/handoff-ledger.jsonl"
            ledger.parent.mkdir(parents=True)
            ledger.write_text(json.dumps({"station": malicious_station, "status": "blocked", "updatedAt": "2026-07-18T11:30:00Z"}), encoding="utf-8")
            actions = build_snapshot(root, as_of=NOW)["topFounderActions"]
            action = next(item for item in actions if item["id"] == "blocked-handoff-unknown-station")
            self.assertEqual(action["summary"], "A ledger handoff is blocked; the source station is unrecognized.")
            self.assertNotIn(malicious_station, json.dumps(action))
