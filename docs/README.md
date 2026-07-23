# Documentation

This directory documents the public architecture and product boundaries of Owner-Operator OS. The runnable Founder Cockpit reference implementation lives in [`../founder-cockpit/`](../founder-cockpit/).

## Contents

- [Architecture](architecture.md) — the control-plane model, authority boundaries, and runtime components.

## What is public

This repository publishes the project framing, system design, governance model, and a runnable Python Founder Cockpit reference implementation suitable for a portfolio review. It does not include:

- credentials, tokens, or customer data
- live service configuration, network addresses, or infrastructure state
- private prompts, client deliverables, or operational evidence
- live deployment artifacts that could be mistaken for production authority

## How to evaluate the project

A useful review should focus on the design choices, not simply the number of autonomous actions:

1. **Can a request be distinguished from execution?**
2. **Are identity, authorization, idempotency, and review boundaries explicit?**
3. **Can an artifact be tied to the decision and evidence that produced it?**
4. **Does the system fail safely when a capability or approval is absent?**
5. **Does the operational surface communicate freshness and uncertainty honestly?**

These questions are core to the project’s approach to applied AI systems.
