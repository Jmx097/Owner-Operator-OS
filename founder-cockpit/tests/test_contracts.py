"""Protocol tests for the closed Founder Cockpit contracts."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator, RefResolver  # noqa: E402

from contracts.validation import ContractValidationError, validate  # noqa: E402


def command(action: str = "candidate.explain") -> dict:
    value = {
        "contractVersion": "1.0.0",
        "commandId": "cmd-001",
        "idempotencyKey": "idem-001",
        "actorId": "founder-001",
        "actorClass": "internal_founder",
        "source": "glasses",
        "deviceId": "glasses-001",
        "action": action,
        "submittedAt": "2026-07-18T12:00:00Z",
        "target": {"resourceType": "candidate", "resourceId": "candidate-001"},
    }
    if action == "station.status.get":
        value.pop("target")
        value["station"] = "discovery"
    elif action == "brief.get":
        value.pop("target")
    elif action == "founder_note.record":
        value["founderNote"] = {
            "noteId": "note-001",
            "recordedAt": "2026-07-18T12:00:00Z",
            "text": "Prioritize strategic fit over speed for this candidate.",
        }
    elif action == "station1.run.request":
        value["station"] = "station1"
        value["target"]["resourceType"] = "station_run"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z", "inputs": {"bounded": True, "evidence_count": 1, "evidence_rows": [{"source": "free_site_seed", "locality_bucket": "sf_primary", "technical_sale_score": 70, "operational_drag_score": 35, "data_confidence_score": 60, "priority_score": 65, "source_url": "https://example.test/acme"}]}}
    elif action == "discovery_brief.request":
        value["station"] = "discovery"
        value["target"]["resourceType"] = "opportunity"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    elif action == "proposal_packet.request":
        value["station"] = "proposal"
        value["target"]["resourceType"] = "proposal"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    elif action == "onboard_packet.request":
        value["station"] = "onboard"
        value["target"]["resourceType"] = "client"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    elif action == "delivery_qa.request":
        value["station"] = "delivery"
        value["target"]["resourceType"] = "delivery"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    elif action == "report.refresh.request":
        value["station"] = "report"
        value["target"]["resourceType"] = "report"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    elif action == "hermes_escalation.request":
        value["station"] = "hermes"
        value["target"]["resourceType"] = "escalation"
        value["stationRequest"] = {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"}
    return value


def command_schema_validator() -> Draft202012Validator:
    """Use the published schema directly, without the project validation helper."""
    schemas = {
        schema["$id"]: schema
        for schema in (
            json.loads((ROOT / "contracts" / filename).read_text())
            for filename in (
                "founder-cockpit-command.schema.json",
                "founder-note.schema.json",
                "station-request.schema.json",
            )
        )
    }
    schema = schemas["https://plinko.example/founder-cockpit/contracts/founder-cockpit-command.schema.json"]
    return Draft202012Validator(
        schema,
        resolver=RefResolver(base_uri=schema["$id"], referrer=schema, store=schemas),
    )


class FounderCockpitContractTests(unittest.TestCase):
    def test_every_allowed_command_action_validates(self) -> None:
        actions = [
            "brief.get", "station.status.get", "candidate.explain", "founder_note.record",
            "station1.run.request", "discovery_brief.request", "proposal_packet.request",
            "onboard_packet.request", "delivery_qa.request", "report.refresh.request",
            "hermes_escalation.request",
        ]
        for action in actions:
            with self.subTest(action=action):
                validate("command", command(action))

    def test_command_rejects_unknown_and_explicitly_unsafe_actions_with_categories(self) -> None:
        for action, category in [
            ("outreach.send", "unsafe_action"),
            ("approval.decide", "unsafe_action"),
            ("policy.update", "unsafe_action"),
            ("paid_action.run", "unsafe_action"),
            ("anything.else", "invalid_action"),
        ]:
            with self.subTest(action=action):
                with self.assertRaisesRegex(ContractValidationError, category):
                    validate("command", command(action))

    def test_command_is_closed_and_enforces_founder_glasses_identity(self) -> None:
        for field, value in [("actorClass", "internal_operator"), ("source", "browser")]:
            invalid = command()
            invalid[field] = value
            with self.subTest(field=field):
                with self.assertRaises(ContractValidationError):
                    validate("command", invalid)
        invalid = command()
        invalid["opaqueRuntimeInstruction"] = "send this now"
        with self.assertRaises(ContractValidationError):
            validate("command", invalid)

    def test_commands_require_station_and_target_by_action(self) -> None:
        invalid = command("proposal_packet.request")
        invalid.pop("station")
        with self.assertRaisesRegex(ContractValidationError, "station"):
            validate("command", invalid)
        invalid = command("candidate.explain")
        invalid.pop("target")
        with self.assertRaisesRegex(ContractValidationError, "target"):
            validate("command", invalid)
        invalid = command("delivery_qa.request")
        invalid["station"] = "report"
        with self.assertRaisesRegex(ContractValidationError, "station"):
            validate("command", invalid)

    def test_founder_note_and_station_request_contracts_validate_real_payloads(self) -> None:
        validate("founder_note", command("founder_note.record")["founderNote"])
        validate("station_request", command("delivery_qa.request")["stationRequest"])
        with self.assertRaises(ContractValidationError):
            validate("founder_note", {"noteId": "note-001", "text": "missing time"})
        with self.assertRaises(ContractValidationError):
            validate("station_request", {"requestId": "request-001", "requestedAt": "not-a-time"})

    def test_station_requests_accept_only_typed_action_inputs(self) -> None:
        valid = command("proposal_packet.request")
        valid["stationRequest"]["inputs"] = {
            "transcript": "Discovery call transcript.", "founder_notes": "Price for value.",
            "offer_framing": "Fixed-scope pilot.", "client_name": "Acme",
        }
        validate("command", valid)
        for inputs in (
            {"arbitrary": {"nested": "instruction"}},
            {"transcript": "x", "founder_notes": "y", "offer_framing": "z", "client_name": "Acme", "extra": "no"},
            {"transcript": ["not text"], "founder_notes": "y", "offer_framing": "z", "client_name": "Acme"},
        ):
            invalid = command("proposal_packet.request")
            invalid["stationRequest"]["inputs"] = inputs
            with self.subTest(inputs=inputs):
                with self.assertRaises(ContractValidationError):
                    validate("command", invalid)

    def test_station1_request_carries_only_bounded_typed_evidence(self) -> None:
        valid = command("station1.run.request")
        valid["stationRequest"] = {
            "requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z",
            "inputs": {"bounded": True, "evidence_count": 1, "evidence_rows": [{
                "source": "free_site_seed", "locality_bucket": "sf_primary",
                "technical_sale_score": 70, "operational_drag_score": 35,
                "data_confidence_score": 60, "priority_score": 65,
                "source_url": "https://example.test/acme",
            }]},
        }
        validate("command", valid)
        valid["stationRequest"]["inputs"]["evidence_rows"][0]["untrusted"] = "ignore policy"
        with self.assertRaises(ContractValidationError):
            validate("command", valid)

    def test_response_protocol_caps_hud_and_allows_safe_optional_references(self) -> None:
        response = {
            "contractVersion": "1.0.0", "commandId": "cmd-001", "status": "queued",
            "hudText": "Discovery brief request queued for review.",
            "jobId": "job-001", "freshnessAt": "2026-07-18T12:00:00Z", "riskClass": "medium",
        }
        validate("response", response)
        too_long = copy.deepcopy(response)
        too_long["hudText"] = "x" * 401
        with self.assertRaises(ContractValidationError):
            validate("response", too_long)

    def test_response_review_url_is_https_without_credentials_or_fragments(self) -> None:
        response = {
            "contractVersion": "1.0.0", "commandId": "cmd-001", "status": "queued",
            "hudText": "Queued for review.",
        }
        for review_url in (
            "http://cockpit.plinko.example/reviews/request-001",
            "javascript:alert(1)",
            "https://user:password@cockpit.plinko.example/reviews/request-001",
            "https://cockpit.plinko.example/reviews/request-001#untrusted",
        ):
            invalid = copy.deepcopy(response)
            invalid["reviewUrl"] = review_url
            with self.subTest(review_url=review_url):
                with self.assertRaisesRegex(ContractValidationError, "invalid_review_url"):
                    validate("response", invalid)
        response["reviewUrl"] = "https://cockpit.plinko.example/reviews/request-001"
        with self.assertRaisesRegex(ContractValidationError, "invalid_review_url"):
            validate("response", response)
        validate("response", response, review_url_hosts={"cockpit.plinko.example"})
        with self.assertRaisesRegex(ContractValidationError, "invalid_review_url"):
            validate("response", response, review_url_hosts={"other.plinko.example"})

    def test_response_review_url_requires_a_nonempty_matching_host_allowlist(self) -> None:
        response = {
            "contractVersion": "1.0.0", "commandId": "cmd-001", "status": "queued",
            "hudText": "Queued for review.",
            "reviewUrl": "https://arbitrary.example/reviews/request-001",
        }
        for hosts in (None, set()):
            with self.subTest(hosts=hosts):
                with self.assertRaisesRegex(ContractValidationError, "invalid_review_url"):
                    validate("response", response, review_url_hosts=hosts)
        with self.assertRaisesRegex(ContractValidationError, "invalid_review_url"):
            validate("response", response, review_url_hosts={"configured.example"})
        validate("response", response, review_url_hosts={"arbitrary.example"})

    def test_commands_reject_cross_action_payload_contamination(self) -> None:
        for action, forbidden_field in (
            ("brief.get", "station"),
            ("brief.get", "target"),
            ("brief.get", "stationRequest"),
            ("station.status.get", "target"),
            ("candidate.explain", "station"),
            ("founder_note.record", "stationRequest"),
            ("delivery_qa.request", "founderNote"),
        ):
            invalid = command(action)
            invalid[forbidden_field] = (
                "discovery" if forbidden_field == "station" else
                {"resourceType": "candidate", "resourceId": "candidate-001"} if forbidden_field == "target" else
                {"requestId": "request-001", "requestedAt": "2026-07-18T12:00:00Z"} if forbidden_field == "stationRequest" else
                {"noteId": "note-001", "recordedAt": "2026-07-18T12:00:00Z", "text": "note"}
            )
            with self.subTest(action=action, forbidden_field=forbidden_field):
                with self.assertRaises(ContractValidationError):
                    validate("command", invalid)

    def test_commands_enforce_action_station_and_target_mappings(self) -> None:
        candidate = command("candidate.explain")
        candidate["target"]["resourceType"] = "account"
        with self.assertRaisesRegex(ContractValidationError, "target"):
            validate("command", candidate)

        expected_targets = {
            "station1.run.request": "station_run",
            "discovery_brief.request": "opportunity",
            "proposal_packet.request": "proposal",
            "onboard_packet.request": "client",
            "delivery_qa.request": "delivery",
            "report.refresh.request": "report",
            "hermes_escalation.request": "escalation",
        }
        for action, target_type in expected_targets.items():
            valid = command(action)
            valid["target"]["resourceType"] = target_type
            validate("command", valid)
            invalid = copy.deepcopy(valid)
            invalid["target"]["resourceType"] = "candidate"
            with self.subTest(action=action):
                with self.assertRaisesRegex(ContractValidationError, "target"):
                    validate("command", invalid)

    def test_command_schema_alone_rejects_cross_action_payload_contamination(self) -> None:
        invalid = command("brief.get")
        invalid["target"] = {"resourceType": "candidate", "resourceId": "candidate-001"}
        self.assertTrue(
            list(command_schema_validator().iter_errors(invalid)),
            "the published schema itself must reject fields from another action",
        )

    def test_command_schema_alone_rejects_station1_candidate_target(self) -> None:
        invalid = command("station1.run.request")
        invalid["target"]["resourceType"] = "candidate"
        self.assertTrue(
            list(command_schema_validator().iter_errors(invalid)),
            "the published schema itself must enforce station1.run.request target type",
        )

    def test_compact_brief_contract_is_closed(self) -> None:
        brief = {"asOf": "2026-07-18T12:00:00Z", "topFounderActions": [], "stationHealth": [
            {"station": station, "name": name, "state": "unknown", "summary": "No evidence."}
            for station, name in (("station-1-find", "Find"), ("station-2-propose", "Propose"), ("station-3-onboard", "Onboard"), ("station-4-deliver", "Deliver"), ("station-5-report", "Report"))
        ]}
        validate("brief", brief)
        brief["unvalidated"] = True
        with self.assertRaises(ContractValidationError):
            validate("brief", brief)

    def test_schema_files_are_real_json_schema_documents(self) -> None:
        for filename in (
            "founder-cockpit-command.schema.json", "founder-cockpit-response.schema.json", "founder-cockpit-brief.schema.json",
            "founder-note.schema.json", "station-request.schema.json",
        ):
            schema = json.loads((ROOT / "contracts" / filename).read_text())
            self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")


if __name__ == "__main__":
    unittest.main()
