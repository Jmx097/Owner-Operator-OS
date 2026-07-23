# Architecture

## Design objective

Owner-Operator OS is a governed AI workflow system for a small business operator. Its purpose is to turn business intent into bounded, reviewable work across five operating stations while preventing an AI integration from silently acquiring authority it was not granted.

The architecture prioritizes **operational correctness, traceability, and human decision rights** alongside speed.

## Control-plane model

```text
Operator / Founder
        │
        ▼
Strategic context + policy hierarchy
        │
        ▼
Closed command contract ──► validation / identity binding / idempotency
        │
        ▼
Queue and lifecycle store ──► audit trail + artifact integrity checks
        │
        ▼
Bounded station adapter
        │
        ├──► reviewable draft / evidence / proposal
        │
        └──► explicit human approval where authority is required
```

The important boundary is between **preparation** and **authority**. A workflow can collect evidence, produce a recommendation, or prepare a draft without being allowed to send outreach, approve itself, change a policy, or incur an unapproved paid action.

## Major components

### 1. Strategic context

A machine-readable policy layer supplies the decision criteria used by station workflows. It encodes priorities such as ideal customer profile, market focus, source-cost discipline, delivery capacity, risk tolerance, and the quality bar for a qualified result.

This prevents a workflow from optimizing solely for volume or a generic model score when those outcomes conflict with operator strategy.

### 2. Command and response contracts

Commands and responses use closed, typed schemas. The contracts limit actions and bind the expected station, target, actor class, source, and request payload shape.

Key properties include:

- no arbitrary nested execution payloads
- size-bounded and render-safe human-facing text
- explicit state and risk metadata
- allowlisted HTTPS review references
- rejection of unsafe or unknown action types

### 3. Identity and API boundary

The local API design requires authentication and compares the claimed operator/device identity with immutable configured claims. It uses separate credentials for the local control plane and an internal bridge where needed.

Input parsing is bounded and defensive: request size limits, malformed JSON handling, strict route allowlists, and local-only service binding reduce exposure at the edge.

### 4. Durable queue and lifecycle

Requests are stored with idempotency keys and a payload digest. A duplicate request returns the original result; a key collision with different content is rejected.

The lifecycle separates queued, running, terminal, rejected, and founder-review states. A claimed job uses a lease token so a stale worker cannot overwrite another worker’s transition.

### 5. Station adapters

Station adapters receive only the data needed for their workflow. The control plane is intentionally queue-first: a station request is not permission to run external retrieval, send outreach, or make a paid action.

For example, Station 1 accepts bounded, typed evidence rows for review rather than unbounded source content. That keeps evidence handling explicit and supports free-first sourcing discipline.

### 6. Hermes and smart-glasses interface

A loopback bridge can invoke Hermes using a fixed executable argument list rather than a shell command. It constrains request body size, input length, output length, concurrent turns, and execution time. The interface is designed for concise wearable-safe replies while retaining the operator’s normal Hermes context.

### 7. Artifact and audit integrity

Terminal results that claim a successful artifact include a SHA-256 content hash. The result is accepted only when the hash is correctly formed and matches the artifact content. Lifecycle transitions record audit events without exposing untrusted free text in external status responses.

## Authority matrix

| Capability | Control-plane behavior |
| --- | --- |
| Read a brief or station status | Allowed as a bounded read operation |
| Record a founder note | Accepted and retained as private operational context |
| Prepare evidence, hypothesis, or proposal | Queued / drafted for review |
| Execute external outreach | Not granted by the base control plane |
| Decide an approval | Not granted to an agent |
| Change strategy or policy | Not granted to an agent |
| Initiate a paid action | Not granted by default |

## Production evolution

The architecture is designed to admit additional capabilities only after they have a dedicated permission model, observability, and human-review process. Likely extensions include retrieval-augmented decision briefs, vector search over approved knowledge bases, structured evaluation runs, and tenant-aware persistence.

Those additions should preserve the core rule: **a model’s ability to recommend or prepare work is not authority to take an irreversible action.**
