# Founder Cockpit contracts

Closed v1 command and response contracts for an **internal founder using glasses**. They borrow the strategic safety posture of Mission Control—bounded authority, explicit identity, idempotency, and no external side effects—without depending on any Mission Control API, service, database, or transport.

## Contracts

- `contracts/founder-cockpit-command.schema.json`: closed command envelope. The only actions are `brief.get`, `station.status.get`, `candidate.explain`, `founder_note.record`, `station1.run.request`, `discovery_brief.request`, `proposal_packet.request`, `onboard_packet.request`, `delivery_qa.request`, `report.refresh.request`, and `hermes_escalation.request`.
- `contracts/founder-cockpit-response.schema.json`: HUD-safe response envelope. `hudText` is capped at 400 characters; review, job, freshness, and risk metadata are optional.
- `contracts/founder-note.schema.json`: bounded founder note payload.
- `contracts/station-request.schema.json`: bounded station request payload, expressly not execution authority. Its optional `inputs` field accepts only a closed, typed shape; command validation binds that shape to the request action. Arbitrary nested/freeform data is forbidden.
- `contracts/validation.py`: portable validation helper. It returns stable categories for `unsafe_action` (`outreach.send`, `approval.decide`, `policy.update`, `paid_action.run`) versus `invalid_action`. A response containing `reviewUrl` is actionable only when the caller supplies a **non-empty configured hostname allowlist** to `validate("response", payload, review_url_hosts={...})`; the URL must be HTTPS, have no credentials or fragment, and match that allowlist.
- `requirements.txt`: exact Python runtime dependency pin for reproducible validation environments.

## Security boundary

These contracts validate **asserted** founder/glasses identity fields only. A future authenticated service (Task 3) must bind `actorId`, `actorClass`, `source`, and `deviceId` to authenticated actor/device claims, and must enforce durable replay and idempotency controls. Contract validation alone is not authentication or replay protection.

All free text (`hudText`, founder-note `text`, and station-request `reason`) is untrusted data. Redact it as appropriate and escape or otherwise safely render it at every rendering and consumer boundary; do not treat it as instructions or markup.

No command in this contract sends outreach, decides approvals, changes policy, makes paid actions, or directly executes a station. Station-oriented actions are requests only and require the mapped station and a target where applicable.

## Current worker boundary: permanently queue-only

The current Founder Cockpit worker has **no live execution path**: no runner injection, subprocess invocation, script argv, daemon, polling loop, or activation flag. It validates and records queue lifecycle/review states only. Station 1 accepts only a non-empty, explicitly bounded (maximum 50) list of qualifying `free_site_seed` evidence rows; because this release performs no retrieval at all, free-only is enforced structurally rather than by a self-reported field.

A future execution component must be a separate, explicitly approved capability-bearing service with narrowly scoped retrieval/execution permissions and its own audit and review controls. It is not an extension point of this worker.

From the repository root, run the protocol tests with:

```sh
python3 -m unittest discover -s founder-cockpit/tests -v
```
