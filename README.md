# Owner-Operator OS

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A governed AI workflow control plane for owner-operators who need useful automation **without surrendering judgment, customer trust, or spend control**.

Owner-Operator OS turns ambiguous operating work into a reviewable lifecycle:

> **Find → Propose → Onboard → Deliver → Report**

It is designed for AI-assisted pipeline research, decision briefs, proposal preparation, operational handoffs, delivery quality checks, and reporting. The central product decision is deliberate: agents may prepare bounded work, but authority for external action remains explicit, attributable, and reviewable.

> **Portfolio status:** This repository includes the runnable, test-covered Python Founder Cockpit reference implementation under [`founder-cockpit/`](founder-cockpit/). Customer data, credentials, live deployment configuration, and private operational artifacts are intentionally excluded.

## Why it exists

Most small teams do not need another autonomous chatbot. They need an operating system that makes the next valuable action clear while preserving human control over customer-facing, paid, or irreversible decisions.

Owner-Operator OS treats AI workflows as governed operational systems:

- **Strategic fit over raw volume** — qualify work against stated business priorities and delivery capacity.
- **Human approval at authority boundaries** — research and drafts can be automated; sending, spending, approval decisions, and policy changes require explicit authority.
- **Evidence before recommendation** — outputs carry source and artifact references rather than unsupported conclusions.
- **Least-privilege runtime design** — narrow contracts and bounded inputs reduce the blast radius of an integration or model failure.
- **Operational honesty** — distinguish an executed result from a queued request, draft, or recommendation awaiting review.

## Workflow model

| Station | Purpose | Typical output | Governance question |
| --- | --- | --- | --- |
| **1. Find** | Source and qualify opportunities | Evidence-backed account / contact review queue | Is this a strategic fit with enough evidence to justify attention? |
| **2. Propose** | Shape discovery findings into a scoped proposal | Hypothesis, scope, pricing inputs, proposal packet | Is the value clear, the scope bounded, and delivery risk visible? |
| **3. Onboard** | Translate client commitments into operating assets | Kickoff brief, workspace structure, success criteria | Are the promised client value drivers reflected in delivery? |
| **4. Deliver** | Package recurring research and delivery work | QA-checked deliverable | Does this solve the pain and outcome defined in the proposal? |
| **5. Report** | Compare operations against strategic intent | Health and outcome report | Where did value practiced diverge from value intended? |

## Applied AI engineering highlights

The project is designed to demonstrate practical applied-AI engineering rather than unconstrained autonomy:

- **Python service boundaries** for a local Founder Cockpit API and a constrained smart-glasses/Hermes interface.
- **Closed JSON Schema contracts** for commands, requests, responses, notes, and review metadata.
- **Identity, authentication, and idempotency controls** at the API boundary.
- **Queue-based workflow lifecycle** that separates a request from execution and prevents a workflow from gaining undeclared capability.
- **Artifact integrity checks** using SHA-256 before accepting a terminal result.
- **Audit-oriented state transitions** and review links that are bounded to approved HTTPS hosts.
- **Hermes-assisted interaction** with fixed invocation arguments, size-limited input/output, concurrency limits, and timeout handling for a wearable interface.
- **Resource-conscious observability** through a lightweight live station visualizer and operational health views.

For the detailed design, see [docs/architecture.md](docs/architecture.md). The runnable Python reference implementation, contracts, deployment-safe examples, and tests are in [founder-cockpit/](founder-cockpit/).

## Deliberate non-goals

Owner-Operator OS does **not** claim to provide unrestricted autonomous execution. In particular, the documented control plane does not make outreach sends, payment actions, policy updates, or approval decisions on its own.

Those capabilities require separate, explicitly approved runtime components with narrowly scoped permissions, durable audit records, and human review surfaces.

## Technology direction

The operating model is compatible with a production stack that includes:

- Python for workflow services and validation
- Claude / OpenAI-compatible LLM APIs for bounded reasoning and content preparation
- PostgreSQL, Supabase, and pgvector for durable operational data and retrieval where appropriate
- REST APIs and event-style job lifecycles for integrations
- React / Next.js or lightweight web surfaces for review and monitoring
- GitHub-based review, testing, and deployment workflows

The public repository distinguishes target architecture from what is included today: the Founder Cockpit is included as runnable Python reference code; broader product integrations remain documented design directions.

## Verification

The included Founder Cockpit has automated coverage for authentication, identity binding, input validation, idempotency, queue integrity, artifact hashing, deployment-safe configuration, and resource behavior. Run it with:

```sh
python3 -m pip install -r founder-cockpit/requirements.txt
python3 -m unittest discover -s founder-cockpit/tests -v
```

The public repository is kept free of secrets, customer data, and live deployment-specific configuration.

## License

This project is released under the [MIT License](LICENSE). © 2026 Jonathan McLemore.
